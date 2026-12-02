from dataclasses import dataclass

from allocations.policies.evaluation import PolicyEvaluation, evaluate_policies


class AmendmentError(ValueError):
    """Raised when a requested move cannot be carried out."""


@dataclass
class AmendmentOutcome:
    """The result of a manual move: the new allocation and its re-evaluation."""

    allocation: dict
    evaluation: PolicyEvaluation
    new_violations: list

    @property
    def warning(self):
        """Return a warning when the move breaks a hard condition, otherwise None."""
        if self.evaluation.is_valid:
            return None
        return (
            "This change breaks at least one hard condition, so the allocation "
            "is no longer valid. Review the issues below."
        )


def find_team_of(allocation, email):
    """Return the name of the team holding the student with this email."""

    for team_name, students in allocation.items():
        if any(student["email"] == email for student in students):
            return team_name
        
    raise AmendmentError(f"No student in this allocation has the email {email}.")


def move_student(allocation, email, target_team):
    """Return a new allocation with the student moved to target_team."""

    if target_team not in allocation:
        raise AmendmentError(f"There is no team called {target_team}.")
    source_team = find_team_of(allocation, email)

    new_allocation = {}

    for team_name, students in allocation.items():
        new_allocation[team_name] = list(students)

    if source_team == target_team:
        return new_allocation

    student = next(s for s in new_allocation[source_team] if s["email"] == email)
    new_allocation[source_team].remove(student)
    new_allocation[target_team].append(student)
    
    return new_allocation


def violation_keys(evaluation):
    """Identify each violation in an evaluation by its policy, team and message."""

    return {
        (result.policy_name, violation.team_name, violation.message): violation
        for result in evaluation.results
        for violation in result.violations
    }


def amend_allocation(allocation, email, target_team, policies):
    """Move a student, re-evaluate every policy, and report what the move broke."""

    before = evaluate_policies(policies, allocation)
    new_allocation = move_student(allocation, email, target_team)
    after = evaluate_policies(policies, new_allocation)
 
    old_keys = violation_keys(before)
    added = [violation for key, violation in violation_keys(after).items() if key not in old_keys]
    return AmendmentOutcome(new_allocation, after, added)