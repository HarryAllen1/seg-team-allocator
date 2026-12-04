from django.test import TestCase
from django.urls import reverse

from allocations.models import Team, User
from allocations.tests.helpers import create_superuser, create_user, messages_in
from allocations.tests.team_helpers import create_team
from allocations.tests.views.superuser_view_tests import SuperuserOnlyViewTests


class UserMoveAccessTestCase(SuperuserOnlyViewTests, TestCase):
    """Students may not use the move page."""

    def setUp(self):
        self.team = create_team('alpha', 4)
        self.other = create_team('beta', 4)
        self.student = self.team.members.first()
        self.url = reverse('user_move', kwargs={'user_id': self.student.id})
        self.user = create_user('someone')
        self.superuser = create_superuser()

    def test_url(self):
        self.assertEqual(self.url, f'/users/{self.student.id}/move/')

    def test_refused_move_does_not_change_the_team(self):
        self.client.force_login(self.user)
        self.client.post(self.url, {'team': self.other.id})
        self.assertEqual(self.student.teams.get(), self.team)


class UserMovePageTestCase(TestCase):
    """The page showing the teams."""

    def setUp(self):
        self.team = create_team('alpha', 4)
        self.other = create_team('beta', 5)
        self.student = self.team.members.first()
        self.url = reverse('user_move', kwargs={'user_id': self.student.id})
        self.client.force_login(create_superuser())

    def test_page_shows_every_team_and_its_members(self):
        response = self.client.get(self.url)
        self.assertContains(response, 'alpha (4 students)')
        self.assertContains(response, 'beta (5 students)')
        for student in User.objects.filter(teams__isnull=False):
            self.assertContains(response, f'<li>{student.get_full_name()}</li>')

    def test_current_team_is_marked_and_has_no_button(self):
        response = self.client.get(self.url)
        self.assertContains(response, 'Current team', count=1)
        self.assertContains(response, 'Move to this team', count=1)

    def test_unknown_user_gets_404(self):
        self.assertEqual(self.client.get(reverse('user_move', kwargs={'user_id': 9999})).status_code, 404)

    def test_unknown_team_gets_404(self):
        self.assertEqual(self.client.post(self.url, {'team': 9999}).status_code, 404)

    def test_user_page_has_a_change_team_button(self):
        response = self.client.get(reverse('user_detail', kwargs={'user_id': self.student.id}))
        self.assertContains(response, 'Change team')
        self.assertNotContains(response, 'Choose team')


class UserMoveTestCase(TestCase):
    """Moving a student who is in a team."""

    def setUp(self):
        self.full = create_team('full', 5)
        self.small = create_team('small', 4)
        self.client.force_login(create_superuser())

    def move(self, student, team, **extra):
        url = reverse('user_move', kwargs={'user_id': student.id})
        return self.client.post(url, {'team': team.id, **extra}, follow=True)

    def test_clean_move_is_saved(self):
        student = self.full.members.first()
        response = self.move(student, self.small)
        self.assertEqual(student.teams.get(), self.small)
        self.assertIn(f'Moved {student.get_full_name()} to small.', messages_in(response))

    def test_move_that_breaks_a_hard_rule_is_blocked_and_not_saved(self):
        student = self.small.members.first()
        response = self.move(student, self.full)
        self.assertEqual(student.teams.get(), self.small)
        self.assertContains(response, 'Not moved.')
        self.assertContains(response, 'Move anyway')
        self.assertContains(response, 'full has 6 students')

    def test_move_anyway_saves_the_move_and_warns(self):
        student = self.small.members.first()
        response = self.move(student, self.full, force='1')
        self.assertEqual(student.teams.get(), self.full)
        self.assertEqual(self.full.members.count(), 6)
        self.assertTrue(any('anyway' in text for text in messages_in(response)))

    def test_moving_back_after_move_anyway_is_not_blocked(self):
        student = self.small.members.first()
        self.move(student, self.full, force='1')
        response = self.move(student, self.small)
        self.assertEqual(student.teams.get(), self.small)
        self.assertIn(f'Moved {student.get_full_name()} to small.', messages_in(response))

    def test_move_that_only_breaks_a_soft_rule_is_saved_with_a_warning(self):
        woman = self.full.members.first()
        woman.gender = User.Gender.WOMAN
        woman.save()

        response = self.move(woman, self.small)

        self.assertEqual(woman.teams.get(), self.small)
        self.assertTrue(any('only woman' in text for text in messages_in(response)))

    def test_soft_rule_does_not_block_when_another_team_is_already_invalid(self):
        create_team('broken', 6)
        woman = self.full.members.first()
        woman.gender = User.Gender.WOMAN
        woman.save()

        response = self.move(woman, self.small)

        self.assertEqual(woman.teams.get(), self.small)
        self.assertIn(f'Moved {woman.get_full_name()} to small.', messages_in(response))

    def test_team_cards_are_coloured_by_state(self):
        create_team('broken', 6)
        student = self.full.members.first()
        response = self.client.get(reverse('user_move', kwargs={'user_id': student.id}))
        self.assertContains(response, 'bg-success-subtle', count=2)
        self.assertContains(response, 'bg-danger-subtle', count=1)


class UserAddToTeamTestCase(TestCase):
    """Adding a student who is not in a team."""

    def setUp(self):
        self.full = create_team('full', 5)
        self.small = create_team('small', 4)
        self.student = create_user('late')
        self.url = reverse('user_move', kwargs={'user_id': self.student.id})
        self.client.force_login(create_superuser())

    def add(self, team, **extra):
        return self.client.post(self.url, {'team': team.id, **extra}, follow=True)

    def test_user_page_has_an_add_button_not_a_change_team_button(self):
        response = self.client.get(reverse('user_detail', kwargs={'user_id': self.student.id}))
        self.assertContains(response, 'Choose team')
        self.assertNotContains(response, 'Change team')

    def test_page_says_when_there_are_no_teams(self):
        Team.objects.all().delete()
        self.assertContains(self.client.get(self.url), 'There are no teams yet. Run the allocation first.')

    def test_page_offers_every_team_with_an_add_button(self):
        response = self.client.get(self.url)
        self.assertContains(response, 'Add to this team', count=2)
        self.assertNotContains(response, 'Current team')

    def test_clean_add_is_saved(self):
        response = self.add(self.small)
        self.assertEqual(self.student.teams.get(), self.small)
        self.assertIn(f'Added {self.student.get_full_name()} to small.', messages_in(response))

    def test_add_to_a_full_team_is_blocked_and_not_saved(self):
        response = self.add(self.full)
        self.assertFalse(self.student.teams.exists())
        self.assertContains(response, 'Not added.')
        self.assertContains(response, 'Add anyway')

    def test_add_anyway_saves_the_student(self):
        response = self.add(self.full, force='1')
        self.assertEqual(self.student.teams.get(), self.full)
        self.assertTrue(any('anyway' in text for text in messages_in(response)))

    def test_staff_account_cannot_be_added_to_a_team(self):
        staff = create_user('staff', is_superuser=True)
        response = self.client.post(
            reverse('user_move', kwargs={'user_id': staff.id}), {'team': self.small.id}, follow=True
        )
        self.assertFalse(staff.teams.exists())
        self.assertIn('Staff accounts cannot be placed in a team.', messages_in(response))

    def test_user_page_of_staff_account_has_no_add_button(self):
        staff = create_user('staff', is_superuser=True)
        response = self.client.get(reverse('user_detail', kwargs={'user_id': staff.id}))
        self.assertNotContains(response, 'Choose team')
