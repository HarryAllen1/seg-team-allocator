import csv
from io import StringIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from allocations.models import Project, User
from allocations.tests.helpers import STUDENT_NAMES, create_staff, create_superuser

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
        owner = create_staff()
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

    def configure_c_score_rule(self, project, mode, *, max_spread=10):
        response = self.client.post(reverse('project_allocation_settings', args=[project.pk]), {
            'min_team_size': 4,
            'max_team_size': 5,
            'gender_mode': 'ignore',
            'ethnicity_mode': 'ignore',
            'workload_mode': 'ignore',
            'commitment_mode': 'ignore',
            'c_score_mode': mode,
            'c_score_aim': 'similarity',
            'c_score_priority': 1,
            'c_score_max_spread': max_spread,
        })
        self.assertRedirects(response, reverse('project_detail', args=[project.pk]))

    def assign_teams(self, project, *, follow=False):
        return self.client.post(reverse('project_assign_teams', args=[project.pk]), follow=follow)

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
        self.configure_c_score_rule(project, 'soft')

        response = self.assign_teams(project)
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

    def test_regenerating_teams_uses_the_corrected_marks_file(self):
        registrations = REGISTRATIONS[:4]
        missing_email = 'maylin@example.org'
        outsider_email = 'ssuhaan@example.org'
        marks = [
            ('Vivash Pitroda', 'vivash@example.org', 60),
            ('Harry Allen', 'harry@example.org', 61),
            ('Acelya Oksuz', 'acelya@example.org', 62),
            ('Ssuhaan Jaiin', outsider_email, 70),
        ]
        response = self.upload_cohort(registrations, marks)
        self.assertContains(response, 'Imported 4 students: 4 new, 0 updated.')
        report = response.context['report']
        self.assertEqual([row['email'] for row in report['missing']], [missing_email])
        self.assertEqual([row['email'] for row in report['unused']], [outsider_email])
        self.assertContains(response, missing_email)
        self.assertContains(response, outsider_email)
        self.assertFalse(User.objects.filter(email=outsider_email).exists())

        students = User.objects.filter(email__in=[email for _, _, email in registrations])
        student_ids = dict(students.values_list('email', 'pk'))
        expected_scores = {
            'vivash@example.org': 60,
            'harry@example.org': 61,
            'acelya@example.org': 62,
            missing_email: None,
        }
        self.assertEqual(dict(students.values_list('email', 'c_score')), expected_scores)
        project = self.create_project_with_members(students)
        self.configure_c_score_rule(project, 'hard')
        response = self.assign_teams(project, follow=True)
        self.assertContains(response, 'Teams have been assigned for this project.')
        team = project.teams.get()
        self.assertEqual(dict(team.members.values_list('email', 'pk')), student_ids)

        response = self.upload_cohort(registrations, [*marks, ('Maylin Kottarathil', missing_email, 95)])
        self.assertContains(response, 'Imported 4 students: 0 new, 4 updated.')
        self.assertNotContains(response, 'Registered students without a c-score')
        self.assertFalse(User.objects.filter(email=outsider_email).exists())
        self.assertEqual(dict(project.members.values_list('email', 'pk')), student_ids)
        self.assertEqual(dict(team.members.values_list('email', 'pk')), student_ids)
        expected_scores[missing_email] = 95
        self.assertEqual(dict(project.members.values_list('email', 'c_score')), expected_scores)

        self.client.force_login(project.created_by)
        response = self.assign_teams(project, follow=True)
        self.assertContains(response, 'Teams were not assigned')
        self.assertContains(response, 'C-score similarity (spread at most 10 points)')
        self.assertEqual(project.teams.get(), team)

        self.configure_c_score_rule(project, 'hard', max_spread=35)
        response = self.assign_teams(project, follow=True)
        self.assertContains(response, 'Teams have been regenerated for this project.')
        team = project.teams.get()
        self.assertEqual(dict(team.members.values_list('email', 'pk')), student_ids)
        scores = list(team.members.values_list('c_score', flat=True))
        spread = max(scores) - min(scores)
        self.assertEqual(spread, 35)
        self.assertContains(response, f'{team.name}: C-score spread {spread} exceeds the target 10.')
