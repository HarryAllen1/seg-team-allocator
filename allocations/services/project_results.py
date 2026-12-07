# build allocation results and check saved teams for a project

from decimal import Decimal

from allocations.policies.adapters import teams_to_allocation
from allocations.policies.attainment import AttainmentSpreadPolicy
from allocations.policies.ethnicity import EthnicityDiversityPolicy
from allocations.policies.gender import GenderPolicy
from allocations.policies.team_size import TeamSizePolicy
from allocations.services.allocation import AllocationError, allocate_students
from allocations.services.allocation_runner import AllocationRun, run_allocation
from allocations.services.allocation_settings import AllocationSettings
from allocations.services.project_rules import options_for_rules
from allocations.services.team_status import POLICIES, team_statuses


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


def project_policies(rules):
    """Return the policies a project's saved teams are checked against.

    Workload and commitment have no policy yet, so teams are not checked against them.
    """
    if rules is None:
        return POLICIES
    policies = [TeamSizePolicy(min_size=rules['min_team_size'], max_size=rules['max_team_size'])]
    gender, ethnicity, c_score = (rules['rules'][key] for key in ('gender', 'ethnicity', 'c_score'))

    def weight(key):
        return len(rules['order']) - rules['order'].index(key)

    if gender['mode'] != 'ignore' and gender['aim'] == 'pairing':
        policies.append(GenderPolicy(is_hard=gender['mode'] == 'hard', priority=weight('gender')))
    if ethnicity['mode'] != 'ignore' and ethnicity['aim'] == 'diversity':
        policies.append(EthnicityDiversityPolicy(
            min_categories=ethnicity['min_categories'],
            is_hard=ethnicity['mode'] == 'hard',
            priority=weight('ethnicity'),
        ))
    if c_score['mode'] != 'ignore' and c_score['aim'] == 'similarity':
        policies.append(AttainmentSpreadPolicy(
            max_spread=Decimal(str(c_score['max_spread'])),
            is_hard=c_score['mode'] == 'hard',
            priority=weight('c_score'),
        ))
    return policies


def project_team_statuses(teams, rules):
    return team_statuses(teams, project_policies(rules))
