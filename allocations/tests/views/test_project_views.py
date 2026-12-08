import csv
from io import StringIO
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib import messages
from django.contrib.messages import get_messages
from django.test import TestCase
from django.urls import reverse

from allocations.models import Project, ProjectTeam
from allocations.services.project_rules import default_rule_config
from allocations.services.team_names import team_names
from allocations.tests.helpers import (
    STUDENT_NAMES,
    create_staff,
    create_user,
    log_in_url_for,
)


class ProjectListViewTestCase(TestCase):
    def setUp(self):
        self.url = reverse('project_list')
        self.user = create_staff()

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
        self.assertRedirects(
            response,
            reverse('project_detail', args=[project.id]),
        )
        self.assertEqual(project.name, 'Research project')
        self.assertEqual(project.created_by, self.user)

    def test_project_list_links_to_each_project(self):
        project = Project.objects.create(name='Research project', created_by=self.user)
        self.client.force_login(self.user)

        response = self.client.get(self.url)

        self.assertContains(
            response,
            f'href="{reverse("project_detail", args=[project.id])}">Research project</a>',
        )

    def test_blank_project_name_is_rejected(self):
        self.client.force_login(self.user)

        response = self.client.post(self.url, {'name': ''})

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Project.objects.exists())
        self.assertContains(response, 'This field is required.')


class ProjectDetailViewTestCase(TestCase):
    def setUp(self):
        self.creator = create_user('creator')
        self.member = create_user('member')
        self.project = Project.objects.create(
            name='Research project',
            created_by=self.creator,
        )
        self.url = reverse('project_detail', args=[self.project.id])

    def test_project_detail_requires_login(self):
        response = self.client.get(self.url)

        self.assertRedirects(response, log_in_url_for(self.url))

    def test_added_user_can_see_their_membership(self):
        self.project.members.add(self.member)
        self.client.force_login(self.member)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'You are a member')
        self.assertContains(response, self.member.username)
        self.assertNotContains(response, 'Update project')
        self.assertNotContains(response, 'Update members')
        self.assertNotContains(response, 'Delete project')
        self.assertContains(response, 'The project creator has not yet assigned teams.')

    def test_project_member_without_a_team_cannot_see_other_project_members(self):
        other_member = create_user('othermember')
        self.project.members.add(self.member, other_member)
        self.client.force_login(self.member)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'The project creator has not yet assigned teams.')
        self.assertNotContains(response, other_member.email)

    def test_user_who_is_not_a_project_member_cannot_view_project_details(self):
        outsider = create_user('outsider')
        self.client.force_login(outsider)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 403)

    def test_project_member_can_only_see_their_own_team(self):
        other_members = [create_user(f'teammate{index}') for index in range(1, 4)]
        hidden_members = [create_user(f'otherteam{index}') for index in range(1, 5)]
        self.project.members.add(self.member, *other_members, *hidden_members)
        own_team = ProjectTeam.objects.create(project=self.project, name='Team 1')
        own_team.members.add(self.member, *other_members)
        other_team = ProjectTeam.objects.create(project=self.project, name='Team 2')
        other_team.members.add(*hidden_members)
        self.client.force_login(self.member)

        response = self.client.get(self.url)

        self.assertContains(response, 'Team 1')
        self.assertNotContains(response, 'Team 2')
        for teammate in other_members:
            self.assertContains(response, teammate.email)
        for hidden_member in hidden_members:
            self.assertNotContains(response, hidden_member.email)

    def test_member_assigned_by_project_allocator_can_see_their_allocated_team(self):
        teammates = [create_user(f'generated{index}') for index in range(1, 4)]
        self.project.members.add(self.member, *teammates)
        self.client.force_login(self.creator)

        assign_response = self.client.post(
            reverse('project_assign_teams', args=[self.project.id]),
        )
        self.assertRedirects(assign_response, self.url)
        self.assertTrue(self.project.teams.filter(members=self.member).exists())

        self.client.force_login(self.member)
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'The project creator has not yet assigned teams.')
        for teammate in teammates:
            self.assertContains(response, teammate.email)

    def test_staff_and_superuser_project_members_are_assigned_to_teams(self):
        members = [create_user(f'generated{index}') for index in range(1, 4)]
        staff_member = create_user('staffmember')
        staff_member.is_staff = True
        staff_member.save(update_fields=['is_staff'])
        superuser_member = create_user('supermember', is_superuser=True)
        members.extend((staff_member, superuser_member))
        self.project.members.add(*members)
        self.client.force_login(self.creator)

        assign_response = self.client.post(
            reverse('project_assign_teams', args=[self.project.id]),
        )
        self.assertRedirects(assign_response, self.url)
        self.assertEqual(
            sum(team.members.count() for team in self.project.teams.all()),
            len(members),
        )

        self.client.force_login(staff_member)
        staff_response = self.client.get(self.url)
        self.assertContains(staff_response, staff_member.email)
        self.assertNotContains(
            staff_response,
            'The project creator has not yet assigned teams.',
        )

        self.client.force_login(superuser_member)
        superuser_response = self.client.get(self.url)
        self.assertContains(superuser_response, superuser_member.email)
        self.assertNotContains(
            superuser_response,
            'The project creator has not yet assigned teams.',
        )

    def test_user_in_project_team_can_view_team_without_project_membership(self):
        self.project.members.add(self.member)
        team = ProjectTeam.objects.create(project=self.project, name='Team 1')
        team.members.add(self.member)
        teammate = create_user('teammate')
        team.members.add(teammate)
        self.client.force_login(teammate)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, teammate.email)
        self.assertContains(response, self.member.email)

    def test_creator_can_see_all_project_teams_and_unassigned_members(self):
        assigned_member = create_user('assigned')
        unassigned_member = create_user('unassigned')
        self.project.members.add(assigned_member, unassigned_member)
        team = ProjectTeam.objects.create(project=self.project, name='Team 1')
        team.members.add(assigned_member)
        self.client.force_login(self.creator)

        response = self.client.get(self.url)

        self.assertContains(response, 'Team 1')
        self.assertContains(response, assigned_member.email)
        self.assertContains(response, 'Not assigned to a team')
        self.assertContains(response, unassigned_member.email)
        self.assertContains(response, f'href="mailto:{assigned_member.email}"')

    def test_project_creator_can_update_project_name(self):
        self.client.force_login(self.creator)

        response = self.client.post(
            reverse('project_update', args=[self.project.id]),
            {'name': 'Updated project'},
        )

        self.assertRedirects(response, self.url)
        self.project.refresh_from_db()
        self.assertEqual(self.project.name, 'Updated project')

    def test_project_creator_can_assign_users(self):
        existing_member = create_user('existingmember')
        self.project.members.add(existing_member)
        self.client.force_login(self.creator)

        response = self.client.post(
            reverse('project_update_members', args=[self.project.id]),
            {'members': [self.member.id]},
        )

        self.assertRedirects(response, self.url)
        self.assertQuerySetEqual(
            self.project.members.order_by('username'),
            [existing_member, self.member],
        )

    def test_project_creator_can_assign_teams_using_the_existing_allocator(self):
        students = [create_user(f'student{index}') for index in range(4)]
        self.project.members.add(*students)
        outsider = create_user('outsider')
        self.client.force_login(self.creator)

        response = self.client.post(
            reverse('project_assign_teams', args=[self.project.id]),
        )

        self.assertRedirects(response, self.url)
        teams = list(self.project.teams.prefetch_related('members'))
        self.assertEqual([team.name for team in teams], team_names(1))
        self.assertCountEqual(list(teams[0].members.all()), students)
        self.assertNotIn(outsider, teams[0].members.all())

    def test_project_creator_can_regenerate_teams_after_members_change(self):
        students = [create_user(f'student{index}') for index in range(5)]
        self.project.members.add(*students[:4])
        self.client.force_login(self.creator)
        assign_url = reverse('project_assign_teams', args=[self.project.id])
        self.client.post(assign_url)

        self.project.members.add(students[4])
        response = self.client.post(assign_url)

        self.assertRedirects(response, self.url)
        self.assertEqual(
            sum(team.members.count() for team in self.project.teams.all()),
            5,
        )
        self.assertTrue(self.project.teams.filter(members=students[4]).exists())

    def test_failed_team_regeneration_preserves_existing_teams(self):
        students = [create_user(first.lower(), first, last) for first, last in STUDENT_NAMES[:4]]
        self.project.members.add(*students)
        self.client.force_login(self.creator)
        assign_url = reverse('project_assign_teams', args=[self.project.id])
        self.assertRedirects(self.client.post(assign_url), self.url)
        original_team = self.project.teams.get()
        original_roster = list(original_team.members.all())
        self.assertCountEqual(original_roster, students)
        original_rows = self._download_project_allocation_rows()
        self.assertCountEqual(original_rows, [
            [student.first_name, student.last_name, student.email, original_team.name]
            for student in original_roster
        ])

        new_members = [create_user(first.lower(), first, last) for first, last in STUDENT_NAMES[4:6]]
        response = self.client.post(
            reverse('project_update_members', args=[self.project.id]),
            {'members': [member.pk for member in new_members]},
        )
        self.assertRedirects(response, self.url)

        response = self.client.post(assign_url, follow=True)

        self.assertRedirects(response, self.url)
        self.assertContains(
            response,
            'Teams were not assigned: The commitment Yes group has 6 students '
            'and cannot form teams of 4 to 5.',
        )
        team = self.project.teams.get()
        self.assertEqual(team, original_team)
        self.assertEqual(team.name, original_team.name)
        self.assertCountEqual(team.members.all(), original_roster)
        self.assertCountEqual(self.project.members.all(), students + new_members)
        self.assertCountEqual(response.context['unassigned_members'], new_members)
        self.assertCountEqual(self._download_project_allocation_rows(), original_rows)

    def _download_project_allocation_rows(self):
        export = self.client.get(reverse('export_project_allocation', args=[self.project.id]))
        self.assertEqual(export.status_code, 200)
        self.assertEqual(export['Content-Type'], 'text/csv')
        rows = csv.reader(StringIO(export.content.decode()))
        self.assertEqual(next(rows), ['first_name', 'last_name', 'email', 'team'])
        return list(rows)

    def test_non_creator_cannot_assign_or_regenerate_teams(self):
        self.project.members.add(self.member)
        self.client.force_login(self.member)

        response = self.client.post(
            reverse('project_assign_teams', args=[self.project.id]),
        )

        self.assertEqual(response.status_code, 403)
        self.assertFalse(self.project.teams.exists())

    def test_assign_teams_button_changes_to_regenerate_after_assignment(self):
        self.client.force_login(self.creator)

        response = self.client.get(self.url)

        self.assertContains(response, 'Assign teams')
        self.assertNotContains(response, 'Regenerate teams')

        self.project.teams.create(name='Team 1')
        response = self.client.get(self.url)

        self.assertContains(response, 'Regenerate teams')
        self.assertContains(response, 'data-bs-target="#regenerate-teams-')
        self.assertContains(response, 'This will replace the current teams')
        self.assertContains(response, 'data-bs-dismiss="modal"')

    def test_creator_sees_csv_download_after_teams_are_assigned(self):
        self.project.teams.create(name='Team 1')
        self.client.force_login(self.creator)

        response = self.client.get(self.url)

        self.assertContains(
            response,
            reverse('export_project_allocation', args=[self.project.id]),
        )

    def test_creator_does_not_see_csv_download_before_teams_are_assigned(self):
        self.client.force_login(self.creator)

        response = self.client.get(self.url)

        self.assertNotContains(
            response,
            reverse('export_project_allocation', args=[self.project.id]),
        )

    def test_add_users_form_only_offers_users_not_already_added(self):
        self.project.members.add(self.member)
        self.client.force_login(self.creator)

        response = self.client.get(self.url)

        choices = response.context['members_form'].fields['members'].queryset
        self.assertNotIn(self.member, choices)
        self.assertIn(self.creator, choices)

    def test_added_user_cannot_be_added_again_by_submitting_form(self):
        self.project.members.add(self.member)
        self.client.force_login(self.creator)

        response = self.client.post(
            reverse('project_update_members', args=[self.project.id]),
            {'members': [self.member.id]},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.project.members.count(), 1)
        self.assertContains(response, 'Select a valid choice')

    def test_project_creator_can_remove_a_member(self):
        self.project.members.add(self.member)
        team = ProjectTeam.objects.create(project=self.project, name='Team 1')
        team.members.add(self.member)
        self.client.force_login(self.creator)

        response = self.client.post(
            reverse(
                'project_remove_member',
                args=[self.project.id, self.member.id],
            ),
        )

        self.assertRedirects(response, self.url)
        self.assertFalse(self.project.members.filter(pk=self.member.pk).exists())
        self.assertFalse(team.members.filter(pk=self.member.pk).exists())

    def test_remove_member_button_opens_a_confirmation_modal(self):
        self.project.members.add(self.member)
        self.client.force_login(self.creator)

        response = self.client.get(self.url)

        self.assertContains(response, 'data-bs-toggle="modal"')
        self.assertContains(response, 'Remove member?')
        self.assertContains(response, 'data-bs-dismiss="modal"')
        self.assertContains(response, 'name="csrfmiddlewaretoken"')
        self.assertContains(response, 'This will remove member from Research project')

    def test_project_creator_can_remove_themselves(self):
        self.project.members.add(self.creator)
        self.client.force_login(self.creator)

        response = self.client.post(
            reverse(
                'project_remove_member',
                args=[self.project.id, self.creator.id],
            ),
        )

        self.assertRedirects(response, self.url)
        self.assertFalse(self.project.members.filter(pk=self.creator.pk).exists())

    def test_non_creator_cannot_remove_a_member(self):
        self.project.members.add(self.member)
        self.client.force_login(self.member)

        response = self.client.post(
            reverse(
                'project_remove_member',
                args=[self.project.id, self.member.id],
            ),
        )

        self.assertEqual(response.status_code, 403)
        self.assertTrue(self.project.members.filter(pk=self.member.pk).exists())

    def test_project_creator_can_delete_project(self):
        self.client.force_login(self.creator)

        response = self.client.post(reverse('project_delete', args=[self.project.id]))

        self.assertRedirects(response, reverse('project_list'))
        self.assertFalse(Project.objects.filter(pk=self.project.id).exists())

    def test_delete_project_button_opens_a_confirmation_modal(self):
        self.client.force_login(self.creator)

        response = self.client.get(self.url)

        self.assertContains(response, 'data-bs-target="#delete-project-')
        self.assertContains(response, 'Delete Research project?')
        self.assertContains(response, 'This will permanently delete this project')
        self.assertContains(response, 'data-bs-dismiss="modal"')
        self.assertContains(response, 'name="csrfmiddlewaretoken"')

    def test_non_creator_cannot_modify_project_name(self):
        self.client.force_login(self.member)

        response = self.client.post(
            reverse('project_update', args=[self.project.id]),
            {'name': 'Unauthorized update'},
        )

        self.assertEqual(response.status_code, 403)
        self.project.refresh_from_db()
        self.assertEqual(self.project.name, 'Research project')

    def test_non_creator_cannot_assign_users(self):
        self.client.force_login(self.member)

        response = self.client.post(
            reverse('project_update_members', args=[self.project.id]),
            {'members': [self.member.id]},
        )

        self.assertEqual(response.status_code, 403)
        self.assertFalse(self.project.members.exists())

    def test_non_creator_cannot_delete_project(self):
        self.client.force_login(self.member)

        response = self.client.post(reverse('project_delete', args=[self.project.id]))

        self.assertEqual(response.status_code, 403)
        self.assertTrue(Project.objects.filter(pk=self.project.id).exists())

    def test_project_detail_returns_not_found_for_unknown_project(self):
        self.client.force_login(self.member)

        response = self.client.get(reverse('project_detail', args=[9999]))

        self.assertEqual(response.status_code, 404)


class StudentProjectAccessTestCase(TestCase):
    def setUp(self):
        self.url = reverse('project_list')
        self.staff = create_staff()
        self.student = create_user('student')

    def test_student_cannot_create_a_project(self):
        self.client.force_login(self.student)

        response = self.client.post(self.url, {'name': 'Sneaky project'})

        self.assertEqual(response.status_code, 403)
        self.assertFalse(Project.objects.exists())

    def test_student_is_not_shown_the_create_form(self):
        self.client.force_login(self.student)

        response = self.client.get(self.url)

        self.assertIsNone(response.context['form'])
        self.assertNotContains(response, 'Create project')

    def test_student_only_sees_projects_they_belong_to(self):
        theirs = Project.objects.create(name='Their project', created_by=self.staff)
        Project.objects.create(name='Other project', created_by=self.staff)
        theirs.members.add(self.student)
        self.client.force_login(self.student)

        response = self.client.get(self.url)

        self.assertContains(response, 'Their project')
        self.assertNotContains(response, 'Other project')

    def test_staff_can_create_a_project(self):
        self.client.force_login(self.staff)

        self.client.post(self.url, {'name': 'Staff project'})

        self.assertTrue(Project.objects.filter(name='Staff project').exists())

    def test_members_form_only_offers_students(self):
        project = Project.objects.create(name='Project', created_by=self.staff)
        superuser = create_user('boss', is_superuser=True)
        self.client.force_login(self.staff)

        response = self.client.get(reverse('project_detail', args=[project.id]))
        choices = response.context['members_form'].fields['members'].queryset

        self.assertIn(self.student, choices)
        self.assertNotIn(self.staff, choices)
        self.assertNotIn(superuser, choices)


class ProjectUpdateInvalidTest(TestCase):

    # line 132: invalid name re-renders the detail page
    def test_invalid_project_update_rerenders_detail_with_form_errors(self):
        staff = create_staff()
        project = Project.objects.create(name='Original name', created_by=staff)
        self.client.force_login(staff)

        response = self.client.post(reverse('project_update', args=[project.pk]), {'name': ''})

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'projects/project_detail.html')
        self.assertTrue(response.context['project_form'].errors)
        project.refresh_from_db()
        self.assertEqual(project.name, 'Original name')


class ProjectAssignTeamsMessagesTest(TestCase):

    def setUp(self):
        self.creator = create_staff()
        self.members = [create_user(f'member{index}') for index in range(4)]
        self.project = Project.objects.create(
            name='Research project', created_by=self.creator, allocation_rules=default_rule_config(),
        )
        self.project.members.add(*self.members)
        self.client.force_login(self.creator)
        self.url = reverse('project_assign_teams', args=[self.project.pk])

    def fake_run(self, **overrides):
        fields = {
            'succeeded': True,
            'error': None,
            'allocation': {'Team 1': [{'email': member.email} for member in self.members]},
            'evaluation': None,
            'warnings': [],
            'search_limited': False,
        }
        fields.update(overrides)
        return SimpleNamespace(**fields)

    def post_with_run(self, run):
        with patch('allocations.views.project_views.run_project_allocation', return_value=run):
            response = self.client.post(self.url)
        self.assertRedirects(
            response, reverse('project_detail', args=[self.project.pk]), fetch_redirect_response=False,
        )
        return [(message.level, str(message)) for message in get_messages(response.wsgi_request)]

    # line 184: a student who created the project cannot assign once rules are set
    def test_student_creator_cannot_assign_teams_when_rules_are_set(self):
        student = create_user('student_creator')
        self.assertTrue(student.is_student)
        project = Project.objects.create(
            name='Student project', created_by=student, allocation_rules=default_rule_config(),
        )
        project.members.add(*self.members)
        self.client.force_login(student)

        response = self.client.post(reverse('project_assign_teams', args=[project.pk]))

        self.assertEqual(response.status_code, 403)
        self.assertFalse(project.teams.exists())

    # line 203: evaluation breaks a hard condition
    def test_hard_condition_violation_is_reported(self):
        evaluation = SimpleNamespace(is_valid=False, soft_results=[])

        notes = self.post_with_run(self.fake_run(evaluation=evaluation))

        self.assertIn(
            (messages.ERROR, 'The allocation breaks a hard condition. Review the teams before using them.'),
            notes,
        )

    def test_soft_rule_issues_are_counted_and_reported(self):
        evaluation = SimpleNamespace(
            is_valid=True,
            soft_results=[SimpleNamespace(violations=['a', 'b']), SimpleNamespace(violations=['c'])],
        )

        notes = self.post_with_run(self.fake_run(evaluation=evaluation))

        warning = 'The teams have 1 warning(s) across 1 rule(s). Open Warnings on this page to see them.'
        self.assertIn((messages.WARNING, warning), notes)
        self.assertFalse(any('hard condition' in text for _, text in notes))

    # line 210: allocator search limit
    def test_search_limit_is_reported(self):
        notes = self.post_with_run(self.fake_run(search_limited=True))

        self.assertIn((messages.WARNING, 'The allocator reached its search limit.'), notes)

    def test_clean_run_reports_no_warnings(self):
        self.project.allocation_rules['rules']['ethnicity']['mode'] = 'ignore'
        self.project.save()
        evaluation = SimpleNamespace(is_valid=True, soft_results=[SimpleNamespace(violations=[])])

        notes = self.post_with_run(self.fake_run(evaluation=evaluation))

        self.assertEqual([level for level, _ in notes], [messages.SUCCESS])