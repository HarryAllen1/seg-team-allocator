from types import SimpleNamespace
from unittest import TestCase

from allocations.policies.attainment import AttainmentSpreadPolicy
from allocations.policies.evaluation import PolicyEvaluation


def scored(*scores):
    return [{"c_score": s} for s in scores]


class AttainmentSpreadPolicyTest(TestCase):

    def setUp(self):
        self.policy = AttainmentSpreadPolicy(max_spread=15)

    def test_team_within_limit_is_satisfied(self):
        result = self.policy.evaluate({"Team 1": scored(62, 65, 70, 71)})
        self.assertTrue(result.is_satisfied)

    def test_identical_scores_are_satisfied(self):
        result = self.policy.evaluate({"Team 1": scored(50, 50, 50, 50)})
        self.assertTrue(result.is_satisfied)

    def test_score_of_zero_is_handled(self):
        result = self.policy.evaluate({"Team 1": scored(0, 10, 12, 14)})
        self.assertTrue(result.is_satisfied)

    def test_spread_exactly_at_limit_is_satisfied(self):
        result = self.policy.evaluate({"Team 1": scored(50, 65)})
        self.assertTrue(result.is_satisfied)

    def test_spread_above_limit_is_a_violation_with_excess_as_severity(self):
        result = self.policy.evaluate({"Team 2": scored(40, 55, 58, 80)})

        self.assertEqual(len(result.violations), 1)
        self.assertEqual(result.violations[0].team_name, "Team 2")
        self.assertEqual(result.violations[0].severity, 25)   # 40 - 15

    def test_missing_scores_are_ignored_in_the_spread(self):
        team = scored(60, 65) + [{"c_score": None}, {}]
        self.assertTrue(self.policy.evaluate({"Team 1": team}).is_satisfied)

    def test_team_with_one_known_score_gets_a_note_not_a_violation(self):
        team = scored(60) + [{"c_score": None}, {}]
        result = self.policy.evaluate({"Team 6": team})

        self.assertTrue(result.is_satisfied)
        self.assertEqual(len(result.notes), 1)
        self.assertIn("Team 6", result.notes[0])

    def test_policy_is_soft_by_default(self):
        result = self.policy.evaluate({"Team 1": scored(50, 55)})
        self.assertFalse(result.is_hard)


def result(priority, *severities, is_hard=False):
    return SimpleNamespace(
        is_hard=is_hard,
        priority=priority,
        violations=[SimpleNamespace(severity=severity) for severity in severities],
    )


class PolicyEvaluationTest(TestCase):

    def test_penalty_is_priority_times_severity_over_soft_violations_only(self):
        evaluation = PolicyEvaluation([
            result(2, 3, 1),                   # 2*3 + 2*1 = 8
            result(5, 2),                      # 5*2 = 10
            result(100, 9, is_hard=True),      # hard results are not part of the penalty
        ])

        self.assertEqual(evaluation.penalty, 18)

    def test_penalty_is_zero_without_soft_violations(self):
        self.assertEqual(PolicyEvaluation([result(3), result(1, 4, is_hard=True)]).penalty, 0)

    def test_soft_violations_are_listed_most_important_first(self):
        low = result(1, 7)
        high = result(10, 2, 3)
        hard = result(50, 9, is_hard=True)

        pairs = PolicyEvaluation([low, hard, high]).soft_violations_by_priority

        self.assertEqual(pairs, [
            (high, high.violations[0]),
            (high, high.violations[1]),
            (low, low.violations[0]),
        ])

    def test_no_soft_violations_gives_an_empty_list(self):
        self.assertEqual(PolicyEvaluation([result(3)]).soft_violations_by_priority, [])