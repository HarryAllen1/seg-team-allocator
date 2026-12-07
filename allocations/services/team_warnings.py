"""Group the problems of a project's saved teams by the rule they break, for the Warnings box of the project page."""

from dataclasses import dataclass
from itertools import combinations

from allocations.policies.attainment import AttainmentSpreadPolicy
from allocations.policies.ethnicity import EthnicityDiversityPolicy
from allocations.policies.evaluation import evaluate_policies
from allocations.policies.gender import GenderPolicy
from allocations.services.allocation import (
    count_genders,
    disclosed_ethnicities,
    disclosed_workloads,
    gender_issues,
    known_marks,
    score_spread,
)
from allocations.services.allocation_settings import AllocationSettings
from allocations.services.team_status import POLICIES, current_allocation

# The settings the saved teams are checked against when none are given: the defaults, as in team_status.POLICIES.
SETTINGS = AllocationSettings()

# These policies check what the allocator's rules below already check, so they are not run again here.
POLICIES_CHECKED_BY_THE_ALLOCATOR_RULES = (GenderPolicy, AttainmentSpreadPolicy, EthnicityDiversityPolicy)


@dataclass(frozen=True)
class TeamWarning:
    """What one team breaks, for one rule."""

    team_name: str
    messages: tuple[str, ...]


@dataclass(frozen=True)
class WarningGroup:
    """One rule, and the teams that break it."""

    name: str
    is_hard: bool
    teams: tuple[TeamWarning, ...]


def warning_groups(teams, settings=None):
    """Return a WarningGroup for each rule that at least one team breaks, hard rules first.

    ``teams`` is a queryset of ProjectTeam, in the order they should be listed. ``settings`` is the
    AllocationSettings the teams were made with, so a rule that was switched on for the allocation, such as the
    c-score spread, is checked too. Without it the default settings are used.
    """
    team_list = list(teams.prefetch_related('members'))
    order = {team.name: position for position, team in enumerate(team_list)}

    policies = POLICIES if settings is None else settings.to_policies()
    settings = settings or SETTINGS
    groups = _allocator_rules(team_list, order, settings.to_options())

    other_policies = [policy for policy in policies if not isinstance(policy, POLICIES_CHECKED_BY_THE_ALLOCATOR_RULES)]
    if other_policies:
        for result in evaluate_policies(other_policies, current_allocation(teams)).results:
            found = {}
            for violation in result.violations:
                found.setdefault(violation.team_name, []).append(violation.message)
            groups.append(_group(result.policy_name, result.is_hard, found, order))
    # sorted() is stable, so the rules keep their order within the hard group and within the soft group.
    return sorted((group for group in groups if group.teams), key=lambda group: not group.is_hard)


def warning_total(groups):
    """The number of warnings: one for each team and rule."""
    return sum(len(group.teams) for group in groups)


def _group(name, is_hard, found, order):
    """Build a group from {team name: [messages]}, listing the teams in the order they were made."""
    teams = sorted(found, key=lambda team_name: order.get(team_name, len(order)))
    return WarningGroup(name, is_hard, tuple(TeamWarning(team_name, tuple(found[team_name])) for team_name in teams))


def _allocator_rules(team_list, order, options):
    """Check every team against the rules the allocator applies, with the allocator's own functions."""
    members = {team.name: list(team.members.all()) for team in team_list}
    cohort = [student for students in members.values() for student in students]
    gender_counts = count_genders(cohort) if options.gender_mode != 'ignore' else None

    found = {name: {} for name in ('C-score spread', 'Gender', 'Commitment', 'Workload', 'Ethnicity')}

    def add(rule, team_name, message):
        found[rule].setdefault(team_name, []).append(message)

    for team_name, team in members.items():
        if options.c_score_mode != 'ignore':
            spread = score_spread(known_marks(team))
            if spread > options.c_score_target:
                target = options.c_score_target
                add('C-score spread', team_name, f'C-score spread {spread} exceeds the target {target}.')
        if options.gender_mode != 'ignore':
            issues = gender_issues(team, gender_counts)
            if issues:
                add('Gender', team_name, f'Gender preference is not met for {", ".join(issues)}.')
        if options.commitment_mode != 'ignore' and len({student.committed for student in team}) > 1:
            add('Commitment', team_name, 'Commitment answers are different.')
        if options.workload_mode != 'ignore':
            different = sum(a != b for a, b in combinations(disclosed_workloads(team), 2))
            if different:
                add('Workload', team_name, f'Workload answers are different in {different} student pair(s).')
        if options.ethnicity_mode != 'ignore':
            ethnicities = disclosed_ethnicities(team)
            if len(set(ethnicities)) < 2:
                add('Ethnicity', team_name, 'Fewer than two different ethnicities were disclosed.')
            repeated = sum(a == b for a, b in combinations(ethnicities, 2))
            if options.ethnicity_mode == 'soft' and repeated:
                add('Ethnicity', team_name, f'{repeated} student pair(s) share an ethnicity category.')

    modes = {
        'C-score spread': options.c_score_mode,
        'Gender': options.gender_mode,
        'Commitment': options.commitment_mode,
        'Workload': options.workload_mode,
        'Ethnicity': options.ethnicity_mode,
    }
    return [_group(rule, modes[rule] == 'hard', teams_found, order) for rule, teams_found in found.items()]
