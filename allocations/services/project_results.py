# build allocation results and load saved teams for a project

from allocations.policies.adapters import teams_to_allocation
from allocations.policies.evaluation import evaluate_policies
from allocations.policies.rule_config import policies_for_rules
from allocations.services.allocation import AllocationError, allocate_students
from allocations.services.allocation_runner import AllocationRun, run_allocation
from allocations.services.allocation_settings import AllocationSettings
from allocations.services.project_rules import options_for_rules
from allocations.services.team_status import team_statuses


def project_policies(rules):
    """Return the policies a project's teams are checked against.

    A project without saved rules uses the default allocation settings.
    """
    if rules is None:
        return AllocationSettings().to_policies()
    return policies_for_rules(rules)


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
        evaluation=evaluate_policies(project_policies(rules), allocation),
    )


def project_team_statuses(teams, rules):
    """Return each team's status, checked against the project's own rules."""
    return team_statuses(teams, project_policies(rules))
