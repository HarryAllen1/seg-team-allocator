
"""Group the problems of a project's saved teams by the rule they break, for the Warnings box of the project page.

The groups are worked out from the teams as they are now, so they stay right after a student is moved.

- A project with no saved allocation settings is checked against the policies, the same ones as its team
  cards (team_status.POLICIES), so a card that says "Follows all rules" never sits above a Warnings box that
  lists a problem.
- A project with saved settings (``Project.allocation_rules``) is checked against those settings, with the
  same checks the allocator uses to build its teams (configured_scoring).
"""

from collections import Counter
from dataclasses import dataclass

from allocations.policies.evaluation import evaluate_policies
from allocations.services.configured_scoring import (
    RULE_LABELS,
    configured_hard_rules_pass,
    disclosed_values,
    mark_bands,
    mark_spread,
    pairing_issues,
)
from allocations.services.team_status import POLICIES, current_allocation


@dataclass(frozen=True)
class TeamWarning:
    """What one team breaks of one rule."""

    team_name: str
    messages: tuple[str, ...]


@dataclass(frozen=True)
class WarningGroup:
    """One rule, whether it is a hard one, and the teams that break it."""

    name: str
    is_hard: bool
    teams: tuple[TeamWarning, ...]


def warning_groups(teams, rules=None):
    """Return a WarningGroup for each rule that some team breaks, hard rules first.

    ``teams`` is a queryset of ProjectTeam, in the order the teams were made. ``rules`` is the project's saved
    allocation settings, or None for the default policies.
    """
    if rules is None:
        return _policy_groups(teams)
    return _configured_groups(teams, rules)


def warning_total(groups):
    """Return how many warnings the groups hold: each team that breaks each rule once."""
    return sum(len(group.teams) for group in groups)


def _hard_first(groups):
    return sorted(groups, key=lambda group: not group.is_hard)


def _policy_groups(teams):
    allocation = current_allocation(teams)
    order = {name: position for position, name in enumerate(allocation)}
    groups = []
    for result in evaluate_policies(POLICIES, allocation).results:
        messages_by_team = {}
        for violation in result.violations:
            messages_by_team.setdefault(violation.team_name, []).append(violation.message)
        if messages_by_team:
            warnings = tuple(
                TeamWarning(name, tuple(messages))
                for name, messages in sorted(messages_by_team.items(), key=lambda item: order.get(item[0], len(order)))
            )
            groups.append(WarningGroup(result.policy_name, result.is_hard, warnings))
    return _hard_first(groups)


def _configured_groups(teams, rules):
    rosters = [(team.name, list(team.members.all())) for team in teams.prefetch_related('members')]
    everyone = [student for _, roster in rosters for student in roster]
    cohort_gender_counts = Counter(disclosed_values(everyone, 'gender'))

    size_warnings = []
    for name, roster in rosters:
        if not rules['min_team_size'] <= len(roster) <= rules['max_team_size']:
            size_warnings.append(TeamWarning(
                name, (f'Has {len(roster)} students, needs {rules["min_team_size"]} to {rules["max_team_size"]}.',),
            ))
    groups = [WarningGroup('Team size', True, tuple(size_warnings))] if size_warnings else []

    for key in rules['order']:
        rule = rules['rules'][key]
        if rule['mode'] == 'ignore':
            continue
        # Ask the allocator's own check whether the team would pass this rule as a hard one.
        as_hard = {'rules': {key: {**rule, 'mode': 'hard'}}}
        warnings = []
        for name, roster in rosters:
            if not roster or configured_hard_rules_pass(roster, as_hard, cohort_gender_counts, complete=True):
                continue
            messages = _problems(roster, key, rule, cohort_gender_counts)
            warnings.append(TeamWarning(name, tuple(messages)))
        if warnings:
            groups.append(WarningGroup(f'{RULE_LABELS[key]} {rule["aim"]}', rule['mode'] == 'hard', tuple(warnings)))
    return _hard_first(groups)


def _problems(team, key, rule, cohort_gender_counts):
    """Say how a team fails a rule, in the order the allocator checks it."""
    aim = rule['aim']
    label = RULE_LABELS[key]
    values = disclosed_values(team, key)
    problems = []
    if key == 'c_score':
        if aim == 'similarity':
            spread, limit = float(mark_spread(values)), float(rule['max_spread'])
            problems.append(f'C-score spread {spread:g} exceeds {limit:g} points.')
        else:
            problems += [
                f'No known mark in the {float(lower):g} to {float(upper):g} band.'
                for lower, upper in mark_bands(rule)
                if not any(lower <= value <= upper for value in values)
            ]
    elif aim == 'pairing':
        emails = ', '.join(pairing_issues(team, cohort_gender_counts))
        problems.append(f'{label} pairing is not met for {emails}.')
    else:
        counts = Counter(values)
        if aim == 'similarity':
            problems.append(
                f'{len(counts)} different {label.lower()} categories, at most {rule["max_categories"]} wanted.'
            )
        else:
            if len(counts) < rule['min_categories']:
                problems.append(
                    f'{len(counts)} different {label.lower()} categories disclosed, '
                    f'at least {rule["min_categories"]} wanted.'
                )
            cap = rule.get('max_per_category')
            if cap is not None and max(counts.values(), default=0) > cap:
                problems.append(
                    f'{max(counts.values())} students share the same {label.lower()} category, at most {cap} allowed.'
                )
    return problems or [f'The {label.lower()} {aim} rule is not met.']
