"""Tests of the export view in allocations/views/export_views.py."""

from django.test import TestCase
from django.urls import reverse

from allocations.models import User
from allocations.tests.helpers import create_superuser, create_user, log_in_url_for


class ExportAllocationViewTestCase(TestCase):
    """Tests of the view that downloads an allocation as a CSV file."""

    def setUp(self):
        self.url = reverse('export_allocation')
        self.user = create_superuser()
        self.client.force_login(self.user)
        User.objects.create_user('ann@x.ac.uk', first_name='Ann', last_name='Lee', email='ann@x.ac.uk')
        User.objects.create_user('bob@x.ac.uk', first_name='Bob', last_name='Ng', email='bob@x.ac.uk')

    def get_lines(self):
        return self.client.get(self.url).content.decode().splitlines()

    def test_export_url(self):
        self.assertEqual(self.url, '/export_allocation/')

    def test_get_requires_log_in(self):
        self.client.logout()
        self.assertRedirects(self.client.get(self.url), log_in_url_for(self.url))

    def test_normal_user_can_download(self):
        self.assertEqual(self.client.get(self.url).status_code, 200)

    def test_normal_user_cannot_download(self):
        self.client.force_login(create_user())
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 403)

    def test_response_is_csv(self):
        self.assertEqual(self.client.get(self.url)['Content-Type'], 'text/csv')

    def test_response_is_a_download(self):
        self.assertTrue(self.client.get(self.url)['Content-Disposition'].startswith('attachment'))

    def test_file_starts_with_the_prescribed_header(self):
        self.assertEqual(self.get_lines()[0], 'first_name,last_name,email,team')

    def test_file_has_one_line_per_student(self):
        expected = User.objects.filter(is_staff=False, is_superuser=False).count()
        self.assertEqual(len(self.get_lines()), expected + 1)

    def test_imported_students_are_in_the_file(self):
        lines = self.get_lines()
        self.assertIn('Ann,Lee,ann@x.ac.uk,', lines)
        self.assertIn('Bob,Ng,bob@x.ac.uk,', lines)

    def test_staff_accounts_are_not_exported(self):
        User.objects.create_user('boss', first_name='Bo', last_name='Ss', email='boss@x.ac.uk', is_staff=True)
        self.assertNotIn('boss@x.ac.uk', self.client.get(self.url).content.decode())

    def test_every_student_appears_exactly_once(self):
        emails = [line.split(',')[2] for line in self.get_lines()[1:]]
        self.assertEqual(len(emails), len(set(emails)))

    def test_dashboard_links_to_the_export(self):
        self.assertContains(self.client.get(reverse('dashboard')), self.url)
