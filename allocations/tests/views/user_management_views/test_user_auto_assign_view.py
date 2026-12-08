from types import SimpleNamespace
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse

from allocations.models import ProjectTeam
from allocations.services.team_names import team_names
from allocations.tests.helpers import create_superuser, create_user, messages_in
from allocations.tests.team_helpers import create_team, default_project
from allocations.tests.views.superuser_view_tests import SuperuserOnlyViewTests


class UserAutoAssignViewTestCase(SuperuserOnlyViewTests, TestCase):
    """The page that suggests a team for a student without one."""

    def setUp(self):
        self.team = create_team('alpha', 4)
        self.user = create_user()
        default_project().members.add(self.user)
        self.superuser = create_superuser()
        self.url = reverse('user_auto_assign', args=[self.user.id])

    def confirm(self):
        """Open the page and press Confirm, as a superuser."""
        self.client.force_login(self.superuser)
        plan = self.client.get(self.url).context['plan']
        return self.client.post(self.url, {'plan': plan}, follow=True)

    def test_url(self):
        self.assertEqual(self.url, f'/users/{self.user.id}/auto_assign/')

    def test_page_shows_the_suggestion_without_saving(self):
        self.client.force_login(self.superuser)
        response = self.client.get(self.url)
        self.assertContains(response, 'join <strong>alpha</strong>')
        self.assertFalse(self.user.project_teams.exists())

    def test_confirming_saves_the_suggestion(self):
        response = self.confirm()
        self.assertEqual(self.user.project_teams.get(), self.team)
        self.assertIn('Added John Doe to alpha.', messages_in(response))

    def test_unknown_user_gets_404(self):
        self.client.force_login(self.superuser)
        response = self.client.get(reverse('user_auto_assign', args=[9999]))
        self.assertEqual(response.status_code, 404)

    def test_no_warning_when_the_team_is_big_enough(self):
        self.assertEqual(messages_in(self.confirm()), ['Added John Doe to alpha.'])

    def test_a_suggestion_that_is_out_of_date_is_not_saved(self):
        self.client.force_login(self.superuser)
        response = self.client.post(self.url, {'plan': 'out of date'})
        self.assertFalse(self.user.project_teams.exists())
        self.assertIn('The teams have changed. Check the new suggestion.', messages_in(response))

    def test_new_team_lists_who_moves_and_is_saved(self):
        for name in ['beta', 'gamma', 'delta']:
            create_team(name, 5)
        self.team.members.add(create_user('fifth'))
        self.client.force_login(self.superuser)
        self.assertContains(self.client.get(self.url), 'a new team would be made')

        self.confirm()

        self.assertEqual(self.user.project_teams.get().name, team_names(1)[0])
        self.assertEqual(self.user.project_teams.get().members.count(), 4)

    def test_student_who_cannot_be_placed_gets_a_reason(self):
        self.team.delete()
        self.client.force_login(self.superuser)
        response = self.client.get(self.url, follow=True)
        self.assertIn('There are no teams yet. Run the allocation first.', messages_in(response))

    def test_student_already_in_a_team_is_not_assigned_again(self):
        self.team.members.add(self.user)
        self.client.force_login(self.superuser)
        response = self.client.get(self.url, follow=True)
        self.assertIn('Only a student without a team can be assigned.', messages_in(response))

    def test_staff_account_is_not_assigned(self):
        self.client.force_login(self.superuser)
        url = reverse('user_auto_assign', args=[self.superuser.id])
        self.client.post(url, {'plan': f'{self.team.id}:[]'})
        self.assertFalse(ProjectTeam.objects.filter(members=self.superuser).exists())

    def test_user_page_offers_auto_assign_and_choose_team(self):
        self.client.force_login(self.superuser)
        response = self.client.get(reverse('user_detail', args=[self.user.id]))
        self.assertContains(response, self.url)
        self.assertContains(response, 'Choose team')

    def test_user_page_of_a_student_in_a_team_has_no_auto_assign(self):
        self.team.members.add(self.user)
        self.client.force_login(self.superuser)
        response = self.client.get(reverse('user_detail', args=[self.user.id]))
        self.assertNotContains(response, 'Auto assign')

    def test_list_of_students_without_a_team_links_to_their_page(self):
        self.client.force_login(self.superuser)
        response = self.client.get(reverse('user_list'), {'team': 'none'})
        self.assertContains(response, reverse('user_detail', args=[self.user.id]))

    def test_user_outside_the_project_is_not_assigned(self):
        default_project().members.remove(self.user)
        self.client.force_login(self.superuser)
        response = self.client.get(self.url, follow=True)
        self.assertIn('Add this user to the project before placing them in a team.', messages_in(response))

    def test_warns_when_the_team_is_still_below_the_minimum_size(self):
        with patch(
            'allocations.views.user_management_views.options_for_rules',
            return_value=SimpleNamespace(min_team_size=10),
        ):
            response = self.confirm()

        self.assertEqual(self.user.project_teams.get(), self.team)
        self.assertIn('alpha still has too few students.', messages_in(response))