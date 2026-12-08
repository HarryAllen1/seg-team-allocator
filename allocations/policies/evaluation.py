from dataclasses import dataclass

from allocations.policies.base import PolicyResult


@dataclass
class PolicyEvaluation:
    """The combined result of checking an allocation against each of the policies"""

    results: list[PolicyResult]

    @property
    def is_valid(self):
        """An allocation is valid when every hard policy is satisfied."""
        return all(r.is_satisfied for r in self.results if r.is_hard)


def evaluate_policies(policies, allocation):
    """Evaluate every policy against the allocation."""
    return PolicyEvaluation([policy.evaluate(allocation) for policy in policies])
