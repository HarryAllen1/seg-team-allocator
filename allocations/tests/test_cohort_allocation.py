import csv
from io import StringIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from allocations.models import Project, User
from allocations.tests.helpers import STUDENT_NAMES, create_superuser, create_user

REGISTRATIONS = [(first, last, f'{first.lower()}@example.org') for first, last in STUDENT_NAMES]


def csv_file(name, header, rows):
    content = StringIO()
    writer = csv.writer(content)
    writer.writerow(header)
    writer.writerows(rows)
    return SimpleUploadedFile(name, content.getvalue().encode(), content_type='text/csv')


class CohortAllocationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.superuser = create_superuser()

    def upload_cohort(self, registrations, marks):
        self.client.force_login(self.superuser)
        return self.client.post(reverse('upload_cohort'), {
            'file': csv_file('registrations.csv', ['first_name', 'last_name', 'email'], registrations),
            'marks_file': csv_file('marks.csv', ['name', 'email', 'c-score'], marks),
        }, follow=True)

    def create_project_with_members(self, students):
        owner = create_user('owner')
        self.client.force_login(owner)
        response = self.client.post(reverse('project_list'), {'name': 'Group project'})
        project = Project.objects.get(name='Group project', created_by=owner)
        detail_url = reverse('project_detail', args=[project.pk])
        self.assertRedirects(response, detail_url)

        response = self.client.post(reverse('project_update_members', args=[project.pk]), {
            'members': list(students.values_list('pk', flat=True)),
        })
        self.assertRedirects(response, detail_url)
        return project

    def test_uploaded_marks_are_used_to_assign_and_export_project_teams(self):
        scores = (30, 80, 30, 80, 30, 80, 30, 80)
        marks = [
            (f'{first} {last}', email, score)
            for (first, last, email), score in zip(REGISTRATIONS, scores, strict=True)
        ]
        response = self.upload_cohort(REGISTRATIONS, reversed(marks))
        self.assertContains(response, 'Imported 8 students: 8 new, 0 updated.')
        expected_scores = {email: score for _, email, score in marks}
        students = User.objects.filter(email__in=expected_scores)
        self.assertEqual(dict(students.values_list('email', 'c_score')), expected_scores)

        project = self.create_project_with_members(students)
        self.assertCountEqual(project.members.values_list('email', flat=True), expected_scores)

        response = self.client.post(reverse('project_assign_teams', args=[project.pk]))
        self.assertRedirects(response, reverse('project_detail', args=[project.pk]))
        teams = list(project.teams.prefetch_related('members'))
        self.assertEqual(len(teams), 2)
        team_by_email = {}
        for team in teams:
            members = list(team.members.all())
            self.assertEqual(len(members), 4)
            scores = [member.c_score for member in members]
            self.assertLessEqual(max(scores) - min(scores), 10)
            team_by_email.update((member.email, team.name) for member in members)
        self.assertCountEqual(team_by_email, expected_scores)

        response = self.client.get(reverse('export_project_allocation', args=[project.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'text/csv')
        rows = csv.reader(StringIO(response.content.decode()))
        self.assertEqual(next(rows), ['first_name', 'last_name', 'email', 'team'])
        expected_rows = [[first, last, email, team_by_email[email]] for first, last, email in REGISTRATIONS]
        self.assertCountEqual(rows, expected_rows)
