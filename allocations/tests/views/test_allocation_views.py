from django.test import TestCase
from django.urls import reverse

from allocations.tests.helpers import create_superuser, create_user
from allocations.tests.team_helpers import create_team, create_team_with_lone_woman
from allocations.tests.views.superuser_view_tests import SuperuserOnlyViewTests


class AllocationsAccessTestCase(SuperuserOnlyViewTests, TestCase):
    """Only superusers may see the allocations page."""

    def setUp(self):
        self.url = reverse('allocations')
        self.user = create_user('student')
        self.superuser = create_superuser()

    def test_url(self):
        self.assertEqual(self.url, '/allocations/')

    def test_page_uses_the_allocations_template(self):
        self.client.force_login(self.superuser)
        self.assertTemplateUsed(self.client.get(self.url), 'allocations.html')


class AllocationsPageTestCase(TestCase):
    """The team cards, and their colours."""

    def setUp(self):
        self.url = reverse('allocations')
        self.client.force_login(create_superuser())

    def test_message_when_there_are_no_teams(self):
        self.assertContains(self.client.get(self.url), 'There are no teams yet.')

    def test_team_that_follows_the_rules_is_green(self):
        create_team('alpha', 4)
        response = self.client.get(self.url)
        self.assertContains(response, 'bg-success-subtle', count=1)
        self.assertContains(response, 'Follows all rules')
        self.assertNotContains(response, 'bg-danger-subtle')

    def test_team_that_is_too_big_is_red_and_says_why(self):
        create_team('alpha', 6)
        response = self.client.get(self.url)
        self.assertContains(response, 'bg-danger-subtle', count=1)
        self.assertContains(response, 'Breaks a hard rule')
        self.assertContains(response, 'alpha has 6 students; Teams must have no more than 5')

    def test_team_that_is_too_small_is_red(self):
        create_team('alpha', 3)
        self.assertContains(self.client.get(self.url), 'bg-danger-subtle', count=1)

    def test_team_that_only_misses_a_soft_rule_is_amber(self):
        create_team_with_lone_woman('alpha')
        create_team_with_lone_woman('beta')
        response = self.client.get(self.url)
        self.assertContains(response, 'bg-warning-subtle', count=2)
        self.assertContains(response, 'Soft rule not met')
        self.assertNotContains(response, 'bg-danger-subtle')

    def test_each_team_has_its_own_colour(self):
        create_team('alpha', 4)
        create_team('beta', 6)
        response = self.client.get(self.url)
        self.assertContains(response, 'bg-success-subtle', count=1)
        self.assertContains(response, 'bg-danger-subtle', count=1)

    def test_members_are_links_to_their_user_page(self):
        team = create_team('alpha', 4)
        member = team.members.first()
        response = self.client.get(self.url)
        self.assertContains(response, f'<a href="{reverse("user_detail", kwargs={"user_id": member.id})}">')
        self.assertContains(response, member.get_full_name())


class DashboardAllocationsLinkTestCase(TestCase):
    """The dashboard card that opens the allocations page."""

    def setUp(self):
        self.url = reverse('dashboard')

    def test_superuser_sees_the_view_allocations_link(self):
        self.client.force_login(create_superuser())
        response = self.client.get(self.url)
        self.assertContains(response, 'View allocations')
        self.assertContains(response, f'href="{reverse("allocations")}"')

    def test_student_does_not_see_the_link(self):
        self.client.force_login(create_user('student'))
        response = self.client.get(self.url)
        self.assertNotContains(response, 'View allocations')
        self.assertNotContains(response, f'href="{reverse("allocations")}"')
