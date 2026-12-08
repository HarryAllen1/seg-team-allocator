from allocations.policies.base import Policy, Violation


class TeamSizePolicy(Policy):
    """Checks that every team's size is between the configured minimum and maximum"""

    name = "Team size"

    def __init__(self, min_size, max_size, is_hard=True, priority=1):
        super().__init__(is_hard, priority)
        self.min_size = min_size
        self.max_size = max_size

    def check_team(self, team_name, students):
        size = len(students)
        if size < self.min_size:
            difference = self.min_size - size
            return Violation(team_name, f"{team_name} has {size} students, needs {self.min_size} to {self.max_size}.", difference)
        if size > self.max_size:
            difference = size - self.max_size
            return Violation(team_name, f"{team_name} has {size} students; teams must have no more than {self.max_size}.", difference)
        return None
