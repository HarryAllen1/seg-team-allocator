from io import StringIO

from django.core.management import call_command
from django.test import TestCase

from allocations.choices import Ethnicity, Gender, Workload
from allocations.models import Project, ProjectTeam, User
from allocations.services.project_rules import validate_rule_config


class SeedCommandTestCase(TestCase):
    """Tests of the "python manage.py seed" command."""

    def seed(self):
        output = StringIO()
        call_command('seed', stdout=output)
        return output.getvalue()

    def test_seed_creates_102_users(self):
        self.seed()
        self.assertEqual(User.objects.count(), 102)

    def test_seed_creates_superuser_janedoe(self):
        self.seed()
        user = User.objects.get(username='janedoe')
        self.assertEqual(user.get_full_name(), 'Jane Doe')
        self.assertEqual(user.email, 'janedoe@example.org')
        self.assertTrue(user.is_superuser)
        self.assertTrue(user.is_staff)
        self.assertTrue(user.check_password('Allocation123'))

    def test_seed_creates_staff_user_johndoe(self):
        self.seed()
        user = User.objects.get(username='johndoe')
        self.assertEqual(user.get_full_name(), 'John Doe')
        self.assertEqual(user.email, 'johndoe@example.org')
        self.assertFalse(user.is_superuser)
        self.assertTrue(user.is_staff)
        self.assertTrue(user.check_password('Allocation123'))

    def test_janedoe_is_the_only_superuser(self):
        self.seed()
        superusers = User.objects.filter(is_superuser=True)
        self.assertEqual([user.username for user in superusers], ['janedoe'])

    def test_only_janedoe_and_johndoe_are_staff(self):
        self.seed()
        staff = User.objects.filter(is_staff=True).order_by('username')
        self.assertEqual([user.username for user in staff], ['janedoe', 'johndoe'])

    def test_seed_creates_sample_users(self):
        self.seed()
        user = User.objects.get(username='alice.ahmed')
        self.assertEqual(user.first_name, 'Alice')
        self.assertEqual(user.last_name, 'Ahmed')
        self.assertEqual(user.email, 'alice.ahmed@example.org')
        self.assertFalse(user.is_superuser)
        self.assertTrue(user.check_password('Allocation123'))

    def test_seeded_users_are_valid(self):
        self.seed()
        for user in User.objects.all():
            user.full_clean()

    def test_seeding_twice_does_not_create_duplicates(self):
        self.seed()
        self.seed()
        self.assertEqual(User.objects.count(), 102)
        self.assertEqual(Project.objects.count(), 3)
        self.assertEqual(ProjectTeam.objects.count(), 13)

    def test_seed_creates_sample_project_with_populated_teams(self):
        self.seed()
        project = Project.objects.get(name='Sample Group Project')
        teams = {team.name: set(team.members.values_list('username', flat=True)) for team in project.teams.all()}

        self.assertEqual(project.created_by.username, 'johndoe')
        self.assertEqual(project.members.count(), 32)
        self.assertEqual(len(teams), 8)
        self.assertEqual(teams['Team 1'], {'alice.ahmed', 'ben.brown', 'chloe.chen', 'daniel.doe'})
        self.assertEqual(teams['Team 2'], {'emma.evans', 'farah.garcia', 'george.khan', 'hana.novak'})
        self.assertTrue(all(len(members) == 4 for members in teams.values()))
        self.assertIsNotNone(project.allocation_rules)

    def test_seed_creates_projects_in_different_states(self):
        self.seed()
        challenge = Project.objects.get(name='Data Science Challenge')
        sprint = Project.objects.get(name='Design Studio Sprint')

        self.assertEqual(challenge.members.count(), 24)
        self.assertEqual(challenge.teams.count(), 5)
        self.assertTrue(all(team.members.count() in (4, 5) for team in challenge.teams.all()))
        self.assertEqual(
            validate_rule_config(challenge.allocation_rules)['rules']['c_score']['mode'],
            'soft',
        )
        self.assertEqual(sprint.members.count(), 12)
        self.assertEqual(sprint.teams.count(), 0)
        self.assertIsNone(sprint.allocation_rules)

    def test_seed_adds_varied_student_profiles(self):
        self.seed()
        students = User.objects.filter(is_staff=False, is_superuser=False)

        self.assertGreater(students.filter(c_score__isnull=False).count(), 80)
        self.assertGreater(students.filter(c_score__isnull=True).count(), 0)
        self.assertGreater(students.values('gender').distinct().count(), 2)
        self.assertGreater(students.values('ethnicity').distinct().count(), 4)
        self.assertGreater(students.values('workload').distinct().count(), 2)
        self.assertTrue(students.filter(committed=False).exists())
        alice = students.get(username='alice.ahmed')
        ben = students.get(username='ben.brown')
        self.assertEqual(alice.gender, Gender.WOMAN)
        self.assertEqual(alice.ethnicity, Ethnicity.ASIAN)
        self.assertEqual(alice.workload, Workload.REDUCED)
        self.assertIsNone(alice.c_score)
        self.assertIsNotNone(ben.c_score)

    def test_seed_keeps_existing_users(self):
        User.objects.create_user(
            username='alicechen',
            first_name='Alice',
            last_name='Chen',
            email='alicechen@example.org',
            password='Allocation123',
        )
        self.seed()
        self.assertEqual(User.objects.count(), 103)

    def test_seed_reports_how_to_log_in(self):
        output = self.seed()
        self.assertIn('The database now contains 102 users.', output)
        self.assertIn('Seeded 3 sample projects:', output)
        self.assertIn('Sample Group Project: 8 teams', output)
        self.assertIn('Data Science Challenge: 5 teams', output)
        self.assertIn('Design Studio Sprint: no teams yet', output)
        self.assertIn('janedoe', output)
        self.assertIn('johndoe', output)
        self.assertIn('Allocation123', output)
