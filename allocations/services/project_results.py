# build allocation results and describe saved teams for a project

from itertools import chain

from allocations.policies.adapters import teams_to_allocation
from allocations.services.allocation import (
    AllocationError,
    allocate_students,
    count_genders,
    rule_observations,
)
from allocations.services.allocation_runner import AllocationRun, run_allocation
from allocations.services.allocation_settings import AllocationSettings
from allocations.services.project_rules import options_for_rules
from allocations.services.team_status import TeamStatus, team_statuses


def run_project_allocation(members, rules):
    if rules is None:
        return run_allocation(members, AllocationSettings())
    try:
        result = allocate_students(members, options_for_rules(rules))
    except AllocationError as error:
        return AllocationRun(error=str(error))
    return AllocationRun(
        allocation=teams_to_allocation(result.teams),
        warnings=list(result.warnings),
        search_limited=result.search_limited,
    )


def project_team_statuses(teams, rules):
    if rules is None:
        return team_statuses(teams)

    options = options_for_rules(rules)
    teams = list(teams.prefetch_related('members'))
    rosters = [list(team.members.all()) for team in teams]
    gender_counts = count_genders(chain.from_iterable(rosters))
    statuses = []
    for team, roster in zip(teams, rosters, strict=True):
        team_status = TeamStatus(team)
        size = len(roster)
        within_limits = options.min_team_size <= size <= options.max_team_size
        if not within_limits:
            team_status.hard_problems.append('Team size is outside the allowed range.')
        status = 'met' if within_limits else 'unmet'
        limits = f'{options.min_team_size} to {options.max_team_size}'
        team_status.rule_results.append(f'Team size (hard, {status}): {size} students, allowed {limits}.')
        for result in rule_observations(roster, options, gender_counts):
            status = result['mode']
            if status == 'hard':
                status += ', met' if result['passes'] else ', unmet'
                if not result['passes']:
                    team_status.hard_problems.append(f"{result['label']} hard rule is unmet.")
            team_status.rule_results.append(f"{result['label']} ({status}, {result['aim']}): {result['measurement']}")
        statuses.append(team_status)
    return statuses
