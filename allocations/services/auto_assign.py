"""Suggest and save a team for a student who registered after the teams were made."""

from django.db import transaction

from allocations.models import ProjectTeam
from allocations.services.allocation import AllocationError
from allocations.services.late_allocation import allocate_late_student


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

    new_rosters = allocate_late_student(rosters, student).teams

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
    """Return the first name of the form "Team 1", "Team 2", ... not used in the project."""
    names = set(project.teams.values_list('name', flat=True))
    number = 1
    while f'Team {number}' in names:
        number += 1
    return f'Team {number}'


def save_placement(student, project, team, movers):
    """Save a suggestion and return the team the student ended up in."""
    with transaction.atomic():
        if team is None:
            team = ProjectTeam.objects.create(project=project, name=next_team_name(project))
            for member in movers:
                # Leave the old team in this project only. Other projects are not touched.
                for old_team in member.project_teams.filter(project=project):
                    old_team.members.remove(member)
                team.members.add(member)
        team.members.add(student)
    return team
