from collections import Counter

from allocations.policies.base import Policy, Violation


class CommitmentPolicy(Policy):
    """Avoids mixing committed and non-committed students in a team.

    Whether this is hard or soft comes from the allocation settings.
    """

    name = "Commitment"

    def check_team(self, team_name, students):
        counts = Counter(student.get("committed", True) for student in students)

        if len(counts) < 2:
            return None
        return Violation(team_name,
                        f"{team_name} mixes committed and non-committed students "
                        f"({counts[True]} committed and {counts[False]} non-committed).",
                        min(counts.values())
                        )