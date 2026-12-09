"""Suggest and save a team for a student who registered after the teams were made."""

from django.db import transaction

from allocations.models import ProjectTeam
from allocations.services.allocation import AllocationError
from allocations.services.late_allocation import allocate_late_student
from allocations.services.project_rules import options_for_rules
from allocations.services.team_names import next_team_name as next_generated_team_name


def suggest_team(student, project):
    """Return (team to join, students who would move). The team is None if a new one is needed.

    Nothing is saved. Raises AllocationError if the student cannot be placed.
    """
    # Two lists in the same order: the teams, and the students in each one.
    teams = []
    rosters = []
    for team in project.teams.order_by('pk').prefetch_related('members'):
        members = list(team.members.all())
        # The late allocator cannot use a team with no members.
        if members:
            teams.append(team)
            rosters.append(members)
    if not teams:
        raise AllocationError('There are no teams yet. Run the allocation first.')

    new_rosters = allocate_late_student(rosters, student, options_for_rules(project.allocation_rules)).teams

    # The allocator returns the old teams in the same order.
    for number, team in enumerate(teams):
        if student in new_rosters[number]:
            return team, []

    # The student is not in an old team, so they are in a new one, added at the end.
    movers = list(new_rosters[-1])
    movers.remove(student)
    return None, movers


def suggestion_code(team, movers):
    """Return a short text of a suggestion, such as "7:[]" or "new:[3, 8, 9]"."""
    team_id = team.id if team else 'new'
    mover_ids = sorted(member.id for member in movers)
    return f'{team_id}:{mover_ids}'


def next_team_name(project):
    """Return an unused adjective-animal name for a new project team."""
    names = set(project.teams.values_list('name', flat=True))
    return next_generated_team_name(names)


def save_placement(student, project, team, movers):
    """Save a suggestion and return the team the student ended up in."""
    with transaction.atomic():
        if team is None:
            team = ProjectTeam.objects.create(project=project, name=next_team_name(project))
            for member in movers:
                for old_team in member.project_teams.filter(project=project):
                    old_team.members.remove(member)
                team.members.add(member)
        team.members.add(student)
    return team
