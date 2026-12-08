from django.test import SimpleTestCase, TestCase

from allocations.choices import Ethnicity
from allocations.policies.team_size import TeamSizePolicy
from allocations.services.project_results import (
    project_policies,
    project_team_statuses,
    run_project_allocation,
)
from allocations.services.project_rules import default_rule_config
from allocations.tests.allocation_helpers import students
from allocations.tests.team_helpers import create_team, default_project


def rules_with_sizes(min_size, max_size):
    rules = default_rule_config()
    rules.update(min_team_size=min_size, max_team_size=max_size)
    return rules


class ProjectPoliciesTestCase(SimpleTestCase):
    def test_project_without_rules_uses_the_default_settings(self):
        names = [policy.name for policy in project_policies(None)]
        self.assertIn('Team size', names)

    def test_project_with_rules_uses_its_own_team_size(self):
        size_policy = project_policies(rules_with_sizes(2, 3))[0]
        self.assertIsInstance(size_policy, TeamSizePolicy)
        self.assertEqual((size_policy.min_size, size_policy.max_size), (2, 3))


class RunProjectAllocationTestCase(SimpleTestCase):
    def test_custom_rules_give_an_evaluation(self):
        cohort = students(8, ethnicity=Ethnicity.ASIAN)
        run = run_project_allocation(cohort, rules_with_sizes(4, 4))
        self.assertTrue(run.succeeded)
        self.assertIsNotNone(run.evaluation)
        self.assertTrue(run.evaluation.is_valid)


class ProjectTeamStatusesTestCase(TestCase):
    def test_custom_rules_decide_the_team_status(self):
        create_team('alpha', 2)
        create_team('beta', 3)
        teams = default_project().teams.order_by('pk')
        states = {status.team.name: status.state for status in project_team_statuses(teams, rules_with_sizes(2, 2))}
        self.assertEqual(states['beta'], 'invalid')
        self.assertNotEqual(states['alpha'], 'invalid')

    def test_custom_rules_are_evaluated(self):
        create_team('alpha', 2)
        teams = default_project().teams.order_by('pk')
        status = project_team_statuses(teams, rules_with_sizes(2, 2))[0]
        self.assertTrue(status.evaluated)