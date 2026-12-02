"""Tests of the error pages 403.html and 404.html."""

from django.test import TestCase
from django.urls import reverse

from allocations.tests.helpers import create_superuser, create_user


class ErrorPagesTestCase(TestCase):
    """Tests of the pages shown when access is denied or a page does not exist."""

    def setUp(self):
        self.user = create_user()
        self.superuser = create_superuser()

    def test_user_who_is_not_a_superuser_gets_access_denied_page(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse('user_list'))
        self.assertEqual(response.status_code, 403)
        self.assertTemplateUsed(response, '403.html')

    def test_unknown_url_gets_page_not_found_page(self):
        response = self.client.get('/no-such-page/')
        self.assertEqual(response.status_code, 404)
        self.assertTemplateUsed(response, '404.html')

    def test_unknown_user_gets_page_not_found_page(self):
        self.client.force_login(self.superuser)
        response = self.client.get(reverse('user_detail', args=[9999]))
        self.assertEqual(response.status_code, 404)
        self.assertTemplateUsed(response, '404.html')
