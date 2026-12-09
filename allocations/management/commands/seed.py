from copy import deepcopy
from decimal import Decimal

from django.core.management.base import BaseCommand

from allocations.choices import Ethnicity, Gender, Workload
from allocations.models import Project, ProjectTeam, User
from allocations.services.project_rules import default_rule_config
from allocations.services.team_names import team_names

FIRST_NAMES = ['Alice', 'Ben', 'Chloe', 'Daniel', 'Emma', 'Farah', 'George', 'Hana', 'Ivan', 'Jade']
LAST_NAMES = ['Ahmed', 'Brown', 'Chen', 'Doe', 'Evans', 'Garcia', 'Khan', 'Novak', 'Patel', 'Smith']
PASSWORD = 'Allocation123'
SAMPLE_TEAMS = {
    'Team 1': ('alice.ahmed', 'ben.brown', 'chloe.chen', 'daniel.doe'),
    'Team 2': ('emma.evans', 'farah.garcia', 'george.khan', 'hana.novak'),
}
SAMPLE_PROJECTS = (
    ('Sample Group Project', 0, 32, 4, 'numbered'),
    ('Data Science Challenge', 24, 24, 5, 'generated'),
    ('Design Studio Sprint', 48, 12, None, 'none'),
)
GENDERS = (Gender.WOMAN, Gender.MAN, Gender.OTHER_NON_BINARY, Gender.NOT_PROVIDED)
ETHNICITIES = (
    Ethnicity.ASIAN,
    Ethnicity.BLACK,
    Ethnicity.MIXED,
    Ethnicity.WHITE,
    Ethnicity.OTHER,
    Ethnicity.NOT_PROVIDED,
)
WORKLOADS = (Workload.REDUCED, Workload.MEET, Workload.EXCEED, Workload.NOT_PROVIDED)


class Command(BaseCommand):
    help = 'Fill the database with sample users. Run "python manage.py unseed" to remove them.'

    def handle(self, *args, **options):
        self.create_user('janedoe', 'Jane', 'Doe', is_superuser=True)
        self.create_user('johndoe', 'John', 'Doe', is_staff=True)
        for first_name in FIRST_NAMES:
            for last_name in LAST_NAMES:
                username = f'{first_name}.{last_name}'.lower()
                self.create_user(username, first_name, last_name)
        seeded_team_members = {username for team in SAMPLE_TEAMS.values() for username in team}
        student_usernames = [
            *SAMPLE_TEAMS['Team 1'],
            *SAMPLE_TEAMS['Team 2'],
            *[
                f'{first_name}.{last_name}'.lower()
                for first_name in FIRST_NAMES
                for last_name in LAST_NAMES
                if f'{first_name}.{last_name}'.lower() not in seeded_team_members
            ],
        ]
        self.add_sample_profiles(student_usernames)
        project_summaries = self.create_sample_projects(student_usernames)
        self.stdout.write(f'The database now contains {User.objects.count()} users.')
        self.stdout.write(f'Seeded {len(project_summaries)} sample projects:')
        for project_name, team_count in project_summaries:
            team_summary = f'{team_count} teams' if team_count else 'no teams yet'
            self.stdout.write(f'  {project_name}: {team_summary}')
        self.stdout.write(f'Log in as "janedoe" (superuser) or "johndoe", with password "{PASSWORD}".')

    def add_sample_profiles(self, usernames):
        for index, username in enumerate(usernames):
            user = User.objects.get(username=username)
            user.gender = GENDERS[index % len(GENDERS)]
            user.ethnicity = ETHNICITIES[index % len(ETHNICITIES)]
            user.workload = WORKLOADS[index % len(WORKLOADS)]
            user.committed = index % 5 != 0
            user.c_score = None if index % 13 == 0 else Decimal(
                f'{38 + (index * 7) % 58}.{(index * 13) % 100:02d}'
            )
            user.save(update_fields=['gender', 'ethnicity', 'workload', 'committed', 'c_score'])

    def create_sample_projects(self, student_usernames):
        creator = User.objects.get(username='johndoe')
        project_summaries = []
        for name, start, member_count, team_size, naming in SAMPLE_PROJECTS:
            project, _ = Project.objects.get_or_create(
                name=name,
                created_by=creator,
                defaults={'allocation_rules': self.sample_rules(name)},
            )
            usernames = student_usernames[start:start + member_count]
            students_by_username = {user.username: user for user in User.objects.filter(username__in=usernames)}
            members = [students_by_username[username] for username in usernames if username in students_by_username]
            project.members.add(*members)
            if team_size is None:
                project_summaries.append((project.name, project.teams.count()))
                continue
            groups = [members[offset:offset + team_size] for offset in range(0, len(members), team_size)]
            if naming == 'numbered':
                names = [f'Team {number}' for number in range(1, len(groups) + 1)]
            else:
                names = team_names(len(groups))
            for team_name, team_members in zip(names, groups):
                team, _ = ProjectTeam.objects.get_or_create(project=project, name=team_name)
                team.members.add(*team_members)
            project_summaries.append((project.name, project.teams.count()))
        return project_summaries

    @staticmethod
    def sample_rules(project_name):
        rules = default_rule_config()
        if project_name == 'Data Science Challenge':
            rules = deepcopy(rules)
            rules['rules']['c_score']['mode'] = 'soft'
            rules['rules']['gender']['mode'] = 'ignore'
            rules['rules']['workload']['mode'] = 'hard'
            rules['rules']['commitment']['mode'] = 'soft'
        if project_name == 'Design Studio Sprint':
            return None
        return rules

    def create_user(self, username, first_name, last_name, is_superuser=False, is_staff=False):
        if User.objects.filter(username=username).exists():
            return
        User.objects.create_user(
            username=username,
            first_name=first_name,
            last_name=last_name,
            email=f'{username}@example.org',
            password=PASSWORD,
            is_superuser=is_superuser,
            is_staff=is_staff or is_superuser,
        )
