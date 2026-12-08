import csv
from io import StringIO

from django.test import TestCase
from django.urls import reverse

from allocations.models import Project, ProjectTeam
from allocations.services.team_names import team_names
from allocations.tests.helpers import create_user, rules_form_data


class ProjectWorkflowIntegrationTestCase(TestCase):
    def test_project_lifecycle_from_creation_through_team_export_and_deletion(self):
        creator = create_user('workflowcreator')
        creator.is_staff = True
        creator.save()
        students = [create_user(f'workflowstudent{index}') for index in range(8)]
        self.client.force_login(creator)

        response = self.client.post(reverse('project_create'), {'name': 'Research project', **rules_form_data()})

        project = Project.objects.get(name='Research project')
        detail_url = reverse('project_detail', args=[project.pk])
        self.assertRedirects(response, reverse('project_add_users', args=[project.pk]))
        self.assertEqual(project.created_by, creator)

        response = self.client.post(
            reverse('project_add_users', args=[project.pk]),
            {'members': [student.pk for student in students], 'action': 'add'},
        )

        self.assertRedirects(response, reverse('project_add_users', args=[project.pk]))
        self.assertCountEqual(project.members.all(), students)

        response = self.client.post(reverse('project_assign_teams', args=[project.pk]))

        self.assertRedirects(response, detail_url)
        teams = list(project.teams.prefetch_related('members'))
        self.assertEqual(len(teams), 2)
        self.assertEqual(
            {team.name for team in teams},
            set(team_names(2)),
        )
        self.assertTrue(all(team.members.count() == 4 for team in teams))
        allocated_students = [
            student
            for team in teams
            for student in team.members.all()
        ]
        self.assertCountEqual(allocated_students, students)

        team_by_student = {
            student.pk: team
            for team in teams
            for student in team.members.all()
        }
        viewed_student = students[0]
        viewed_team = team_by_student[viewed_student.pk]
        self.client.force_login(viewed_student)

        response = self.client.get(detail_url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, viewed_team.name)
        for teammate in viewed_team.members.all():
            self.assertContains(response, teammate.email)
        for other_team in teams:
            if other_team != viewed_team:
                for other_member in other_team.members.all():
                    self.assertNotContains(response, other_member.email)

        response = self.client.get(reverse('export_project_allocation', args=[project.pk]))
        self.assertEqual(response.status_code, 403)

        self.client.force_login(creator)
        response = self.client.get(reverse('export_project_allocation', args=[project.pk]))
        rows = list(csv.DictReader(StringIO(response.content.decode())))
        expected_rows = {
            (student.first_name, student.last_name, student.email, team.name)
            for team in teams
            for student in team.members.all()
        }
        exported_rows = {
            (row['first_name'], row['last_name'], row['email'], row['team'])
            for row in rows
        }
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(rows), len(students))
        self.assertEqual(exported_rows, expected_rows)

        response = self.client.post(reverse('project_delete', args=[project.pk]))

        self.assertRedirects(response, reverse('project_list'))
        self.assertFalse(Project.objects.filter(pk=project.pk).exists())
        self.assertFalse(ProjectTeam.objects.filter(project_id=project.pk).exists())
        self.assertEqual(self.client.get(detail_url).status_code, 404)
