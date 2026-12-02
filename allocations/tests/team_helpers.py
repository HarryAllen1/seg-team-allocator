from allocations.models import Team, User
from allocations.tests.helpers import create_user


def create_team(name, size):
    """Create a team of `size` students. Their usernames start with the team name."""
    team = Team.objects.create(name=name)
    for number in range(size):
        team.members.add(create_user(f'{name}{number}', first_name=f'{name.title()}{number}'))
    return team


def create_team_with_lone_woman(name):
    """Create a team of 4 where the first student is a woman and the other three are men."""
    team = create_team(name, 4)
    for number, student in enumerate(team.members.order_by('id')):
        student.gender = User.Gender.WOMAN if number == 0 else User.Gender.MAN
        student.save()
    return team
