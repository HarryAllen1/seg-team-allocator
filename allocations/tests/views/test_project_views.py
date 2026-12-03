from django.test import TestCase
from django.urls import reverse

from allocations.models import Project
from allocations.tests.helpers import create_user, log_in_url_for


class ProjectListViewTestCase(TestCase):
    def setUp(self):
        self.url = reverse('project_list')
        self.user = create_user()

    def test_project_page_requires_login(self):
        response = self.client.get(self.url)

        self.assertRedirects(response, log_in_url_for(self.url))

    def test_signed_in_user_can_view_projects(self):
        self.client.force_login(self.user)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'projects/project_list.html')
        self.assertContains(response, 'No projects yet.')

    def test_signed_in_user_can_create_a_project(self):
        self.client.force_login(self.user)

        response = self.client.post(self.url, {'name': 'Research project'})

        project = Project.objects.get()
        self.assertRedirects(response, self.url)
        self.assertEqual(project.name, 'Research project')
        self.assertEqual(project.created_by, self.user)

    def test_blank_project_name_is_rejected(self):
        self.client.force_login(self.user)

        response = self.client.post(self.url, {'name': ''})

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Project.objects.exists())
        self.assertContains(response, 'This field is required.')
