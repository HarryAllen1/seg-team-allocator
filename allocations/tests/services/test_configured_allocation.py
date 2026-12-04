from decimal import Decimal
from fractions import Fraction
from unittest.mock import patch

from django.test import SimpleTestCase

from allocations.choices import Ethnicity, Gender, Workload
from allocations.services.allocation import (
    AllocationError,
    allocate_students,
    count_genders,
    rule_observations,
    team_cost,
)
from allocations.services.project_rules import default_rule_config, options_for_rules
from allocations.tests.allocation_helpers import students


def config_with_rules(min_size, max_size, **updates):
    config = default_rule_config()
    config.update(min_team_size=min_size, max_team_size=max_size)
    for key, rule in config['rules'].items():
        rule.update(mode='ignore')
        rule.update(updates.get(key, {}))
    return config


class ConfiguredAllocationTests(SimpleTestCase):
    def test_soft_priority_order_changes_the_allocation_without_trading_off_a_higher_rule(self):
        cohort = students(8, c_score=40, ethnicity=Ethnicity.ASIAN)
        for student in cohort[4:]:
            student.c_score = 45
            student.ethnicity = Ethnicity.WHITE
        config = config_with_rules(
            4, 4, c_score={'mode': 'soft', 'aim': 'similarity'}, ethnicity={'mode': 'soft', 'aim': 'diversity'},
        )
        result = allocate_students(cohort, options_for_rules(config))
        self.assertEqual([metric['c_score_spread'] for metric in result.metrics], ['0', '0'])
        self.assertTrue(all(len({member.ethnicity for member in team}) == 1 for team in result.teams))

        config['order'] = ['ethnicity', 'c_score', 'gender', 'workload', 'commitment']
        result = allocate_students(reversed(cohort), options_for_rules(config))
        self.assertEqual([metric['c_score_spread'] for metric in result.metrics], ['5', '5'])
        for team in result.teams:
            self.assertEqual(sum(member.ethnicity == Ethnicity.ASIAN for member in team), 2)
        measurement = result.metrics[0]['rule_observations'][0]['measurement']
        self.assertIn('4 of 6 disclosed pairs differ', measurement)
        self.assertNotIn('target', measurement)
        self.assertIsNone(result.metrics[0]['rule_observations'][0]['passes'])
        self.assertEqual(result.warnings, ())

    def test_soft_rules_report_insufficient_disclosed_data_without_a_warning(self):
        config = config_with_rules(
            4, 4, c_score={'mode': 'soft'}, ethnicity={'mode': 'soft'}, gender={'mode': 'soft'},
        )
        result = allocate_students(students(4, c_score=None), options_for_rules(config))
        self.assertEqual(result.warnings, ())
        self.assertEqual(
            [rule['measurement'] for rule in result.metrics[0]['rule_observations']],
            ['Insufficient disclosed data to compare'] * 3,
        )

    def test_different_team_counts_are_compared_using_the_average_team_cost(self):
        cohort = students(6)
        for student, mark in zip(cohort, (0, 0, 0, 1, 1, 4), strict=True):
            student.c_score = mark
        config = config_with_rules(2, 4, c_score={'mode': 'soft', 'aim': 'similarity'})
        result = allocate_students(cohort, options_for_rules(config))
        self.assertEqual([len(team) for team in result.teams], [2, 2, 2])
        self.assertEqual(sum(Decimal(metric['c_score_spread']) for metric in result.metrics), 4)

    def test_numeric_diversity_rewards_separation_between_adjacent_disclosed_scores(self):
        config = config_with_rules(4, 5, c_score={'mode': 'soft', 'aim': 'diversity'})
        options = options_for_rules(config)
        distinct, clustered = students(5, c_score=None), students(5, c_score=None)
        for team, marks in ((distinct, (40, 50, 60, 70)), (clustered, (40, 40, 70, 70))):
            for student, mark in zip(team, marks):
                student.c_score = mark
        self.assertEqual(team_cost(distinct, options), (-10, -10))
        self.assertEqual(team_cost(clustered, options), (0, -10))

    def test_categorical_rules_use_disclosed_pairs_and_support_both_directions(self):
        team = students(4, ethnicity=Ethnicity.WHITE, workload=Workload.MEET)
        team[0].ethnicity = Ethnicity.ASIAN
        team[0].workload = Workload.EXCEED
        team[0].committed = False
        team[1].ethnicity = Ethnicity.NOT_PROVIDED
        for key, matching, different in (
            ('ethnicity', Fraction(1, 3), Fraction(2, 3)),
            ('workload', Fraction(1, 2), Fraction(1, 2)),
            ('commitment', Fraction(1, 2), Fraction(1, 2)),
        ):
            for aim, probability in (('similarity', matching), ('diversity', different)):
                with self.subTest(key=key, aim=aim):
                    config = config_with_rules(4, 4, **{key: {'mode': 'soft', 'aim': aim}})
                    self.assertEqual(team_cost(team, options_for_rules(config)), (-probability,))

    def test_hard_rules_apply_together_including_inclusive_decimal_mark_bands(self):
        config = config_with_rules(
            4, 4,
            c_score={'mode': 'hard', 'aim': 'diversity', 'bands': [[0, 39.99], [40, 69.99], [70, 100]]},
            gender={'mode': 'hard', 'aim': 'pairing'},
            workload={'mode': 'hard', 'aim': 'similarity'},
            ethnicity={'mode': 'hard', 'aim': 'diversity', 'max_per_category': 2},
            commitment={'mode': 'hard', 'aim': 'diversity', 'max_per_category': 2},
        )
        options = options_for_rules(config)
        cohort = students(8)
        for index, (student, mark) in enumerate(zip(cohort, ('39.99', 40, 70, 90, 0, '69.99', 70, 100), strict=True)):
            student.c_score = Decimal(mark)
            student.gender = Gender.WOMAN if index % 2 == 0 else Gender.MAN
            student.workload = Workload.MEET if index < 4 else Workload.EXCEED
            student.ethnicity = Ethnicity.ASIAN if index % 2 == 0 else Ethnicity.WHITE
            student.committed = index % 2 == 0
        result = allocate_students(reversed(cohort), options)
        self.assertCountEqual([student for team in result.teams for student in team], cohort)
        for team in result.teams:
            self.assertTrue(all(rule['passes'] for rule in rule_observations(team, options, count_genders(cohort))))
        self.assertEqual(result.warnings, ())

    def test_pairing_exempts_a_student_only_when_no_match_exists_in_the_cohort(self):
        config = config_with_rules(4, 4, gender={'mode': 'hard', 'aim': 'pairing'})
        options = options_for_rules(config)
        cohort = students(8, gender=Gender.NOT_PROVIDED)
        cohort[0].gender = Gender.WOMAN
        result = allocate_students(cohort, options)
        self.assertEqual(result.warnings, ())
        cohort[4].gender = Gender.WOMAN
        result = allocate_students(cohort, options)
        self.assertTrue(any(cohort[0] in team and cohort[4] in team for team in result.teams))

    def test_proven_missing_band_and_search_cutoff_are_distinct(self):
        config = config_with_rules(4, 4, c_score={'mode': 'hard', 'aim': 'diversity'})
        with self.assertRaisesRegex(AllocationError, 'only 0 marks are in that band'):
            allocate_students(students(8), options_for_rules(config))

        config = config_with_rules(4, 4, c_score={'mode': 'soft', 'aim': 'similarity'})
        with patch('allocations.services.allocation.MAX_CONSTRUCTION_CHECKS', 0):
            result = allocate_students(students(8), options_for_rules(config))
        self.assertTrue(result.search_limited)
        self.assertEqual(len(result.teams), 2)

        config = config_with_rules(4, 4, gender={'mode': 'hard', 'aim': 'pairing'})
        with (
            patch('allocations.services.configured_allocation._contiguous_seed', return_value=(None, None)),
            patch('allocations.services.allocation.MAX_CONSTRUCTION_CHECKS', 0),
            self.assertRaisesRegex(AllocationError, 'search limit.*Feasibility.*could not be determined'),
        ):
            allocate_students(students(8), options_for_rules(config))

    def test_proven_small_conflict_excludes_an_unrelated_hard_rule(self):
        config = config_with_rules(
            4, 4,
            c_score={'mode': 'hard', 'aim': 'similarity', 'max_spread': 10},
            gender={'mode': 'hard', 'aim': 'pairing'},
            commitment={'mode': 'hard', 'aim': 'similarity'},
        )
        cohort = students(8, gender=Gender.MAN)
        for index, student in enumerate(cohort):
            student.c_score = 40 if index < 4 else 80
        for index in (0, 4):
            cohort[index].gender = Gender.WOMAN

        with self.assertRaises(AllocationError) as error:
            allocate_students(cohort, options_for_rules(config))
        message = str(error.exception)
        self.assertIn('C-score similarity (spread at most 10 points)', message)
        self.assertIn('Gender pairing', message)
        self.assertNotIn('Commitment', message)
