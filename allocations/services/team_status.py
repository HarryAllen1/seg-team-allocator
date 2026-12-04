"""Check the saved teams against the rules, and say which teams are fine and which are not."""

from dataclasses import dataclass, field

from allocations.models import Team
from allocations.policies.evaluation import evaluate_policies
from allocations.policies.gender import GenderPolicy
from allocations.policies.team_size import TeamSizePolicy
from allocations.services.amendments import AmendmentOutcome, violation_keys

# The rules saved teams are checked against, when moving students and on the allocations page.
# Team size is hard (4 to 5 students). Gender is soft, as the allocator only prefers it.
# The ethnicity and C score rules are not included yet and need further review.
# --- Maylin and Vivash ---
POLICIES = [TeamSizePolicy(min_size=4, max_size=5), GenderPolicy(is_hard=False)]

STUDENT_FIELDS = ('first_name', 'last_name', 'email', 'gender', 'ethnicity', 'c_score')

# The label of a team's card, for each state.
LABELS = {
    'valid': 'Follows all rules',
    'warning': 'Soft rule not met',
    'invalid': 'Breaks a hard rule',
}


def student_dict(user):
    """Return a user as the dict the rule checks use."""
    return {field: getattr(user, field) for field in STUDENT_FIELDS}


def current_allocation():
    """Return the saved teams as {team name: [student dict, ...]}, the shape the rule checks use."""
    return {
        team.name: [student_dict(member) for member in team.members.all()]
        for team in Team.objects.prefetch_related('members')
    }


def check_adding(student, team_name):
    """Check the rules as if a student with no team was added to a team.

    amend_allocation only moves students who are already in a team, so this
    gives the same kind of outcome for a student who is not in one.
    """
    before = current_allocation()
    after = {name: list(members) for name, members in before.items()}
    after[team_name].append(student_dict(student))
    evaluation = evaluate_policies(POLICIES, after)
    old_keys = violation_keys(evaluate_policies(POLICIES, before))
    added = [violation for key, violation in violation_keys(evaluation).items() if key not in old_keys]
    return AmendmentOutcome(after, evaluation, added)


def new_hard_violations(outcome):
    """Return the hard rules a change newly breaks. Only these stop a student being moved."""
    hard_violations = []
    for result in outcome.evaluation.results:
        if result.is_hard:
            hard_violations += result.violations
    return [violation for violation in outcome.new_violations if violation in hard_violations]


@dataclass
class TeamStatus:
    """A team, with the messages of the rules it breaks."""

    team: Team
    hard_problems: list[str] = field(default_factory=list)
    soft_problems: list[str] = field(default_factory=list)

    @property
    def problems(self):
        return self.hard_problems + self.soft_problems

    @property
    def state(self):
        """'invalid' if a hard rule is broken, 'warning' if only soft rules are, otherwise 'valid'."""
        if self.hard_problems:
            return 'invalid'
        return 'warning' if self.soft_problems else 'valid'

    @property
    def label(self):
        return LABELS[self.state]


def team_statuses():
    """Return a TeamStatus for every saved team, checked against the rules."""
    evaluation = evaluate_policies(POLICIES, current_allocation())
    statuses = {team.name: TeamStatus(team) for team in Team.objects.prefetch_related('members')}
    for result in evaluation.results:
        for violation in result.violations:
            status = statuses[violation.team_name]
            if result.is_hard:
                status.hard_problems.append(violation.message)
            else:
                status.soft_problems.append(violation.message)
    return list(statuses.values())
