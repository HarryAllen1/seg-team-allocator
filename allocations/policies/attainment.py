from decimal import Decimal

from allocations.policies.base import Policy, Violation


def as_decimal(number):
    """Return a number as a Decimal.

    Band limits come from JSON as floats but c-scores are Decimals. A float like 69.99
    is not exactly 69.99, so comparing the two directly gets the band edges wrong.
    """
    return Decimal(str(number))


def known_scores(students):
    """Return the c-scores of the students who have one."""
    return [s["c_score"] for s in students if s.get("c_score") is not None]


class AttainmentSpreadPolicy(Policy):
    """Keeps prior attainment (c-score) similar within each team by checking the spread
       of the scores between the students.
    """

    name = "Prior attainment spread"

    def __init__(self, max_spread, is_hard=False, priority=1):
        super().__init__(is_hard, priority)
        self.max_spread = max_spread

    def evaluate(self, allocation):
        result = super().evaluate(allocation)
        for team_name, students in allocation.items():
            if len(known_scores(students)) < 2:
                result.note_unchecked(
                    team_name,
                    f"{team_name}: fewer than two students have a c-score, "
                    f"so the spread could not be checked.",
                )
        return result

    def check_team(self, team_name, students):
        scores = known_scores(students)
        if len(scores) < 2:
            return None

        lowest, highest = min(scores), max(scores)
        spread = highest - lowest
        if spread > self.max_spread:
            return Violation(
                team_name,
                f"{team_name}: c-scores range from {lowest} to {highest} "
                f"(a gap of {spread}); the limit is {self.max_spread}.",
                spread - self.max_spread,
            )
        return None


class AttainmentBandsPolicy(Policy):
    """Each team should have at least one student from every c-score band."""

    name = "Prior attainment bands"

    def __init__(self, bands, is_hard=False, priority=1):
        super().__init__(is_hard, priority)
        self.bands = [(as_decimal(low), as_decimal(high)) for low, high in bands]

    def evaluate(self, allocation):
        result = super().evaluate(allocation)
        for team_name, students in allocation.items():
            if not known_scores(students):
                result.note_unchecked(
                    team_name,
                    f"{team_name}: no students have a c-score, "
                    f"so the mark bands could not be checked.",
                )

        return result

    def check_team(self, team_name, students):
        scores = [as_decimal(score) for score in known_scores(students)]
        if not scores:
            return None
        missing = [
            (low, high) for low, high in self.bands
            if not any(low <= score <= high for score in scores)
        ]

        if not missing:
            return None
        listed = ", ".join(f"{low} to {high}" for low, high in missing)
        return Violation(
            team_name,
            f"{team_name} has no students in the mark band(s): {listed}.",
            len(missing)
            )