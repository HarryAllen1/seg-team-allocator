from django.test import TestCase

from allocations.models import Team
from allocations.services.team_status import (
    check_adding,
    current_allocation,
    team_statuses,
)
from allocations.tests.helpers import create_user
from allocations.tests.team_helpers import create_team, create_team_with_lone_woman


class CurrentAllocationTestCase(TestCase):

    def test_no_teams_gives_an_empty_allocation(self):
        self.assertEqual(current_allocation(), {})

    def test_teams_become_names_with_student_dicts(self):
        create_team('alpha', 4)
        allocation = current_allocation()
        self.assertEqual(list(allocation), ['alpha'])
        self.assertEqual(len(allocation['alpha']), 4)
        self.assertEqual(
            sorted(allocation['alpha'][0]),
            ['c_score', 'email', 'ethnicity', 'first_name', 'gender', 'last_name'],
        )


class TeamStatusesTestCase(TestCase):

    def state_of(self, name):
        return next(status.state for status in team_statuses() if status.team.name == name)

    def test_no_teams_gives_no_statuses(self):
        self.assertEqual(team_statuses(), [])

    def test_team_size_decides_the_state(self):
        for size, state in [(3, 'invalid'), (4, 'valid'), (5, 'valid'), (6, 'invalid')]:
            with self.subTest(size=size):
                create_team(f'team{size}', size)
                self.assertEqual(self.state_of(f'team{size}'), state)

    def test_lone_woman_is_a_warning(self):
        create_team_with_lone_woman('alpha')
        create_team_with_lone_woman('beta')
        self.assertEqual(self.state_of('alpha'), 'warning')

    def test_problems_name_the_team(self):
        create_team('alpha', 6)
        status = team_statuses()[0]
        self.assertEqual(status.hard_problems, ['alpha has 6 students; Teams must have no more than 5'])
        self.assertEqual(status.soft_problems, [])

    def test_card_class_follows_the_state(self):
        create_team('alpha', 4)
        create_team('beta', 6)
        classes = {status.team.name: status.card_class for status in team_statuses()}
        self.assertEqual(classes['alpha'], 'bg-success-subtle border-success-subtle')
        self.assertEqual(classes['beta'], 'bg-danger-subtle border-danger-subtle')


class CheckAddingTestCase(TestCase):

    def test_adding_to_a_team_with_room_has_no_new_problems(self):
        create_team('alpha', 4)
        outcome = check_adding(create_user('late'), 'alpha')
        self.assertEqual(outcome.new_violations, [])
        self.assertIsNone(outcome.warning)

    def test_adding_to_a_full_team_is_a_new_hard_problem(self):
        create_team('alpha', 5)
        outcome = check_adding(create_user('late'), 'alpha')
        self.assertEqual(len(outcome.new_violations), 1)
        self.assertIn('no more than 5', outcome.new_violations[0].message)
        self.assertIsNotNone(outcome.warning)

    def test_adding_does_not_save_anything(self):
        team = create_team('alpha', 4)
        check_adding(create_user('late'), 'alpha')
        self.assertEqual(Team.objects.get(pk=team.pk).members.count(), 4)
