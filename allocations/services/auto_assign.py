"""Suggest and save a team for a student who registered after the teams were made."""

from django.db import transaction

from allocations.models import Team
from allocations.services.allocation import AllocationError
from allocations.services.late_allocation import allocate_late_student


def suggest_team(student):
    """Return (team to join, students who would move). The team is None if a new one is needed.

    Nothing is saved. Raises AllocationError if the student cannot be placed.
    """
    # Two lists in the same order: the teams, and the students in each one.
    teams = []
    rosters = []
    for team in Team.objects.prefetch_related('members'):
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


def next_team_name():
    """Return the first name of the form "Team 1", "Team 2", ... that is not used."""
    names = set(Team.objects.values_list('name', flat=True))
    number = 1
    while f'Team {number}' in names:
        number += 1
    return f'Team {number}'


def save_placement(student, team, movers):
    """Save a suggestion and return the team the student ended up in."""
    with transaction.atomic():
        if team is None:
            team = Team.objects.create(name=next_team_name())
            for member in movers:
                member.teams.clear()
                team.members.add(member)
        team.members.add(student)
    return team
