from decimal import Decimal
from unittest import TestCase

from allocations.policies.attainment import (
    AttainmentBandsPolicy,
    AttainmentSpreadPolicy,
)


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


BANDS = [[0, 39.99], [40, 69.99], [70, 100]]


class AttainmentBandsPolicyTest(TestCase):

    def setUp(self):
        self.policy = AttainmentBandsPolicy(bands=BANDS)

    def test_team_covering_every_band_is_satisfied(self):
        result = self.policy.evaluate({"Team 1": scored(35, 52, 58, 81)})
        self.assertTrue(result.is_satisfied)

    def test_missing_bands_are_a_violation_with_count_as_severity(self):
        result = self.policy.evaluate({"Team 2": scored(52, 58, 61, 65)})

        self.assertEqual(len(result.violations), 1)
        violation = result.violations[0]
        self.assertEqual(violation.team_name, "Team 2")
        self.assertEqual(violation.severity, 2)
        self.assertIn("0 to 39.99", violation.message)
        self.assertIn("70 to 100", violation.message)

    def test_band_edges_count_as_inside_the_band(self):
        result = self.policy.evaluate({"Team 1": scored(39.99, 40, 70)})
        self.assertTrue(result.is_satisfied)

    def test_missing_scores_are_ignored(self):
        team = scored(35, 52, 81) + [{"c_score": None}, {}]
        self.assertTrue(self.policy.evaluate({"Team 1": team}).is_satisfied)

    def test_team_with_no_scores_gets_a_note_not_a_violation(self):
        result = self.policy.evaluate({"Team 4": [{"c_score": None}, {}, {}]})

        self.assertTrue(result.is_satisfied)
        self.assertEqual(len(result.notes), 1)
        self.assertIn("Team 4", result.notes[0])

    def test_policy_can_be_hard_with_a_priority(self):
        result = AttainmentBandsPolicy(bands=BANDS, is_hard=True, priority=3).evaluate(
            {"Team 1": scored(35, 52, 81)}
        )

        self.assertTrue(result.is_hard)
        self.assertEqual(result.priority, 3)
        self.assertEqual(result.policy_name, "Prior attainment bands")

    def test_decimal_score_on_a_float_limit_is_in_the_band(self):
        policy = AttainmentBandsPolicy(bands=[[0, 39.99], [40, 69.99], [70, 100]])
        team = scored(Decimal(20), Decimal("69.99"), Decimal(85))
        self.assertTrue(policy.evaluate({"Team 1": team}).is_satisfied)


class MissingScoresTest(TestCase):

    def test_spread_within_the_limit_with_a_missing_score_is_unchecked(self):
        result = AttainmentSpreadPolicy(max_spread=10).evaluate({"Team 1": scored(60, 65, None)})
        self.assertTrue(result.is_satisfied)
        self.assertEqual([entry.team_name for entry in result.unchecked], ["Team 1"])

    def test_spread_already_too_wide_stays_a_violation(self):
        result = AttainmentSpreadPolicy(max_spread=10).evaluate({"Team 1": scored(40, 90, None)})
        self.assertEqual(len(result.violations), 1)
        self.assertEqual(result.unchecked, [])

    def test_bands_that_missing_scores_could_fill_are_unchecked(self):
        result = AttainmentBandsPolicy(bands=BANDS).evaluate({"Team 1": scored(52, None, None)})
        self.assertTrue(result.is_satisfied)
        self.assertEqual([entry.team_name for entry in result.unchecked], ["Team 1"])

    def test_more_missing_bands_than_missing_scores_is_a_violation(self):
        result = AttainmentBandsPolicy(bands=BANDS).evaluate({"Team 1": scored(52, 55, None)})
        self.assertEqual(len(result.violations), 1)
        
class BandsCheckTeamTest(TestCase):

    def setUp(self):
        self.policy = AttainmentBandsPolicy(bands=BANDS)

    def test_check_team_returns_none_when_every_band_is_covered(self):
        self.assertIsNone(self.policy.check_team("Team 1", scored(35, 52, 81)))

    def test_check_team_ignores_missing_scores(self):
        team = scored(35, 52, 81) + [{"c_score": None}, {}]
        self.assertIsNone(self.policy.check_team("Team 1", team))

    def test_check_team_returns_a_violation_for_missing_bands(self):
        violation = self.policy.check_team("Team 2", scored(52, 58))

        self.assertEqual(violation.team_name, "Team 2")
        self.assertEqual(violation.severity, 2)