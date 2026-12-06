from unittest import TestCase

from allocations.policies.commitment import CommitmentPolicy


def team(*answers):
    return [{"committed": answer} for answer in answers]


class CommitmentPolicyTest(TestCase):

    def setUp(self):
        self.policy = CommitmentPolicy(is_hard=False)

    def test_all_committed_team_is_satisfied(self):
        result = self.policy.evaluate({"Team 1": team(True, True, True, True)})
        self.assertTrue(result.is_satisfied)

    def test_all_non_committed_team_is_satisfied(self):
        result = self.policy.evaluate({"Team 1": team(False, False, False, False)})
        self.assertTrue(result.is_satisfied)

    def test_mixed_team_is_a_violation_with_minority_as_severity(self):
        result = self.policy.evaluate({"Team 3": team(True, True, True, False)})

        self.assertEqual(len(result.violations), 1)
        violation = result.violations[0]
        self.assertEqual(violation.team_name, "Team 3")
        self.assertEqual(violation.severity, 1)
        self.assertIn("3 committed", violation.message)
        self.assertIn("1 non-committed", violation.message)

    def test_evenly_split_team_has_severity_two(self):
        result = self.policy.evaluate({"Team 1": team(True, True, False, False)})
        self.assertEqual(result.violations[0].severity, 2)

    def test_only_mixed_teams_are_reported(self):
        allocation = {
            "Team 1": team(True, True, True, True),
            "Team 2": team(True, False, True, True),
        }
        result = self.policy.evaluate(allocation)

        self.assertEqual([v.team_name for v in result.violations], ["Team 2"])

    def test_missing_answer_counts_as_committed(self):
        result = self.policy.evaluate({"Team 1": [{}, {"committed": True}]})
        self.assertTrue(result.is_satisfied)

    def test_empty_team_is_not_a_violation(self):
        result = self.policy.evaluate({"Team 1": []})
        self.assertTrue(result.is_satisfied)

    def test_policy_can_be_hard(self):
        result = CommitmentPolicy(is_hard=True).evaluate({"Team 1": team(True, False)})

        self.assertTrue(result.is_hard)
        self.assertEqual(result.policy_name, "Commitment")