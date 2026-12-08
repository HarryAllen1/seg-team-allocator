from decimal import Decimal
from fractions import Fraction
from unittest.mock import patch

from django.test import SimpleTestCase

from allocations.choices import Ethnicity, Gender, Workload
from allocations.services.allocation import (
    AllocationError,
    allocate_students,
    count_genders,
    known_marks,
    score_spread,
    team_cost,
)
from allocations.services.configured_allocation import (
    SearchLimitReached,
    _hard_rule_description,
    _improve,
    _pair_changes,
    _raise_hard_conflict,
)
from allocations.services.configured_scoring import RULE_LABELS
from allocations.services.project_rules import default_rule_config, options_for_rules
from allocations.tests.allocation_helpers import students

THREE_BANDS = [[0, 39.99], [40, 69.99], [70, 100]]


def config_with_rules(min_size, max_size, **updates):
    config = default_rule_config()
    config.update(min_team_size=min_size, max_team_size=max_size)
    for key, rule in config['rules'].items():
        rule.update(mode='ignore')
        rule.update(updates.get(key, {}))
    return config


def spread(team):
    return (max(team) - min(team),)


def always(team):
    return True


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
        self.assertEqual([score_spread(known_marks(team)) for team in result.teams], [0, 0])
        self.assertTrue(all(len({member.ethnicity for member in team}) == 1 for team in result.teams))

        config['order'] = ['ethnicity', 'c_score', 'gender', 'workload', 'commitment']
        result = allocate_students(reversed(cohort), options_for_rules(config))
        self.assertEqual([score_spread(known_marks(team)) for team in result.teams], [5, 5])
        for team in result.teams:
            self.assertEqual(sum(member.ethnicity == Ethnicity.ASIAN for member in team), 2)
        self.assertEqual(result.metrics, ())
        self.assertEqual(result.warnings, ())

    def test_different_team_counts_are_compared_using_the_average_team_cost(self):
        cohort = students(6)
        for student, mark in zip(cohort, (0, 0, 0, 1, 1, 4), strict=True):
            student.c_score = mark
        config = config_with_rules(2, 4, c_score={'mode': 'soft', 'aim': 'similarity'})
        result = allocate_students(cohort, options_for_rules(config))
        self.assertEqual([len(team) for team in result.teams], [2, 2, 2])
        self.assertEqual(sum(score_spread(known_marks(team)) for team in result.teams), 4)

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
            marks = known_marks(team)
            self.assertTrue(any(mark < 40 for mark in marks))
            self.assertTrue(any(40 <= mark < 70 for mark in marks))
            self.assertTrue(any(mark >= 70 for mark in marks))
            self.assertCountEqual(count_genders(team).values(), [2, 2])
            self.assertEqual(len({member.workload for member in team}), 1)
            self.assertEqual(sum(member.ethnicity == Ethnicity.ASIAN for member in team), 2)
            self.assertEqual(sum(member.committed for member in team), 2)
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

    # --- Added coverage tests -------------------------------------------------

    def test_search_finds_a_partition_for_hard_only_rules_when_no_seed_fits(self):
        # Only hard rules, so there is no soft cost: skips the small exact search
        # and the improvement pass (lines 79 false branch, 81->83).
        config = config_with_rules(4, 4, gender={'mode': 'hard', 'aim': 'pairing'})
        cohort = students(8, gender=Gender.MAN)
        for student in cohort[:4]:
            student.gender = Gender.WOMAN
        with patch('allocations.services.configured_allocation._contiguous_seed', return_value=(None, None)):
            result = allocate_students(cohort, options_for_rules(config))
        self.assertFalse(result.search_limited)
        self.assertCountEqual([student for team in result.teams for student in team], cohort)
        for team in result.teams:
            self.assertEqual(len(team), 4)
            self.assertTrue(all(count >= 2 for count in count_genders(team).values()))

    def test_large_cohort_conflict_is_proven_by_search_and_reports_every_hard_rule(self):
        # 16 students skips the exact search and the per-rule conflict narrowing
        # (lines 80, 106->124). The workload group of four holds the only woman
        # of that workload, so pairing fails before any team is built (293, 308-309).
        config = config_with_rules(
            4, 4,
            gender={'mode': 'hard', 'aim': 'pairing'},
            workload={'mode': 'hard', 'aim': 'similarity', 'max_categories': 1},
        )
        cohort = students(16, gender=Gender.MAN, workload=Workload.EXCEED)
        for student in cohort[:4]:
            student.workload = Workload.MEET
        for index in (0, 4, 5):
            cohort[index].gender = Gender.WOMAN

        with self.assertRaises(AllocationError) as error:
            allocate_students(cohort, options_for_rules(config))
        message = str(error.exception)
        self.assertIn('Gender pairing', message)
        self.assertIn(f"{RULE_LABELS['workload']} similarity (at most 1 disclosed categories)", message)

    def test_search_backtracks_through_mark_bands_before_proving_a_conflict(self):
        # Every band has enough marks for the up-front check, but the two women
        # (the only low marks) must share a team, leaving the men without a low mark.
        # The first ordering reaches the band pruning and backtracking
        # (277, 295-298, 315-318, 337->exit, 362); the interleaved ordering leaves a
        # remainder that was already proven to fail (305).
        config = config_with_rules(
            4, 4,
            c_score={'mode': 'hard', 'aim': 'diversity', 'bands': THREE_BANDS},
            gender={'mode': 'hard', 'aim': 'pairing'},
        )
        options = options_for_rules(config)
        for marks in ((10, 10, 50, 50, 90, 90, 90, 90), (10, 10, 50, 90, 50, 90, 90, 90)):
            with self.subTest(marks=marks):
                cohort = students(8, gender=Gender.MAN)
                for student, mark in zip(cohort, marks, strict=True):
                    student.c_score = mark
                cohort[0].gender = cohort[1].gender = Gender.WOMAN
                with self.assertRaises(AllocationError) as error:
                    allocate_students(cohort, options)
                message = str(error.exception)
                self.assertIn('C-score diversity (a mark in each of 3 bands)', message)
                self.assertIn('Gender pairing', message)

    def test_hard_rule_descriptions_cover_every_rule_shape(self):
        cases = (
            ('c_score', {'aim': 'diversity', 'bands': [[0, 49.99], [50, 100]]},
             f"{RULE_LABELS['c_score']} diversity (a mark in each of 2 bands)"),
            ('workload', {'aim': 'similarity', 'max_categories': 2},
             f"{RULE_LABELS['workload']} similarity (at most 2 disclosed categories)"),
            ('ethnicity', {'aim': 'diversity', 'min_categories': 2},
             f"{RULE_LABELS['ethnicity']} diversity (at least 2 disclosed categories)"),
            ('ethnicity', {'aim': 'diversity', 'min_categories': 2, 'max_per_category': 1},
            (f"{RULE_LABELS['ethnicity']} diversity "
             '(at least 2 disclosed categories, at most 1 students per category)'),),
        )
        for key, rule, expected in cases:
            with self.subTest(key=key, rule=rule):
                self.assertEqual(_hard_rule_description(key, rule), expected)

    def test_conflict_narrowing_keeps_a_rule_when_its_subset_search_hits_the_limit(self):
        config = config_with_rules(
            4, 4, gender={'mode': 'hard', 'aim': 'pairing'}, commitment={'mode': 'hard', 'aim': 'similarity'},
        )
        with (
            patch(
                'allocations.services.configured_allocation._search_for_partition',
                side_effect=SearchLimitReached,
            ) as search,
            self.assertRaises(AllocationError) as error,
        ):
            _raise_hard_conflict(students(8), options_for_rules(config), ['gender', 'commitment'], 100)
        self.assertEqual(search.call_count, 2)
        message = str(error.exception)
        self.assertIn('Gender pairing', message)
        self.assertIn(f"{RULE_LABELS['commitment']} similarity", message)

    def test_categorical_similarity_bound_names_the_category_that_cannot_form_teams(self):
        config = config_with_rules(3, 4, commitment={'mode': 'hard', 'aim': 'similarity', 'max_categories': 1})
        cohort = students(10)
        for index, student in enumerate(cohort):
            student.committed = index >= 2
        with self.assertRaisesRegex(AllocationError, 'similarity requires teams within the No category'):
            allocate_students(cohort, options_for_rules(config))

    def test_categorical_diversity_bounds_reject_impossible_cohorts(self):
        config = config_with_rules(4, 4, ethnicity={'mode': 'hard', 'aim': 'diversity', 'min_categories': 2})
        with self.assertRaisesRegex(AllocationError, 'needs 2 disclosed categories per team'):
            allocate_students(students(8, ethnicity=Ethnicity.ASIAN), options_for_rules(config))

        config = config_with_rules(
            4, 4, ethnicity={'mode': 'hard', 'aim': 'diversity', 'min_categories': 2, 'max_per_category': 2},
        )
        cohort = students(8, ethnicity=Ethnicity.ASIAN)
        for student in cohort[6:]:
            student.ethnicity = Ethnicity.WHITE
        with self.assertRaisesRegex(AllocationError, 'per category in a team'):
            allocate_students(cohort, options_for_rules(config))

    def test_seed_keeps_the_larger_team_when_smaller_teams_cost_the_same(self):
        # Equal marks make every team size cost the same, so the seed takes the
        # "not better" branch when comparing sizes (199->189).
        config = config_with_rules(2, 4, c_score={'mode': 'soft', 'aim': 'similarity'})
        cohort = students(6, c_score=50)
        result = allocate_students(cohort, options_for_rules(config))
        self.assertCountEqual([student for team in result.teams for student in team], cohort)
        self.assertTrue(all(2 <= len(team) <= 4 for team in result.teams))
        self.assertEqual(sum(score_spread(known_marks(team)) for team in result.teams), 0)

    def test_pair_changes_include_moves_only_when_sizes_allow(self):
        changes = list(_pair_changes([1, 2, 3], [4, 5, 6], 2, 4))
        self.assertEqual(len(changes), 9 + 3 + 3)
        self.assertIn(([2, 3], [4, 5, 6, 1]), changes)
        self.assertIn(([1, 2, 3, 4], [5, 6]), changes)

        self.assertEqual(len(list(_pair_changes([1, 2], [3, 4], 2, 2))), 4)

    def test_improve_applies_swaps_until_no_change(self):
        teams = [[1, 9], [9, 1]]
        limited = _improve(teams, 2, 2, always, spread, limit=1000, passes=3)
        self.assertFalse(limited)
        self.assertCountEqual(teams, [[9, 9], [1, 1]])

    def test_improve_reports_a_limit_when_passes_run_out(self):
        teams = [[1, 9], [9, 1]]
        self.assertTrue(_improve(teams, 2, 2, always, spread, limit=1000, passes=1))
        self.assertCountEqual(teams, [[9, 9], [1, 1]])

    def test_improve_stops_when_the_check_limit_is_reached(self):
        teams = [[1, 9], [9, 1]]
        self.assertTrue(_improve(teams, 2, 2, always, spread, limit=0, passes=3))
        self.assertEqual(teams, [[1, 9], [9, 1]])

    def test_improve_skips_changes_that_break_hard_rules(self):
        teams = [[1, 9], [9, 1]]
        self.assertFalse(_improve(teams, 2, 2, lambda team: team in ([1, 9], [9, 1]), spread, 1000, 3))
        self.assertEqual(teams, [[1, 9], [9, 1]])