from decimal import Decimal
from unittest import TestCase

from allocations.policies.attainment import AttainmentSpreadPolicy
from allocations.policies.gender import GenderPolicy
from allocations.policies.team_size import TeamSizePolicy
from allocations.services.allocation_settings import AllocationSettings


class AllocationSettingsTest(TestCase):

    def test_options_and_policies_use_the_same_team_sizes(self):
        settings = AllocationSettings(min_team_size=3, max_team_size=6)
        options = settings.to_options()
        team_size = settings.to_policies()[0]

        self.assertEqual((options.min_team_size, options.max_team_size), (3, 6))
        self.assertEqual((team_size.min_size, team_size.max_size), (3, 6))

    def test_spread_target_matches_attainment_policy(self):
        settings = AllocationSettings(use_c_score=True, max_c_score_spread=Decimal(15))
        attainment = next(p for p in settings.to_policies() if isinstance(p, AttainmentSpreadPolicy))

        self.assertEqual(settings.to_options().c_score_target, Decimal(15))
        self.assertEqual(attainment.max_spread, Decimal(15))

    def test_team_size_policy_is_always_included_and_hard(self):
        settings = AllocationSettings(use_gender=False, use_c_score=False, use_ethnicity=False)
        policies = settings.to_policies()

        self.assertEqual(len(policies), 1)
        self.assertIsInstance(policies[0], TeamSizePolicy)
        self.assertTrue(policies[0].is_hard)

    def test_disabling_gender_removes_it_from_options_and_policies(self):
        settings = AllocationSettings(use_gender=False)

        self.assertEqual(settings.to_options().gender_mode, "ignore")
        self.assertFalse(any(isinstance(p, GenderPolicy) for p in settings.to_policies()))

    def test_gender_policy_is_soft_with_high_priority_by_default(self):
        gender = next(p for p in AllocationSettings().to_policies() if isinstance(p, GenderPolicy))

        self.assertFalse(gender.is_hard)
        self.assertEqual(gender.priority, 10)

    def test_default_settings_include_three_policies(self):
        self.assertEqual(len(AllocationSettings().to_policies()), 3)

    def test_switches_map_to_soft_and_ignored_modes(self):
        for name in ("gender", "workload", "ethnicity", "c_score"):
            for enabled, mode in ((True, "soft"), (False, "ignore")):
                with self.subTest(constraint=name, enabled=enabled):
                    settings = AllocationSettings(**{f"use_{name}": enabled})
                    self.assertEqual(getattr(settings.to_options(), f"{name}_mode"), mode)
