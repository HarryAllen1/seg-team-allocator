from allocations.choices import Ethnicity, Gender
from allocations.models import Project, ProjectTeam, User
from allocations.tests.helpers import create_user

DISCLOSED_ETHNICITIES = [value for value in Ethnicity.values if value != Ethnicity.NOT_PROVIDED]
# Two women, then two men, and so on, so nobody is the only one of their gender in a team of 4 or 5.
PAIRED_GENDERS = [Gender.WOMAN, Gender.WOMAN, Gender.MAN, Gender.MAN]

def default_project():
    """Return the one project that tests about moving and assigning students work in."""
    project = Project.objects.first()
    if project is None:
        organiser = User.objects.create_user('organiser', email='organiser@example.org', is_staff=True)
        project = create_project(organiser)
    return project


def create_team(name, size):
    """Create a team of `size` students in the default project."""
    return create_project_team(default_project(), name, size)


def create_team_with_lone_woman(name):
    """Create a team of 4 where the first student is a woman and the other three are men."""
    return make_one_woman(create_team(name, 4))


def make_one_woman(team):
    """Make the first student in a team a woman and the others men. Return the team."""
    for number, student in enumerate(team.members.order_by('id')):
        student.gender = User.Gender.WOMAN if number == 0 else User.Gender.MAN
        student.save()
    return team


def create_project(creator, name='Coding lab'):
    return Project.objects.create(name=name, created_by=creator)


def create_project_team(project, name, size):
    """Create a project team of `size` students, who are also members of the project.

    Their usernames start with the team name.
    """
    team = ProjectTeam.objects.create(project=project, name=name)
    for number in range(size):
        student = create_user(f'{name}{number}', first_name=f'{name.title()}{number}')
        student.ethnicity = DISCLOSED_ETHNICITIES[number % len(DISCLOSED_ETHNICITIES)]
        student.gender = PAIRED_GENDERS[number % len(PAIRED_GENDERS)]
        student.save(update_fields=['ethnicity', 'gender'])
        project.members.add(student)
        team.members.add(student)
    return team
