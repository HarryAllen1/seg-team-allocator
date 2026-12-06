from dataclasses import dataclass, field

from allocations.policies.adapters import teams_to_allocation
from allocations.policies.evaluation import PolicyEvaluation, evaluate_policies
from allocations.services.allocation import AllocationError, allocate_students


@dataclass(frozen=True)
class AllocationRun:
    """Shows the results of running an allocation and why there is (or isn't) one."""

    allocation: dict | None = None
    evaluation: PolicyEvaluation | None = None
    warnings: list[str] = field(default_factory=list)
    search_limited: bool = False
    error: str | None = None

    @property
    def succeeded(self):
        """Return True when an allocation was produced."""
        return self.error is None


def run_allocation(students, settings):
    """Create an allocation, or explain why it couldn't be created."""

    try:
        result = allocate_students(students, settings.to_options())
        allocation = teams_to_allocation(result.teams)
    except AllocationError as error:
        return AllocationRun(error=str(error))

    policies = settings.to_policies()
    evaluation = evaluate_policies(policies=policies, allocation=allocation)
    return AllocationRun(
        allocation=allocation,
        evaluation=evaluation,
        warnings=list(result.warnings),
        search_limited=result.search_limited,
    )