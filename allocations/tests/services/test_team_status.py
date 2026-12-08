from django.test import TestCase

from allocations.models import ProjectTeam
from allocations.policies.adapters import STUDENT_FIELDS
from allocations.policies.rule_config import policies_for_rules
from allocations.services.allocation_settings import AllocationSettings
from allocations.services.project_rules import default_rule_config
from allocations.services.team_status import (
    check_adding,
    current_allocation,
    team_statuses,
)
from allocations.tests.helpers import create_user
from allocations.tests.team_helpers import (
    create_team,
    create_team_with_lone_woman,
    default_project,
)

POLICIES = AllocationSettings().to_policies()


def project_teams():
    return default_project().teams.order_by('pk')


class CurrentAllocationTestCase(TestCase):

    def test_no_teams_gives_an_empty_allocation(self):
        self.assertEqual(current_allocation(project_teams()), {})

    def test_teams_become_names_with_student_dicts(self):
        create_team('alpha', 4)
        allocation = current_allocation(project_teams())
        self.assertEqual(list(allocation), ['alpha'])
        self.assertEqual(len(allocation['alpha']), 4)
        self.assertEqual(
            sorted(allocation['alpha'][0]),
            sorted(STUDENT_FIELDS),
        )


class TeamStatusesTestCase(TestCase):

    def state_of(self, name):
        return next(status.state for status in team_statuses(project_teams(), POLICIES) if status.team.name == name)

    def test_no_teams_gives_no_statuses(self):
        self.assertEqual(team_statuses(project_teams(), POLICIES), [])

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
        status = team_statuses(project_teams(), POLICIES)[0]
        self.assertEqual(status.hard_problems, ['alpha has 6 students; teams must have no more than 5.'])
        self.assertEqual(status.soft_problems, [])


class UncheckedTeamTestCase(TestCase):

    def setUp(self):
        self.team = create_team('alpha', 4)
        self.team.members.update(ethnicity=0)

    def test_team_with_no_ethnicity_answers_is_not_fully_checked(self):
        status = team_statuses(project_teams(), POLICIES)[0]
        self.assertEqual(status.state, 'unchecked')
        self.assertEqual(status.label, 'Not fully checked')
        self.assertIn('could not be fully checked', status.problems[0])

    def test_projects_with_and_without_saved_rules_agree(self):
        for policies in [POLICIES, policies_for_rules(default_rule_config())]:
            with self.subTest(saved_rules=policies is not POLICIES):
                self.assertEqual(team_statuses(project_teams(), policies)[0].state, 'unchecked')

    def test_a_broken_rule_still_comes_first(self):
        create_team('beta', 1)
        states = {status.team.name: status.state for status in team_statuses(project_teams(), POLICIES)}
        self.assertEqual(states['beta'], 'invalid')


class CheckAddingTestCase(TestCase):

    def test_adding_to_a_team_with_room_has_no_new_problems(self):
        create_team('alpha', 4)
        outcome = check_adding(create_user('late'), 'alpha', project_teams(), POLICIES)
        self.assertEqual(outcome.new_violations, [])
        self.assertIsNone(outcome.warning)

    def test_adding_to_a_full_team_is_a_new_hard_problem(self):
        create_team('alpha', 5)
        outcome = check_adding(create_user('late'), 'alpha', project_teams(), POLICIES)
        self.assertEqual(len(outcome.new_violations), 1)
        self.assertIn('no more than 5', outcome.new_violations[0].message)
        self.assertIsNotNone(outcome.warning)

    def test_adding_does_not_save_anything(self):
        team = create_team('alpha', 4)
        check_adding(create_user('late'), 'alpha', project_teams(), POLICIES)
        self.assertEqual(ProjectTeam.objects.get(pk=team.pk).members.count(), 4)
