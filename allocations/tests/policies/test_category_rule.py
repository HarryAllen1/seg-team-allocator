from unittest import TestCase

from allocations.policies.category_rule import CategoryRulePolicy, disclosed_values


def team(attribute, *values):
    return [{attribute: value} for value in values]


class DisclosedValuesTest(TestCase):

    def test_not_provided_and_missing_values_are_skipped_but_false_is_kept(self):
        students = [{"x": 0}, {"x": None}, {"x": False}, {"x": 3}, {}]
        self.assertEqual(disclosed_values(students, "x"), [False, 3])


class SimilarityRuleTest(TestCase):

    def setUp(self):
        self.policy = CategoryRulePolicy("workload", "Workload", aim="similarity", max_categories=1)

    def test_identical_answers_are_satisfied(self):
        result = self.policy.evaluate({"Team 1": team("workload", 2, 2, 2, 2)})
        self.assertTrue(result.is_satisfied)

    def test_different_answers_are_a_violation(self):
        result = self.policy.evaluate({"Team 2": team("workload", 1, 2, 2, 3)})

        self.assertEqual(len(result.violations), 1)
        self.assertEqual(result.violations[0].team_name, "Team 2")
        self.assertEqual(result.violations[0].severity, 2)          # 3 different, 1 allowed
        self.assertIn("3 different workload answers", result.violations[0].message)

    def test_max_categories_can_allow_more_than_one_value(self):
        policy = CategoryRulePolicy("workload", "Workload", aim="similarity", max_categories=2)
        result = policy.evaluate({"Team 1": team("workload", 1, 2, 2, 1)})
        self.assertTrue(result.is_satisfied)

    def test_not_provided_answers_are_ignored(self):
        result = self.policy.evaluate({"Team 1": team("workload", 2, 2, 0, 0)})
        self.assertTrue(result.is_satisfied)

    def test_non_committed_students_are_not_treated_as_not_provided(self):
        policy = CategoryRulePolicy("committed", "Commitment", aim="similarity", max_categories=1)
        result = policy.evaluate({"Team 1": team("committed", True, True, False)})

        self.assertEqual(len(result.violations), 1)

    def test_name_combines_label_and_aim(self):
        result = self.policy.evaluate({"Team 1": team("workload", 2, 2)})
        self.assertEqual(result.policy_name, "Workload similarity")


class DiversityRuleTest(TestCase):

    def test_enough_categories_is_satisfied(self):
        policy = CategoryRulePolicy("ethnicity", "Ethnicity", aim="diversity", min_categories=2)
        result = policy.evaluate({"Team 1": team("ethnicity", 1, 2, 3, 4)})
        self.assertTrue(result.is_satisfied)

    def test_too_few_categories_is_a_violation(self):
        policy = CategoryRulePolicy("ethnicity", "Ethnicity", aim="diversity", min_categories=2)
        result = policy.evaluate({"Team 1": team("ethnicity", 4, 4, 4, 4), "Team 2": team("ethnicity", 1, 2)})

        self.assertEqual(result.violations[0].severity, 1)
        self.assertIn("1 disclosed ethnicity categories", result.violations[0].message)

    def test_too_many_in_one_category_is_a_violation(self):
        policy = CategoryRulePolicy("ethnicity", "Ethnicity", aim="diversity",
                                    min_categories=2, max_per_category=2)
        result = policy.evaluate({"Team 1": team("ethnicity", 1, 1, 1, 2)})

        self.assertEqual(result.violations[0].severity, 1)          # 3 share one, cap 2
        self.assertIn("3 students share one ethnicity answer", result.violations[0].message)

    def test_both_problems_add_up(self):
        policy = CategoryRulePolicy("ethnicity", "Ethnicity", aim="diversity",
                                    min_categories=2, max_per_category=2)
        result = policy.evaluate({"Team 1": team("ethnicity", 1, 1, 1, 1), "Team 2": team("ethnicity", 1, 2)})

        self.assertEqual(result.violations[0].severity, 1 + 2)      # 1 category short, 2 over the cap

    def test_no_cap_means_only_category_count_matters(self):
        policy = CategoryRulePolicy("ethnicity", "Ethnicity", aim="diversity", min_categories=2)
        result = policy.evaluate({"Team 1": team("ethnicity", 1, 1, 1, 2)})
        self.assertTrue(result.is_satisfied)

    def test_policy_can_be_hard_with_a_priority(self):
        policy = CategoryRulePolicy("gender", "Gender", aim="diversity", is_hard=True, priority=5)
        result = policy.evaluate({"Team 1": team("gender", 1, 2)})

        self.assertTrue(result.is_hard)
        self.assertEqual(result.priority, 5)


class MissingAnswersTest(TestCase):

    def test_team_with_no_answers_is_unchecked_not_broken(self):
        for aim in ("similarity", "diversity"):
            with self.subTest(aim=aim):
                policy = CategoryRulePolicy("workload", "Workload", aim=aim)
                result = policy.evaluate({"Team 1": team("workload", 0, 0, 0), "Team 2": team("workload", 1, 2)})

                self.assertEqual([v.team_name for v in result.violations if v.team_name == "Team 1"], [])
                self.assertEqual([entry.team_name for entry in result.unchecked], ["Team 1"])
                self.assertIn("could not be fully checked", result.unchecked[0].message)

    def test_too_few_answers_for_diversity_is_unchecked(self):
        policy = CategoryRulePolicy("ethnicity", "Ethnicity", aim="diversity", min_categories=2)
        result = policy.evaluate({"Team 1": team("ethnicity", 1, 0, 0), "Team 2": team("ethnicity", 1, 2)})

        self.assertTrue(result.is_satisfied)
        self.assertEqual([entry.team_name for entry in result.unchecked], ["Team 1"])

    def test_cohort_with_few_categories_lowers_what_each_team_needs(self):
        policy = CategoryRulePolicy("ethnicity", "Ethnicity", aim="diversity", min_categories=3)
        result = policy.evaluate({"Team 1": team("ethnicity", 1, 2), "Team 2": team("ethnicity", 1, 2)})

        self.assertTrue(result.is_satisfied)
        self.assertIn("only has 2 disclosed ethnicity categories", result.notes[0])

    def test_some_missing_answers_for_similarity_are_unchecked(self):
        policy = CategoryRulePolicy("workload", "Workload", aim="similarity")
        result = policy.evaluate({"Team 1": team("workload", 2, 0, 0, 0)})

        self.assertTrue(result.is_satisfied)
        self.assertEqual([entry.team_name for entry in result.unchecked], ["Team 1"])

    def test_answers_that_already_differ_stay_a_violation(self):
        policy = CategoryRulePolicy("workload", "Workload", aim="similarity")
        result = policy.evaluate({"Team 1": team("workload", 1, 2, 0, 0)})

        self.assertEqual(len(result.violations), 1)
        self.assertEqual(result.unchecked, [])

    def test_answers_already_over_the_cap_stay_a_violation(self):
        policy = CategoryRulePolicy("ethnicity", "Ethnicity", aim="diversity", min_categories=3, max_per_category=1)
        result = policy.evaluate({"Team 1": team("ethnicity", 1, 1, 0, 0), "Team 2": team("ethnicity", 1, 2, 3)})

        self.assertEqual([v.team_name for v in result.violations], ["Team 1"])
        self.assertEqual(result.unchecked, [])

    def test_too_few_missing_answers_to_make_up_the_categories_is_a_violation(self):
        policy = CategoryRulePolicy("ethnicity", "Ethnicity", aim="diversity", min_categories=3)
        result = policy.evaluate({"Team 1": team("ethnicity", 1, 1, 1, 0), "Team 2": team("ethnicity", 1, 2, 3)})

        self.assertEqual([v.team_name for v in result.violations], ["Team 1"])

    def test_a_hard_rule_is_not_lowered_to_what_the_cohort_has(self):
        policy = CategoryRulePolicy("gender", "Gender", aim="diversity", min_categories=2, is_hard=True)
        result = policy.evaluate({"Team 1": team("gender", 1, 1), "Team 2": team("gender", 1, 1)})

        self.assertEqual([v.team_name for v in result.violations], ["Team 1", "Team 2"])
        self.assertEqual(result.notes, [])

    def test_team_with_no_answers_is_unchecked_even_if_nobody_in_the_cohort_answered(self):
        policy = CategoryRulePolicy("ethnicity", "Ethnicity", aim="diversity", min_categories=2)
        result = policy.evaluate({"Team 1": team("ethnicity", 0, 0, 0), "Team 2": team("ethnicity", 0, 0, 0)})

        self.assertEqual([entry.team_name for entry in result.unchecked], ["Team 1", "Team 2"])
    
class MissingAnswersCapTest(TestCase):
    """Missing answers when the team already has enough categories."""

    def test_missing_answers_that_could_push_a_category_over_the_cap_are_unchecked(self):
        policy = CategoryRulePolicy("ethnicity", "Ethnicity", aim="diversity",
                                    min_categories=2, max_per_category=2)
        result = policy.evaluate({"Team 1": team("ethnicity", 1, 2, 2, 0)})

        self.assertTrue(result.is_satisfied)
        self.assertEqual([entry.team_name for entry in result.unchecked], ["Team 1"])

    def test_missing_answers_that_cannot_break_the_cap_are_not_flagged(self):
        policy = CategoryRulePolicy("ethnicity", "Ethnicity", aim="diversity",
                                    min_categories=2, max_per_category=3)
        result = policy.evaluate({"Team 1": team("ethnicity", 1, 2, 2, 0)})   # 2 + 1 missing = 3, cap 3

        self.assertTrue(result.is_satisfied)
        self.assertEqual(result.unchecked, [])

    def test_missing_answers_with_no_cap_are_not_flagged_once_categories_are_met(self):
        policy = CategoryRulePolicy("ethnicity", "Ethnicity", aim="diversity", min_categories=2)
        result = policy.evaluate({"Team 1": team("ethnicity", 1, 2, 0)})

        self.assertTrue(result.is_satisfied)
        self.assertEqual(result.unchecked, [])


class CheckTeamTest(TestCase):

    def test_similarity_check_team_returns_a_violation_for_differing_answers(self):
        policy = CategoryRulePolicy("workload", "Workload", aim="similarity", max_categories=1)
        violation = policy.check_team("Team 1", team("workload", 1, 2, 0))

        self.assertEqual(violation.team_name, "Team 1")
        self.assertEqual(violation.severity, 1)

    def test_similarity_check_team_returns_none_when_answers_match(self):
        policy = CategoryRulePolicy("workload", "Workload", aim="similarity", max_categories=1)
        self.assertIsNone(policy.check_team("Team 1", team("workload", 2, 2, 0)))

    def test_diversity_check_team_uses_min_categories(self):
        policy = CategoryRulePolicy("ethnicity", "Ethnicity", aim="diversity", min_categories=2)

        violation = policy.check_team("Team 1", team("ethnicity", 1, 1, 1))
        self.assertEqual(violation.severity, 1)
        self.assertIsNone(policy.check_team("Team 2", team("ethnicity", 1, 2)))