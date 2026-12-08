"""Tests of the page for adding students to a project."""

from django.test import TestCase
from django.urls import reverse

from allocations.models import Project, ProjectTeam, User
from allocations.tests.helpers import (
    create_staff,
    create_superuser,
    create_user,
    log_in_url_for,
    messages_in,
)
from allocations.tests.team_helpers import create_project


class ProjectAddUsersTestCase(TestCase):

    def setUp(self):
        self.creator = create_superuser()
        self.staff = create_staff()
        self.student = create_user('ann', 'Ann', 'Lee')
        self.project = create_project(self.creator)
        self.url = reverse('project_add_users', args=[self.project.id])
        self.client.force_login(self.creator)

    def tick_box(self, user):
        return f'name="members" value="{user.id}"'

    def add(self, data):
        return self.client.post(self.url, data, follow=True)

    def test_url(self):
        self.assertEqual(self.url, f'/projects/{self.project.id}/members/add/')

    def test_requires_log_in(self):
        self.client.logout()
        self.assertRedirects(self.client.get(self.url), log_in_url_for(self.url))

    def test_only_the_creator_may_use_it(self):
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.client.post(self.url, {'action': 'add'}).status_code, 403)
        self.assertFalse(self.project.members.exists())

    def test_project_page_links_to_it(self):
        response = self.client.get(reverse('project_detail', args=[self.project.id]))
        self.assertContains(response, f'href="{self.url}"')

    def test_it_links_to_the_csv_import_for_the_project(self):
        response = self.client.get(self.url)
        self.assertContains(response, f'href="{reverse("project_import_cohort", args=[self.project.id])}"')

    def test_ids_that_are_not_numbers_are_ignored(self):
        self.add({'action': 'add', 'members': ['²', 'abc', self.student.id]})
        self.assertEqual(list(self.project.members.all()), [self.student])

    def test_students_have_a_tick_box(self):
        response = self.client.get(self.url)
        self.assertContains(response, self.tick_box(self.student))
        self.assertContains(response, 'ann@example.org')

    def test_staff_and_superusers_are_listed_without_a_tick_box(self):
        response = self.client.get(self.url)
        self.assertContains(response, 'Staff and superusers')
        for user in [self.staff, self.creator]:
            self.assertContains(response, user.email)
            self.assertNotContains(response, self.tick_box(user))

    def tick(self, response, student):
        """Return True if the student's box is ticked on the page."""
        return f'id="member-{student.id}" checked' in response.content.decode()

    def test_ticked_students_are_added(self):
        response = self.add({'action': 'add', 'members': [self.student.id]})
        self.assertEqual(list(self.project.members.all()), [self.student])
        self.assertIn('Added 1 to Coding lab.', messages_in(response))
        self.assertNotContains(response, self.tick_box(self.student))

    def test_nothing_ticked_shows_an_error(self):
        response = self.add({'action': 'add'})
        self.assertFalse(self.project.members.exists())
        self.assertIn('No users were added. Tick at least one student.', messages_in(response))

    def test_staff_cannot_be_added(self):
        self.add({'action': 'add', 'members': [self.staff.id]})
        self.assertFalse(self.project.members.exists())

    def test_select_all_ticks_everyone_without_adding(self):
        ben = create_user('ben', 'Ben', 'Brown')
        response = self.add({'action': 'select_all'})
        self.assertFalse(self.project.members.exists())
        self.assertTrue(self.tick(response, self.student))
        self.assertTrue(self.tick(response, ben))
        self.assertContains(response, '<strong>2</strong> of 2 students selected')

    def test_everyone_selected_is_added_across_pages(self):
        for number in range(25):
            create_user(f'user{number:02}', 'User', f'Number{number:02}')
        self.add({'action': 'select_all'})
        self.add({'action': 'add'})
        self.assertEqual(self.project.members.count(), 26)

    def test_clear_selection(self):
        self.add({'action': 'select_all'})
        response = self.add({'action': 'clear'})
        self.assertFalse(self.tick(response, self.student))

    def test_ticks_are_kept_when_changing_page(self):
        for number in range(12):
            create_user(f'user{number:02}', 'User', f'Number{number:02}')
        self.add({'page': '2', 'shown': [self.student.id], 'members': [self.student.id]})
        self.assertTrue(self.tick(self.client.get(self.url, {'page': 1}), self.student))

    def test_unticking_is_remembered(self):
        self.add({'action': 'select_all'})
        response = self.add({'page': '1', 'shown': [self.student.id]})
        self.assertFalse(self.tick(response, self.student))

    def test_a_fresh_visit_has_nothing_ticked(self):
        self.add({'action': 'select_all'})
        self.assertFalse(self.tick(self.client.get(self.url), self.student))

    def test_search(self):
        ben = create_user('ben', 'Ben', 'Brown')
        response = self.client.get(self.url, {'q': 'brown'})
        self.assertContains(response, self.tick_box(ben))
        self.assertNotContains(response, self.tick_box(self.student))

    def test_ten_students_per_page(self):
        for number in range(15):
            create_user(f'user{number:02}', 'User', f'Number{number:02}')
        self.assertEqual(len(self.client.get(self.url).context['page']), 10)
        self.assertEqual(len(self.client.get(self.url, {'page': 2}).context['page']), 6)


class ProjectPageTestCase(TestCase):
    """Paging on the project page, and removing everyone."""

    def setUp(self):
        self.creator = create_superuser()
        self.project = create_project(self.creator)
        self.client.force_login(self.creator)
        self.url = reverse('project_detail', args=[self.project.id])
        self.remove_all_url = reverse('project_remove_all_members', args=[self.project.id])

    def test_teams_are_paged_in_number_order(self):
        for number in range(1, 12):
            ProjectTeam.objects.create(project=self.project, name=f'Team {number}')
        first = self.client.get(self.url).context['statuses']
        second = self.client.get(self.url, {'page': 2}).context['statuses']
        self.assertEqual([status.team.name for status in first][:2], ['Team 1', 'Team 2'])
        self.assertEqual([status.team.name for status in second], ['Team 10', 'Team 11'])

    def test_team_cards_are_coloured_by_the_rules(self):
        ProjectTeam.objects.create(project=self.project, name='Team 1')
        response = self.client.get(self.url)
        self.assertContains(response, 'card bg-danger ')
        self.assertContains(response, 'Breaks a hard rule')

    def test_project_list_counts_members_and_teams(self):
        self.project.members.add(create_user('ann'), create_user('bob'))
        Project.objects.create(name='Another project', created_by=self.project.created_by)
        response = self.client.get(reverse('project_list'), {'project': self.project.pk})
        self.assertContains(response, '2 members')
        self.assertContains(response, '0 members')
        self.assertContains(response, 'No teams yet')

    def test_members_without_a_team_are_paged(self):
        for number in range(12):
            self.project.members.add(create_user(f'user{number:02}'))
        self.assertEqual(len(self.client.get(self.url).context['unassigned_members']), 10)

    def test_remove_all_members_and_teams(self):
        student = create_user('ann')
        self.project.members.add(student)
        ProjectTeam.objects.create(project=self.project, name='Team 1').members.add(student)
        self.client.post(self.remove_all_url)
        self.assertFalse(self.project.members.exists())
        self.assertFalse(self.project.teams.exists())
        self.assertTrue(User.objects.filter(pk=student.pk).exists())

    def test_remove_all_needs_a_post(self):
        self.assertEqual(self.client.get(self.remove_all_url).status_code, 405)

    def test_only_the_creator_may_remove_all(self):
        self.project.members.add(create_user('ann'))
        self.client.force_login(create_staff())
        self.assertEqual(self.client.post(self.remove_all_url).status_code, 403)
        self.assertTrue(self.project.members.exists())
