"""Tests that actions and back buttons return people to the page they came from."""

from django.test import TestCase
from django.urls import reverse

from allocations.tests.helpers import PASSWORD, create_superuser, create_user
from allocations.tests.team_helpers import create_project


class ReturnToTestCase(TestCase):
    def setUp(self):
        self.superuser = create_superuser()
        self.student = create_user('ann')
        self.project = create_project(self.superuser)
        self.project.members.add(self.student)
        self.remove_url = reverse('project_remove_member', args=[self.project.id, self.student.id])
        self.client.force_login(self.superuser)

    def test_remove_returns_to_the_page_it_was_started_from(self):
        response = self.client.post(f'{self.remove_url}?next=/allocations/')
        self.assertRedirects(response, '/allocations/')

    def test_remove_ignores_other_sites_and_form_only_pages(self):
        project_page = reverse('project_detail', args=[self.project.id])
        for next_page in ['https://example.com/', f'{project_page}update/']:
            with self.subTest(next_page=next_page):
                self.project.members.add(self.student)
                response = self.client.post(f'{self.remove_url}?next={next_page}')
                self.assertRedirects(response, project_page)

    def test_user_page_goes_back_to_where_it_was_opened_from(self):
        url = reverse('user_detail', args=[self.student.id])
        response = self.client.get(url, {'next': '/allocations/'})
        self.assertContains(response, 'href="/allocations/" class="btn')

    def test_cancel_on_auto_assign_goes_back_there(self):
        self.project.teams.create(name='Team 1').members.add(create_user('bob'))
        url = reverse('user_auto_assign', args=[self.student.id])
        response = self.client.get(url, {'project': self.project.id, 'next': '/allocations/'})
        self.assertContains(response, 'href="/allocations/">Cancel</a>')

    def test_cancel_on_update_goes_back_to_the_user(self):
        response = self.client.get(reverse('user_update', args=[self.student.id]))
        self.assertContains(response, f'href="{reverse("user_detail", args=[self.student.id])}">Cancel</a>')

    def test_log_in_goes_on_to_the_page_that_was_asked_for(self):
        self.client.logout()
        response = self.client.post(
            f'{reverse("log_in")}?next=/projects/',
            {'username': self.superuser.username, 'password': PASSWORD},
        )
        self.assertRedirects(response, '/projects/')
