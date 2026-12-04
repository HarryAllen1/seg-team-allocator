import csv
from io import StringIO

from django.test import TestCase
from django.urls import reverse

from allocations.models import Project, ProjectTeam
from allocations.tests.helpers import create_user, log_in_url_for


class ExportProjectAllocationViewTestCase(TestCase):
    def setUp(self):
        self.creator = create_user('creator')
        self.member = create_user('member')
        self.project = Project.objects.create(name='Research project', created_by=self.creator)
        self.team = ProjectTeam.objects.create(project=self.project, name='Team 1')
        self.team.members.add(self.member)
        self.url = reverse('export_project_allocation', args=[self.project.id])

    def test_export_requires_login(self):
        response = self.client.get(self.url)

        self.assertRedirects(response, log_in_url_for(self.url))

    def test_only_the_project_creator_can_download_csv(self):
        self.client.force_login(self.member)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 403)

    def test_creator_downloads_csv_with_the_existing_header_and_team_assignment(self):
        self.client.force_login(self.creator)

        response = self.client.get(self.url)
        rows = list(csv.reader(StringIO(response.content.decode())))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'text/csv')
        self.assertEqual(
            response['Content-Disposition'],
            'attachment; filename="research-project-allocation.csv"',
        )
        self.assertEqual(rows[0], ['first_name', 'last_name', 'email', 'team'])
        self.assertEqual(rows[1], [
            self.member.first_name,
            self.member.last_name,
            self.member.email,
            self.team.name,
        ])

    def test_project_name_is_cleaned_for_the_download_filename(self):
        self.project.name = 'Research / Project: 2026!'
        self.project.save()
        self.client.force_login(self.creator)

        response = self.client.get(self.url)

        self.assertEqual(
            response['Content-Disposition'],
            'attachment; filename="research-project-2026-allocation.csv"',
        )

    def test_name_without_slug_characters_uses_a_safe_fallback_filename(self):
        self.project.name = '研究'
        self.project.save()
        self.client.force_login(self.creator)

        response = self.client.get(self.url)

        self.assertEqual(
            response['Content-Disposition'],
            f'attachment; filename="project-{self.project.id}-allocation.csv"',
        )

    def test_export_contains_only_teams_from_requested_project(self):
        other_creator = create_user('othercreator')
        other_project = Project.objects.create(name='Other project', created_by=other_creator)
        other_team = ProjectTeam.objects.create(project=other_project, name='Team 9')
        other_member = create_user('othermember')
        other_team.members.add(other_member)
        self.client.force_login(self.creator)

        response = self.client.get(self.url)
        rows = list(csv.reader(StringIO(response.content.decode())))

        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1][2], self.member.email)
        self.assertNotIn(other_member.email, response.content.decode())
