"""Group the problems of a project's saved teams by the rule they break, for the Warnings box of the project page.

The groups are worked out from the teams as they are now, so they stay right after a student is moved.

The teams are checked against the project's policies, the same ones as the team cards (project_policies): the
default allocation settings for a project with none saved, or the project's own saved rules. A card that says
"Follows all rules" therefore never sits above a Warnings box that lists a problem. Each policy that some team
breaks is a group, and a hard policy is a hard group.
"""

from dataclasses import dataclass

from allocations.policies.evaluation import evaluate_policies
from allocations.services.project_results import project_policies
from allocations.services.team_status import current_allocation


@dataclass(frozen=True)
class TeamWarning:
    """What one team breaks of one rule. Each message is a full sentence that names the team."""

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
    allocation settings, or None for the default settings.
    """
    return _policy_groups(teams, project_policies(rules))


def warning_total(groups):
    """Return how many warnings the groups hold: each team that breaks each rule once."""
    return sum(len(group.teams) for group in groups)


def _naming(team_name, message):
    """Return the message with the team's name at the start. Some policies already put it there."""
    return message if message.startswith(team_name) else f'{team_name}: {message}'


def _hard_first(groups):
    return sorted(groups, key=lambda group: not group.is_hard)


def _policy_groups(teams, policies):
    allocation = current_allocation(teams)
    order = {name: position for position, name in enumerate(allocation)}
    groups = []
    for result in evaluate_policies(policies, allocation).results:
        messages_by_team = {}
        for violation in result.violations:
            messages_by_team.setdefault(violation.team_name, []).append(violation.message)
        if messages_by_team:
            warnings = tuple(
                TeamWarning(name, tuple(_naming(name, message) for message in messages))
                for name, messages in sorted(messages_by_team.items(), key=lambda item: order.get(item[0], len(order)))
            )
            groups.append(WarningGroup(result.policy_name, result.is_hard, warnings))
    return _hard_first(groups)