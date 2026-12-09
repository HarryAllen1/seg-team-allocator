from decimal import Decimal

from allocations.policies.base import Policy, PolicyResult, Violation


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
        """Check every team. A spread already too wide is a violation whatever the missing
        c-scores are; otherwise a missing c-score could still widen it, so the team is noted
        as not fully checked."""
        result = PolicyResult(self.name, self.is_hard, self.priority)
        for team_name, students in allocation.items():
            violation = self.check_team(team_name, students)
            scores = known_scores(students)
            if violation is not None:
                result.violations.append(violation)
            elif len(scores) < len(students) and len(students) >= 2:
                result.note_unchecked(
                    team_name,
                    f"{team_name}: {len(scores)} of {len(students)} students have a c-score, "
                    f"so the spread could not be fully checked.",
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
        """Check every team. A team missing more bands than it has students without a
        c-score breaks the rule; if the missing c-scores could fill the gaps, the team is
        noted as not fully checked."""
        result = PolicyResult(self.name, self.is_hard, self.priority)
        for team_name, students in allocation.items():
            scores = [as_decimal(score) for score in known_scores(students)]
            gaps = self.missing_bands(scores)
            if gaps and len(students) - len(scores) >= len(gaps):
                result.note_unchecked(
                    team_name,
                    f"{team_name}: {len(scores)} of {len(students)} students have a c-score, "
                    f"so the mark bands could not be fully checked.",
                )
            elif gaps:
                result.violations.append(self.check_team(team_name, students))
        return result

    def missing_bands(self, scores):
        """Return the bands that none of the scores fall in."""
        return [(low, high) for low, high in self.bands if not any(low <= score <= high for score in scores)]

    def check_team(self, team_name, students):
        missing = self.missing_bands([as_decimal(score) for score in known_scores(students)])
        if not missing:
            return None
        listed = ", ".join(f"{low} to {high}" for low, high in missing)
        return Violation(
            team_name,
            f"{team_name} has no students in the mark band(s): {listed}.",
            len(missing),
        )