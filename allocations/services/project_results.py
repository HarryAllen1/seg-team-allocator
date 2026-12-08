# build allocation results and load saved teams for a project

from allocations.policies.adapters import teams_to_allocation
from allocations.services.allocation import AllocationError, allocate_students
from allocations.services.allocation_runner import AllocationRun, run_allocation
from allocations.services.allocation_settings import AllocationSettings
from allocations.services.project_rules import options_for_rules
from allocations.services.team_status import TeamStatus, team_statuses
from allocations.services.team_warnings import warning_groups


def run_project_allocation(members, rules):
    if rules is None:
        return run_allocation(members, AllocationSettings())
    try:
        result = allocate_students(members, options_for_rules(rules))
        allocation = teams_to_allocation(result.teams)
    except AllocationError as error:
        return AllocationRun(error=str(error))
    return AllocationRun(
        allocation=allocation,
        warnings=list(result.warnings),
        search_limited=result.search_limited,
    )


def project_team_statuses(teams, rules):
    if rules is None:
        return team_statuses(teams)
    statuses = {team.name: TeamStatus(team) for team in teams.prefetch_related('members')}
    for group in warning_groups(teams, rules):
        for warning in group.teams:
            status = statuses[warning.team_name]
            problems = status.hard_problems if group.is_hard else status.soft_problems
            problems.extend(warning.messages)
    return list(statuses.values())