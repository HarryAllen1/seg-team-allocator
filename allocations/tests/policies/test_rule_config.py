from decimal import Decimal
from unittest import TestCase

from allocations.policies.attainment import (
    AttainmentBandsPolicy,
    AttainmentSpreadPolicy,
)
from allocations.policies.category_rule import CategoryRulePolicy
from allocations.policies.evaluation import evaluate_policies
from allocations.policies.gender import GenderPolicy
from allocations.policies.rule_config import policies_for_rules, priority_for
from allocations.policies.team_size import TeamSizePolicy

ORDER = ["c_score", "gender", "ethnicity", "workload", "commitment"]


def default_config():
    """The same shape as the allocator's default rule settings."""
    rules = {
        key: {
            "mode": "hard" if key == "commitment" else "soft",
            "aim": {"gender": "pairing", "ethnicity": "diversity"}.get(key, "similarity"),
            "min_categories": 2, "max_categories": 1, "max_per_category": None,
        }
        for key in ("gender", "ethnicity", "workload", "commitment")
    }
    rules["c_score"] = {"mode": "ignore", "aim": "similarity", "max_spread": 10,
                        "bands": [[0, 39.99], [40, 69.99], [70, 100]]}
    return {"min_team_size": 4, "max_team_size": 5, "order": list(ORDER), "rules": rules}


def find(policies, cls):
    return next(p for p in policies if isinstance(p, cls))


class PriorityForTest(TestCase):

    def test_first_rule_gets_highest_priority(self):
        self.assertEqual(priority_for("c_score", ORDER), 5)
        self.assertEqual(priority_for("commitment", ORDER), 1)

    def test_rule_missing_from_order_gets_priority_one(self):
        self.assertEqual(priority_for("unknown", ORDER), 1)


class PoliciesForRulesTest(TestCase):

    def test_team_size_comes_first_and_is_hard(self):
        policies = policies_for_rules(default_config())

        self.assertIsInstance(policies[0], TeamSizePolicy)
        self.assertTrue(policies[0].is_hard)
        self.assertEqual((policies[0].min_size, policies[0].max_size), (4, 5))

    def test_ignored_rules_get_no_policy(self):
        policies = policies_for_rules(default_config())       # c_score is ignored by default

        self.assertFalse(any(isinstance(p, (AttainmentSpreadPolicy, AttainmentBandsPolicy)) for p in policies))
        self.assertEqual(len(policies), 5)                     # team size + 4 rules

    def test_mode_decides_hard_or_soft(self):
        policies = policies_for_rules(default_config())
        commitment = next(p for p in policies if getattr(p, "attribute", None) == "committed")
        workload = next(p for p in policies if getattr(p, "attribute", None) == "workload")

        self.assertTrue(commitment.is_hard)
        self.assertFalse(workload.is_hard)

    def test_gender_pairing_uses_gender_policy(self):
        self.assertIsInstance(find(policies_for_rules(default_config()), GenderPolicy), GenderPolicy)

    def test_gender_diversity_uses_category_rule(self):
        config = default_config()
        config["rules"]["gender"]["aim"] = "diversity"
        policies = policies_for_rules(config)

        self.assertFalse(any(isinstance(p, GenderPolicy) for p in policies))
        self.assertTrue(any(getattr(p, "attribute", None) == "gender" for p in policies))

    def test_commitment_rule_reads_the_committed_field(self):
        policies = policies_for_rules(default_config())
        self.assertTrue(any(getattr(p, "attribute", None) == "committed" for p in policies))

    def test_priorities_follow_the_order(self):
        policies = policies_for_rules(default_config())

        self.assertEqual(find(policies, GenderPolicy).priority, 4)
        ethnicity = next(p for p in policies if getattr(p, "attribute", None) == "ethnicity")
        self.assertEqual(ethnicity.priority, 3)

    def test_c_score_similarity_uses_spread_with_decimal_limit(self):
        config = default_config()
        config["rules"]["c_score"]["mode"] = "soft"
        spread = find(policies_for_rules(config), AttainmentSpreadPolicy)

        self.assertEqual(spread.max_spread, Decimal(10))
        self.assertEqual(spread.priority, 5)

    def test_c_score_diversity_uses_bands(self):
        config = default_config()
        config["rules"]["c_score"].update(mode="hard", aim="diversity")
        bands = find(policies_for_rules(config), AttainmentBandsPolicy)

        self.assertTrue(bands.is_hard)
        self.assertEqual(len(bands.bands), 3)

    def test_category_limits_are_passed_through(self):
        config = default_config()
        config["rules"]["ethnicity"].update(min_categories=3, max_per_category=2)
        ethnicity = next(p for p in policies_for_rules(config) if isinstance(p, CategoryRulePolicy)
                         and p.attribute == "ethnicity")

        self.assertEqual((ethnicity.min_categories, ethnicity.max_per_category), (3, 2))

    def test_mixed_commitment_makes_allocation_invalid_under_default_rules(self):
        student = {"first_name": "A", "last_name": "B", "email": "x", "gender": 0,
                   "ethnicity": 0, "workload": 0, "c_score": None}
        team = [dict(student, email=f"{i}@x", committed=i != 3) for i in range(4)]

        evaluation = evaluate_policies(policies_for_rules(default_config()), {"Team 1": team})

        self.assertFalse(evaluation.is_valid)        # commitment is hard by default