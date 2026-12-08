from collections import Counter

from allocations.policies.base import Policy, PolicyResult, Violation

NOT_PROVIDED = 0


def disclosed_values(students, attribute):
    """Return the values which were actually given."""

    values = []
    for student in students:
        value = student.get(attribute)
        if value is None or (value == NOT_PROVIDED and not isinstance(value, bool)):
            continue
        values.append(value)

    return values


class CategoryRulePolicy(Policy):
    """
    Checks one category attribute in each team, aiming for similarity (few different values) 
    or diversity (enough different values, none too dominant)
    """

    def __init__(self,
                 attribute,
                 label,
                 aim,
                 min_categories=2,
                 max_categories=1,
                 max_per_category=None,
                 is_hard=False,
                 priority=1):
        super().__init__(is_hard, priority)

        self.attribute = attribute
        self.label = label
        self.aim = aim
        self.min_categories = min_categories
        self.max_categories = max_categories
        self.max_per_category = max_per_category
        self.name = f"{label} {aim}"

    def evaluate(self, allocation):
        """Check every team, noting teams whose answers are too few to check.

        Missing answers never count as a category, so a team where nobody (or too few
        students) answered gets a note instead of a violation. For diversity, if the whole
        cohort has fewer categories than min_categories, each team is expected to have
        only as many as the cohort can provide.
        """
        result = PolicyResult(self.name, self.is_hard, self.priority)
        label = self.label.lower()
        required = self.min_categories
        if self.aim == "diversity":
            cohort = {value for students in allocation.values() for value in disclosed_values(students, self.attribute)}
            required = min(self.min_categories, len(cohort))
            if required < self.min_categories:
                result.notes.append(
                    f"The cohort only has {len(cohort)} disclosed {label} categories, "
                    f"so each team is expected to have {required}."
                )

        for team_name, students in allocation.items():
            values = disclosed_values(students, self.attribute)
            if not values or (self.aim == "diversity" and len(values) < required):
                result.note_unchecked(
                    team_name,
                    f"{team_name}: only {len(values)} student(s) gave a {label} answer, "
                    f"so the {label} rule could not be fully checked.",
                )
                continue
            violation = self.check_values(team_name, values, required)
            if violation is not None:
                result.violations.append(violation)
        return result

    def check_team(self, team_name, students):
        return self.check_values(team_name, disclosed_values(students, self.attribute), self.min_categories)

    def check_values(self, team_name, values, required):
        counts = Counter(values)       
        distinct = len(counts)
        label = self.label.lower()

        if self.aim == "similarity":
            excess = distinct - self.max_categories
            if  excess > 0:
                return Violation(
                    team_name,
                    f"{team_name} has {distinct} different {label} answers; "
                    f"at most {self.max_categories} expected.",
                    excess
                )
            else:
                return None
        else:
            too_few = max(0, required - distinct)
            largest = max(counts.values(), default=0)
            too_many = 0

            if self.max_per_category is not None:
                too_many = max(0, largest - self.max_per_category)

            if too_few + too_many == 0:
                return None

            violations = []
            if too_few:
                violations.append(f"{distinct} disclosed {label} categories (at least {required} expected)")
            if too_many:
                violations.append(f"{largest} students share one {label} answer (at most {self.max_per_category} expected)")
            return Violation(team_name, f"{team_name} has " + " and ".join(violations) + ".", too_few + too_many)