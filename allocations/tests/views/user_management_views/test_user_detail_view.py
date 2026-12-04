"""Tests of the user detail view in allocations/views/user_management_views.py."""

from django.test import TestCase
from django.urls import reverse

from allocations.models import Team
from allocations.tests.helpers import (
    create_superuser,
    create_user,
)
from allocations.tests.views.superuser_view_tests import SuperuserOnlyViewTests


class UserDetailViewTestCase(SuperuserOnlyViewTests, TestCase):
    """Tests of the page showing the details of one user."""

    def setUp(self):
        self.superuser = create_superuser()
        self.user = create_user()
        self.url = reverse('user_detail', args=[self.user.id])
        self.client.force_login(self.superuser)

    def test_user_detail_url(self):
        self.assertEqual(self.url, f'/users/{self.user.id}/')

    def test_get_user_detail(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'user_detail.html')
        self.assertEqual(response.context['shown_user'], self.user)

    def test_page_shows_all_details(self):
        response = self.client.get(self.url)
        self.assertContains(response, '<dd>johndoe</dd>')
        self.assertContains(response, '<dd>John</dd>')
        self.assertContains(response, '<dd>Doe</dd>')
        self.assertContains(response, '<dd>johndoe@example.org</dd>')
        self.assertContains(response, '<dd>No</dd>')

    def test_page_shows_the_team(self):
        Team.objects.create(name='Team Alpha').members.add(self.user)
        self.assertContains(self.client.get(self.url), '<dd>Team Alpha</dd>')

    def test_page_says_when_there_is_no_team(self):
        self.assertContains(self.client.get(self.url), '<dd>No team</dd>')

    def test_page_shows_superuser_status(self):
        response = self.client.get(reverse('user_detail', args=[self.superuser.id]))
        self.assertContains(response, '<dd>Yes</dd>')

    def test_page_shows_profile_choice_labels(self):
        self.user.ethnicity = self.user.Ethnicity.ASIAN
        self.user.gender = self.user.Gender.WOMAN
        self.user.save()

        response = self.client.get(self.url)

        self.assertContains(response, '<dd>Asian, or Asian British</dd>')
        self.assertContains(response, '<dd>Woman</dd>')
        self.assertNotContains(response, '<dd>1</dd>')

    def test_page_does_not_show_password(self):
        response = self.client.get(self.url)
        self.assertNotContains(response, self.user.password)

    def test_page_links_to_update_delete_and_list(self):
        response = self.client.get(self.url)
        self.assertContains(response, reverse('user_update', args=[self.user.id]))
        self.assertContains(response, reverse('user_delete', args=[self.user.id]))
        self.assertContains(response, reverse('user_list'))

    def test_page_heading_shows_full_name_and_username(self):
        response = self.client.get(self.url)
        self.assertContains(
            response,
            '<h1 class="h3 mb-3">John Doe <small class="text-body-secondary">johndoe</small></h1>',
            html=True,
        )

    def test_page_has_breadcrumb_back_to_the_list(self):
        response = self.client.get(self.url)
        self.assertContains(response, f'<a href="{reverse("user_list")}">Users</a>', html=True)

    def test_page_groups_details_into_cards(self):
        response = self.client.get(self.url)
        for heading in ['Account', 'Profile', 'Allocation']:
            with self.subTest(heading=heading):
                self.assertContains(response, f'<h2 class="h6 text-body-secondary">{heading}</h2>', html=True)

    def test_unknown_user_gives_404(self):
        response = self.client.get(reverse('user_detail', args=[9999]))
        self.assertEqual(response.status_code, 404)
