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


def populate_project_results(context, project):
    if not context['is_creator'] or project.allocation_rules is None:
        return context
    options = options_for_rules(project.allocation_rules)
    teams = list(context['project_teams'])
    rosters = [list(team.members.all()) for team in teams]
    gender_counts = count_genders(chain.from_iterable(rosters))
    for team, roster in zip(teams, rosters, strict=True):
        size = len(roster)
        within_limits = options.min_team_size <= size <= options.max_team_size
        status = 'met' if within_limits else 'unmet'
        limits = f'{options.min_team_size} to {options.max_team_size}'
        team.rule_results = [f'Team size (hard, {status}): {size} students, allowed {limits}.']
        for result in rule_observations(roster, options, gender_counts):
            status = result['mode']
            if status == 'hard':
                status += ', met' if result['passes'] else ', unmet'
            team.rule_results.append(f"{result['label']} ({status}, {result['aim']}): {result['measurement']}")
    context['project_teams'] = teams
    return context
