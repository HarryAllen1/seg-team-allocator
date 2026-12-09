"""Check the saved teams against the rules, and say which teams are fine and which are not."""

from dataclasses import dataclass, field

from allocations.models import ProjectTeam
from allocations.policies.adapters import student_to_dict
from allocations.policies.evaluation import evaluate_policies
from allocations.services.amendments import AmendmentOutcome, violation_keys

TEAMS_PER_PAGE = 9

# The label of a team's card, for each state.
LABELS = {
    'valid': 'Follows all rules',
    'warning': 'Soft rule not met',
    'invalid': 'Breaks a hard rule',
    'unchecked': 'Not fully checked',
}


def student_dict(user):
    """Return a user as the dict the rule checks use."""
    return student_to_dict(user)


def current_allocation(teams):
    """Return the teams as {team name: [student dict, ...]}, the shape the rule checks use."""
    return {
        team.name: [student_dict(member) for member in team.members.all()]
        for team in teams.prefetch_related('members')
    }


def check_adding(student, team_name, teams, policies):
    """Check the rules as if a student with no team was added to a team.

    amend_allocation only moves students who are already in a team, so this
    gives the same kind of outcome for a student who is not in one.
    """
    before = current_allocation(teams)
    after = {name: list(members) for name, members in before.items()}
    after[team_name].append(student_dict(student))
    evaluation = evaluate_policies(policies, after)
    old_keys = violation_keys(evaluate_policies(policies, before))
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

    team: ProjectTeam
    hard_problems: list[str] = field(default_factory=list)
    soft_problems: list[str] = field(default_factory=list)
    unchecked: list[str] = field(default_factory=list)

    @property
    def problems(self):
        return self.hard_problems + self.soft_problems + self.unchecked

    @property
    def state(self):
        """'invalid' if a hard rule is broken, 'warning' if only soft rules are,
        'unchecked' if missing answers stopped a rule being checked, otherwise 'valid'.
        """
        if self.hard_problems:
            return 'invalid'
        if self.soft_problems:
            return 'warning'
        return 'unchecked' if self.unchecked else 'valid'

    @property
    def label(self):
        return LABELS[self.state]


def team_statuses(teams, policies):
    """Return a TeamStatus for each of the teams, checked against the rules."""
    evaluation = evaluate_policies(policies, current_allocation(teams))
    statuses = {team.name: TeamStatus(team) for team in teams.prefetch_related('members')}
    for result in evaluation.results:
        for violation in result.violations:
            status = statuses[violation.team_name]
            if result.is_hard:
                status.hard_problems.append(violation.message)
            else:
                status.soft_problems.append(violation.message)
        for entry in result.unchecked:
            statuses[entry.team_name].unchecked.append(entry.message)
    return list(statuses.values())
