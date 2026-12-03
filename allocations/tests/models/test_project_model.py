from django.core.exceptions import ValidationError
from django.test import TestCase

from allocations.models import Project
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
