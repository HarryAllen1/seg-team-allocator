"""Tests of what staff who are not superusers may do."""

from django.test import TestCase
from django.urls import reverse

from allocations.tests.helpers import create_staff, create_superuser, create_user
from allocations.tests.team_helpers import create_team, default_project


class StaffPermissionsTestCase(TestCase):
    """Staff allocate students to teams, but cannot manage accounts."""

    def setUp(self):
        create_team('alpha', 4)
        self.student = create_user()
        default_project().members.add(self.student)
        self.client.force_login(create_staff())

    def account_urls(self):
        """The pages that change accounts."""
        return [
            reverse('user_create'),
            reverse('user_update', args=[self.student.id]),
            reverse('user_delete', args=[self.student.id]),
        ]

    def test_staff_can_use_the_allocation_pages(self):
        urls = [
            reverse('upload_cohort'),
            reverse('export_allocation'),
            reverse('allocations'),
            reverse('user_list'),
            reverse('user_detail', args=[self.student.id]),
            reverse('user_move', args=[self.student.id]),
            reverse('user_auto_assign', args=[self.student.id]),
        ]
        for url in urls:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_staff_can_confirm_an_auto_assign(self):
        url = reverse('user_auto_assign', args=[self.student.id])
        plan = self.client.get(url).context['plan']
        self.client.post(url, {'plan': plan})
        self.assertTrue(self.student.project_teams.exists())

    def test_staff_cannot_manage_accounts(self):
        for url in self.account_urls():
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 403)
                self.assertEqual(self.client.post(url).status_code, 403)

    def test_staff_dashboard_links_to_the_allocation_pages(self):
        response = self.client.get(reverse('dashboard'))
        for name in ['upload_cohort', 'allocations', 'user_list']:
            with self.subTest(name=name):
                self.assertContains(response, f'href="{reverse(name)}"')

    def test_staff_are_not_shown_account_buttons(self):
        pages = [reverse('user_list'), reverse('user_detail', args=[self.student.id])]
        for page in pages:
            response = self.client.get(page)
            for url in self.account_urls():
                with self.subTest(page=page, url=url):
                    self.assertNotContains(response, f'href="{url}"')

    def test_superuser_is_shown_account_buttons(self):
        self.client.force_login(create_superuser())
        self.assertContains(self.client.get(reverse('user_list')), f'href="{reverse("user_create")}"')
        response = self.client.get(reverse('user_detail', args=[self.student.id]))
        for url in self.account_urls()[1:]:
            with self.subTest(url=url):
                self.assertContains(response, f'href="{url}"')
