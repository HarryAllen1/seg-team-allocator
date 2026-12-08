from django.core.exceptions import ValidationError
from django.test import TestCase

from allocations.models import Project, ProjectTeam
from allocations.tests.helpers import create_user


class ProjectModelTestCase(TestCase):
    def test_project_records_its_creator_and_creation_time(self):
        user = create_user()

        project = Project.objects.create(name='Research project', created_by=user)

        self.assertEqual(project.created_by, user)
        self.assertIsNotNone(project.created_at)
        self.assertEqual(list(Project.objects.filter(created_by=user)), [project])

    def test_project_name_is_required(self):
        project = Project(name='', created_by=create_user())

        with self.assertRaises(ValidationError):
            project.full_clean()

    def test_str_returns_name(self):
        project = Project.objects.create(name='Research project', created_by=create_user())

        self.assertEqual(str(project), 'Research project')

    def test_project_team_str_shows_project_and_team_name(self):
        project = Project.objects.create(name='Research project', created_by=create_user())
        team = ProjectTeam.objects.create(project=project, name='Team 1')

        self.assertEqual(str(team), 'Research project: Team 1')