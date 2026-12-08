from decimal import Decimal
from unittest import TestCase
from unittest.mock import patch

from allocations.choices import Ethnicity, Gender, Workload
from allocations.services.allocation import (
    MAX_STUDENTS,
    AllocationError,
    AllocationOptions,
    allocate_students,
    gender_issues,
    team_cost,
    team_satisfies_hard_rules,
    validate_students,
)
from allocations.tests.allocation_helpers import students


class AllocationTests(TestCase):
    def assert_partition(self, cohort, result, sizes=(4, 5)):
        self.assertEqual(sorted(s.email for s in cohort), sorted(s.email for team in result.teams for s in team))
        for team in result.teams:
            self.assertIn(len(team), sizes)
            self.assertEqual(len({s.committed for s in team}), 1)

    def test_valid_small_cohort_sizes(self):
        for count in range(4, 51):
            feasible = any(4 * teams <= count <= 5 * teams for teams in range(1, count))
            with self.subTest(count=count):
                if feasible:
                    cohort = students(count)
                    self.assert_partition(cohort, allocate_students(cohort))
                else:
                    with self.assertRaises(AllocationError):
                        allocate_students(students(count))

    def test_minimum_cohort(self):
        result = allocate_students(students(4), AllocationOptions(ethnicity_mode='ignore'))
        self.assertEqual(len(result.teams), 1)
        self.assertEqual(result.warnings, ())

    def test_maximum_cohort(self):
        cohort = students(MAX_STUDENTS)
        result = allocate_students(cohort)
        self.assert_partition(cohort, result)
        self.assertTrue(result.search_limited)

    def test_over_maximum(self):
        with self.assertRaisesRegex(AllocationError, 'at most 1000'):
            allocate_students(students(MAX_STUDENTS + 1))

    def test_commitment_groups_stay_separate(self):
        cohort = students(9)
        for student in cohort[4:]:
            student.committed = False
        result = allocate_students(cohort)
        self.assert_partition(cohort, result)
        self.assertEqual([len(team) for team in result.teams], [4, 5])

    def test_infeasible_commitment_group_rejects_whole_cohort(self):
        cohort = students(8)
        cohort[-1].committed = False
        with self.assertRaisesRegex(AllocationError, 'commitment Yes group has 7'):
            allocate_students(cohort)

    def test_feasibility_is_checked_before_improvement(self):
        cohort = students(11)
        for student in cohort[8:]:
            student.committed = False
        with (
            patch('allocations.services.allocation._improve_teams') as improve,
            self.assertRaisesRegex(AllocationError, 'commitment No group has 3'),
        ):
            allocate_students(cohort)
        improve.assert_not_called()

    def test_mark_bands_respect_target_when_possible(self):
        cohort = students(10)
        for index, student in enumerate(cohort):
            student.c_score = Decimal(30 if index < 5 else 80)
        result = allocate_students(cohort, AllocationOptions(ethnicity_mode='ignore'))
        self.assertEqual(result.warnings, ())
        self.assertEqual({m['c_score_spread'] for m in result.metrics}, {'0'})

    def test_unavoidable_mark_spread_is_returned_as_warning(self):
        cohort = students(4)
        cohort[-1].c_score = Decimal(100)
        result = allocate_students(cohort)
        self.assertIn('spread 40 exceeds the target 10', result.warnings[0])
        self.assertTrue(result.metrics[0]['c_score_exceeded'])

    def test_unmarked_students_can_fill_both_score_bands(self):
        cohort = students(8, c_score=None)
        for student, mark in zip(cohort, (40, 40, 80, 80)):
            student.c_score = Decimal(mark)

        result = allocate_students(cohort)

        self.assert_partition(cohort, result)
        for team, metric in zip(result.teams, result.metrics, strict=True):
            self.assertEqual(sum(student.c_score is None for student in team), 2)
            self.assertEqual(metric['c_score_spread'], '0')
            self.assertFalse(metric['c_score_exceeded'])

    def test_decimal_marks_and_zero_target(self):
        cohort = students(4, c_score=Decimal('60.01'))
        cohort[-1].c_score = Decimal('60.02')
        result = allocate_students(cohort, AllocationOptions(c_score_mode='soft', c_score_target=Decimal(0)))
        self.assertEqual(result.metrics[0]['c_score_spread'], '0.01')
        self.assertEqual(result.metrics[0]['high_penalty'], 4)

    def test_undisclosed_values_are_excluded_from_pair_comparisons(self):
        cohort = students(4, c_score=None)
        cohort[0].gender = Gender.WOMAN
        cohort[0].ethnicity = Ethnicity.WHITE
        cohort[0].workload = Workload.MEET
        result = allocate_students(cohort, AllocationOptions(gender_mode='ignore'))
        self.assertEqual(result.metrics[0]['ethnicity_repeated_pairs'], 0)
        self.assertEqual(result.metrics[0]['workload_mismatched_pairs'], 0)
        self.assertEqual(result.metrics[0]['low_penalty'], '4')
        self.assertTrue(any('ethnic' in warning.lower() for warning in result.warnings))

    def test_unique_gender_in_a_diverse_team_needs_no_warning(self):
        cohort = students(4, gender=Gender.MAN)
        cohort[0].gender = Gender.WOMAN
        self.assertEqual(allocate_students(cohort, AllocationOptions(ethnicity_mode='ignore')).warnings, ())
        cohort[0].gender = Gender.NOT_PROVIDED
        self.assertEqual(gender_issues(cohort), [])

    def test_other_gender_prefers_diverse_teammates(self):
        cohort = students(4)
        cohort[0].gender = Gender.OTHER_NON_BINARY
        self.assertEqual(gender_issues(cohort), [cohort[0].email])
        cohort[1].gender = Gender.MAN
        self.assertEqual(gender_issues(cohort), [])

    def test_other_gender_with_same_category_peer(self):
        self.assertEqual(gender_issues(students(4, gender=Gender.OTHER_NON_BINARY)), [])

    def test_configurable_team_size_limits(self):
        for minimum, maximum, count in ((2, 3, 7), (3, 3, 9), (6, 10, 17), (1, 1, 4)):
            with self.subTest(minimum=minimum, maximum=maximum):
                result = allocate_students(students(count), AllocationOptions(min_team_size=minimum, max_team_size=maximum))
                self.assertEqual(sum(map(len, result.teams)), count)
                self.assertTrue(all(minimum <= len(team) <= maximum for team in result.teams))

    def test_soft_commitment_handles_small_minority_group(self):
        cohort = students(8)
        cohort[-1].committed = False
        result = allocate_students(cohort, AllocationOptions(commitment_mode='soft'))
        self.assertEqual(sum(map(len, result.teams)), 8)
        self.assertTrue(any(m['mixed_commitment'] for m in result.metrics))
        self.assertTrue(any('commitment answers are different' in warning for warning in result.warnings))

    def test_ignored_commitment_can_mix_without_penalty(self):
        cohort = students(4)
        cohort[0].committed = False
        result = allocate_students(cohort, AllocationOptions(commitment_mode='ignore', ethnicity_mode='ignore'))
        self.assertEqual(result.metrics[0]['commitment_label'], 'Mixed')
        self.assertFalse(result.metrics[0]['mixed_commitment'])
        self.assertEqual(result.metrics[0]['high_penalty'], 0)
        self.assertEqual(result.warnings, ())

    def test_minimal_records_with_unused_attributes_omitted(self):
        cohort = students(4, c_score=None)
        result = allocate_students(cohort, AllocationOptions(c_score_mode='ignore', commitment_mode='ignore'))
        self.assertEqual(len(result.teams[0]), 4)
        self.assertIsNone(result.metrics[0]['c_score_spread'])
        self.assertEqual(result.metrics[0]['commitment_label'], 'Yes')

    def test_c_score_metrics_use_only_known_marks(self):
        for mode in ('soft', 'hard'):
            for marks, expected in (
                ([], (None, None, None)),
                ([Decimal('60.01')], (Decimal('60.01'), Decimal('60.01'), Decimal(0))),
                ([Decimal('60.01'), Decimal('70.01')], (Decimal('60.01'), Decimal('70.01'), Decimal(10))),
            ):
                with self.subTest(mode=mode, marks=marks):
                    cohort = students(4, c_score=None)
                    for student, mark in zip(cohort, marks):
                        student.c_score = mark
                    result = allocate_students(cohort, AllocationOptions(c_score_mode=mode))
                    self.assert_partition(cohort, result)
                    metrics = result.metrics[0]
                    values = (metrics['c_score_min'], metrics['c_score_max'], metrics['c_score_spread'])
                    self.assertEqual(
                        tuple(Decimal(value) if value is not None else None for value in values),
                        expected,
                    )
                    self.assertFalse(metrics['c_score_exceeded'])

    def test_c_score_hard_rejects_spread_above_target(self):
        cohort = students(4, c_score=Decimal('60.01'))
        cohort[0].c_score = Decimal('70.02')
        with self.assertRaises(AllocationError):
            allocate_students(cohort, AllocationOptions(c_score_mode='hard'))

    def test_c_score_ignore_keeps_metrics_without_scoring_or_warnings(self):
        cohort = students(4)
        cohort[0].c_score = Decimal(100)
        result = allocate_students(cohort, AllocationOptions(c_score_mode='ignore', ethnicity_mode='ignore'))
        self.assertEqual(result.metrics[0]['c_score_spread'], '40')
        self.assertEqual(result.metrics[0]['high_penalty'], 0)
        self.assertFalse(result.metrics[0]['c_score_exceeded'])
        self.assertEqual(result.warnings, ())

    def test_soft_commitment_uses_user_default(self):
        cohort = students(4)
        result = allocate_students(cohort, AllocationOptions(commitment_mode='soft'))
        self.assertFalse(result.metrics[0]['mixed_commitment'])
        self.assertEqual(result.metrics[0]['commitment_label'], 'Yes')

    def test_gender_improvement_pairs_students_when_possible(self):
        for gender in (Gender.WOMAN, Gender.OTHER_NON_BINARY):
            with self.subTest(gender=gender):
                cohort = students(8, gender=Gender.MAN)
                for index in (0, 4):
                    cohort[index].gender = gender
                result = allocate_students(cohort)
                self.assertTrue(any(sum(s.gender == gender for s in team) == 2 for team in result.teams))
                self.assertFalse(any(m['gender_issues'] for m in result.metrics))

    def test_gender_pairing_uses_the_whole_cohort_across_commitment_groups(self):
        cohort = students(8, gender=Gender.MAN)
        for student in cohort[4:]:
            student.committed = False
        for index in (0, 4):
            cohort[index].gender = Gender.OTHER_NON_BINARY
        result = allocate_students(cohort)
        for team_number, index in enumerate((0, 4), start=1):
            metric = result.metrics[team_number - 1]
            self.assertEqual(metric['gender_issues'], [cohort[index].email])
            self.assertEqual(metric['high_penalty'], 10000)
            self.assertTrue(any(cohort[index].email in warning for warning in result.warnings))

    def test_gender_hard_allows_cohort_singleton_with_another_disclosed_category(self):
        cohort = students(4, gender=Gender.MAN)
        cohort[0].gender = Gender.WOMAN
        result = allocate_students(cohort, AllocationOptions(gender_mode='hard'))
        self.assertEqual(result.metrics[0]['gender_issues'], [])
        for student in cohort[1:]:
            student.gender = Gender.NOT_PROVIDED
        with self.assertRaises(AllocationError):
            allocate_students(cohort, AllocationOptions(gender_mode='hard'))

    def test_gender_hard_rejects_splitting_two_peers_across_commitment_groups(self):
        cohort = students(8, gender=Gender.MAN)
        for student in cohort[4:]:
            student.committed = False
        for index in (0, 4):
            cohort[index].gender = Gender.OTHER_NON_BINARY
        with self.assertRaises(AllocationError):
            allocate_students(cohort, AllocationOptions(gender_mode='hard'))

    def test_conflicting_high_tier_preferences_are_reported(self):
        cohort = students(4)
        cohort[0].gender = Gender.WOMAN
        cohort[0].c_score = Decimal(10)
        result = allocate_students(cohort, AllocationOptions(ethnicity_mode='ignore'))
        self.assertEqual(len(result.warnings), 2)

    def test_lower_tier_cannot_trade_away_high_tier(self):
        cohort = students(8)
        for index, student in enumerate(cohort):
            student.c_score = Decimal(0 if index < 4 else 100)
            student.workload = Workload.REDUCED if index % 2 else Workload.EXCEED
            student.ethnicity = Ethnicity.WHITE if index < 4 else Ethnicity.ASIAN
        result = allocate_students(cohort, AllocationOptions(c_score_mode='soft', c_score_target=Decimal(0)))
        self.assertTrue(all(m['high_penalty'] == 0 for m in result.metrics))
        self.assertTrue(all(len({s.ethnicity for s in team}) == 1 for team in result.teams))

    def test_workload_similarity_improves_within_high_tier_ties(self):
        cohort = students(8, workload=Workload.EXCEED)
        for student in cohort[1::2]:
            student.workload = Workload.REDUCED
        result = allocate_students(cohort, AllocationOptions(ethnicity_mode='ignore'))
        self.assertTrue(all(len({s.workload for s in team}) == 1 for team in result.teams))

    def test_workload_soft_uses_ordered_distances_and_skips_undisclosed(self):
        cohort = students(4)
        cohort[0].workload = Workload.REDUCED
        options = AllocationOptions(workload_mode='soft', ethnicity_mode='ignore')
        for workload, expected_cost in ((Workload.MEET, 2), (Workload.EXCEED, 4)):
            with self.subTest(workload=workload):
                cohort[1].workload = workload
                result = allocate_students(cohort, options)
                self.assertEqual(result.metrics[0]['workload_mismatched_pairs'], 1)
                self.assertEqual(result.metrics[0]['low_penalty'], str(expected_cost))

    def test_workload_hard_allows_undisclosed_but_rejects_different_known_values(self):
        cohort = students(4)
        cohort[0].workload = Workload.MEET
        options = AllocationOptions(workload_mode='hard')
        result = allocate_students(cohort, options)
        self.assertEqual(result.metrics[0]['workload_mismatched_pairs'], 0)
        cohort[1].workload = Workload.EXCEED
        with self.assertRaises(AllocationError):
            allocate_students(cohort, options)

    def test_ethnic_diversity_improves_within_high_tier_ties(self):
        cohort = students(8, ethnicity=Ethnicity.ASIAN)
        for student in cohort[4:]:
            student.ethnicity = Ethnicity.WHITE
        result = allocate_students(cohort, AllocationOptions(workload_mode='ignore'))
        self.assertTrue(all(len({s.ethnicity for s in team}) == 2 for team in result.teams))

    def test_ethnicity_hard_needs_two_disclosed_categories(self):
        cohort = students(4)
        options = AllocationOptions(ethnicity_mode='hard')
        with self.assertRaises(AllocationError):
            allocate_students(cohort, options)
        cohort[0].ethnicity = Ethnicity.ASIAN
        with self.assertRaises(AllocationError):
            allocate_students(cohort, options)
        cohort[1].ethnicity = Ethnicity.WHITE
        self.assert_partition(cohort, allocate_students(cohort, options))

    def test_search_can_change_team_count_and_member_order(self):
        cohort = students(10, ethnicity=Ethnicity.WHITE)
        for index in (0, 3, 6):
            cohort[index].workload = Workload.REDUCED
        for index in (1, 4, 7):
            cohort[index].workload = Workload.MEET
        for index in (2, 5):
            cohort[index].workload = Workload.EXCEED
        for index in (1, 2, 8):
            cohort[index].ethnicity = Ethnicity.ASIAN
        options = AllocationOptions(workload_mode='hard', ethnicity_mode='hard', min_team_size=3)
        result = allocate_students(cohort, options)
        self.assert_partition(cohort, result, sizes=(3, 4, 5))
        self.assertEqual(sorted(len(team) for team in result.teams), [3, 3, 4])
        self.assertTrue(all(metric['workload_mismatched_pairs'] == 0 for metric in result.metrics))
        self.assertTrue(all({s.ethnicity for s in team} == {Ethnicity.ASIAN, Ethnicity.WHITE} for team in result.teams))

    def test_swaps_preserve_hard_c_scores_despite_soft_workload_cost(self):
        cohort = students(12, c_score=Decimal(20))
        for student in cohort[6:]:
            student.c_score = Decimal(80)
        for student in cohort[::2]:
            student.workload = Workload.MEET
        for student in cohort[1::2]:
            student.workload = Workload.EXCEED
        options = AllocationOptions(max_team_size=6, c_score_mode='hard')
        result = allocate_students(cohort, options)
        self.assert_partition(cohort, result, sizes=(4, 5, 6))
        self.assertEqual([len(team) for team in result.teams], [6, 6])
        self.assertEqual({metric['c_score_spread'] for metric in result.metrics}, {'0'})
        self.assertTrue(all(metric['workload_mismatched_pairs'] for metric in result.metrics))

    def test_disabled_preferences_have_no_effect(self):
        cohort = students(4, gender=Gender.MAN, workload=Workload.EXCEED, ethnicity=Ethnicity.ASIAN)
        cohort[0].gender = Gender.WOMAN
        cohort[0].workload = Workload.REDUCED
        options = AllocationOptions(gender_mode='ignore', workload_mode='ignore', ethnicity_mode='ignore')
        self.assertEqual(team_cost(cohort, options), (0, 0))
        self.assertEqual(allocate_students(cohort, options).warnings, ())

    def test_tied_solutions_are_deterministic_and_input_order_independent(self):
        cohort = students(13)
        result = allocate_students(cohort)
        self.assertEqual(result, allocate_students(reversed(cohort)))
        self.assertEqual(result, allocate_students(cohort))

    def test_input_is_not_mutated(self):
        cohort = students(8)
        before = [vars(student).copy() for student in cohort]
        result = allocate_students(cohort)
        self.assertEqual([vars(student) for student in cohort], before)
        self.assertCountEqual([id(student) for team in result.teams for student in team], [id(student) for student in cohort])

    def test_duplicate_emails_are_rejected_case_insensitively(self):
        cohort = students(4)
        cohort[1].email = ' ' + cohort[0].email.upper() + ' '
        with self.assertRaisesRegex(AllocationError, 'Duplicate student email'):
            allocate_students(cohort)

    def test_same_names_with_distinct_emails_are_allowed(self):
        cohort = students(4, first_name='Alex', last_name='Smith')
        self.assert_partition(cohort, allocate_students(cohort))

    def test_validation_preserves_stored_names_and_email(self):
        student = students(1, first_name=' Alex ', last_name=' Smith ', email=' ALEX@EXAMPLE.ORG ')[0]
        validated = validate_students([student])[0]
        self.assertIs(validated, student)
        self.assertEqual((student.first_name, student.last_name, student.email), (' Alex ', ' Smith ', ' ALEX@EXAMPLE.ORG '))

    def test_invalid_student_fields(self):
        invalid = {
            'first_name': ['', ' ' * 2, 'a' * 51, None],
            'last_name': ['', 'a' * 51, 12],
            'email': ['', 'invalid', 'a@b', 'a b@example.org', 'a' * 255, None],
            'committed': [None, 1, 'yes'],
            'c_score': ['bad', -1, 101, True, Decimal('NaN'), float('inf'), Decimal('60.001'), Decimal('1e-1000000')],
            'gender': ['woman', '1', None, -1, 4, True, 1.0], 'workload': ['high', '1', None, -1, 4, True, 1.0],
            'ethnicity': ['asian', '1', None, -1, 6, False, 1.0],
        }
        for field, values in invalid.items():
            for value in values:
                with self.subTest(field=field, value=value), self.assertRaises(AllocationError):
                    allocate_students(students(4, **{field: value}))

    def test_empty_and_malformed_cohort(self):
        for cohort in ([], None, [None], ['student']):
            with self.subTest(cohort=cohort), self.assertRaises(AllocationError):
                allocate_students(cohort)

    def test_invalid_options(self):
        for options in (None, {}):
            with self.subTest(options=options), self.assertRaises(AllocationError):
                allocate_students(students(4), options)

        for fields in (
            {'c_score_target': 'bad'}, {'c_score_target': Decimal('NaN')},
            {'commitment_mode': 'invalid'}, {'gender_mode': 1}, {'workload_mode': 'off'},
            {'ethnicity_mode': 'invalid'}, {'c_score_mode': 'invalid'},
            {'min_team_size': 0}, {'min_team_size': True}, {'max_team_size': 11},
            {'min_team_size': 6, 'max_team_size': 5},
        ):
            with self.subTest(fields=fields), self.assertRaises(AllocationError):
                allocate_students(students(4), AllocationOptions(**fields))

    def test_search_budget_is_reported(self):
        with patch('allocations.services.allocation.MAX_SWAP_CHECKS', 0):
            result = allocate_students(students(8), AllocationOptions(ethnicity_mode='ignore'))
        self.assertTrue(result.search_limited)
        self.assertEqual(result.warnings, ())

    def test_construction_budget_error_identifies_a_search_limit(self):
        cohort = students(8, ethnicity=Ethnicity.WHITE)
        for student in cohort[:2]:
            student.ethnicity = Ethnicity.ASIAN
        with (
            patch('allocations.services.allocation.MAX_CONSTRUCTION_CHECKS', 0),
            self.assertRaisesRegex(AllocationError, '(?i)search.*limit|budget'),
        ):
            allocate_students(cohort, AllocationOptions(ethnicity_mode='hard'))

    def test_required_c_scores_are_checked_for_every_student(self):
        cohort = students(4)
        self.assertEqual(validate_students(cohort, require_c_score=True), cohort)

        cohort[2].c_score = None
        with self.assertRaisesRegex(AllocationError, 'C-score is required when prior attainment is considered'):
            validate_students(cohort, require_c_score=True)

    def test_unmarked_students_stay_in_place_when_spreading_them_costs_the_same(self):
        cohort = students(4, c_score=None)
        cohort[0].c_score = Decimal(0)
        cohort[1].c_score = Decimal(100)

        result = allocate_students(cohort)

        self.assertEqual(len(result.teams), 1)
        self.assertEqual(result.metrics[0]['c_score_spread'], '100')

    def test_hard_workload_sorts_by_workload_when_mark_order_cannot_form_teams(self):
        cohort = students(8)
        for student in cohort[::2]:
            student.workload = Workload.MEET
        for student in cohort[1::2]:
            student.workload = Workload.EXCEED

        result = allocate_students(cohort, AllocationOptions(workload_mode='hard'))

        self.assert_partition(cohort, result)
        self.assertTrue(all(len({s.workload for s in team}) == 1 for team in result.teams))

    def test_search_skips_interchangeable_students_after_a_failed_branch(self):
        # The two women must share a team, which leaves four White men who
        # cannot meet hard ethnicity; every man has the same profile, so after
        # the first one fails the others are skipped.
        cohort = students(8, gender=Gender.MAN, ethnicity=Ethnicity.WHITE)
        for student in cohort[:2]:
            student.gender = Gender.WOMAN
            student.ethnicity = Ethnicity.ASIAN
        options = AllocationOptions(gender_mode='hard', ethnicity_mode='hard')

        with self.assertRaisesRegex(AllocationError, 'cannot form teams that satisfy the selected hard constraints'):
            allocate_students(cohort, options)

    def test_search_does_not_extend_a_partial_team_that_breaks_a_hard_rule(self):
        # The compatibility filter normally stops this, so force a partial
        # team of two or more to fail.
        def reject_partial_teams(team, options, cohort_gender_counts, *, complete=True):
            if not complete and len(team) > 1:
                return False
            return team_satisfies_hard_rules(team, options, cohort_gender_counts, complete=complete)

        cohort = students(8, ethnicity=Ethnicity.WHITE)
        for student in cohort[:2]:
            student.ethnicity = Ethnicity.ASIAN

        with (
            patch('allocations.services.allocation.team_satisfies_hard_rules', side_effect=reject_partial_teams),
            self.assertRaisesRegex(AllocationError, 'cannot form teams that satisfy the selected hard constraints'),
        ):
            allocate_students(cohort, AllocationOptions(ethnicity_mode='hard'))

    def test_improvement_reports_a_limit_when_every_pass_changes_teams(self):
        cohort = students(8, workload=Workload.EXCEED)
        for student in cohort[1::2]:
            student.workload = Workload.REDUCED

        with patch('allocations.services.allocation.MAX_SWAP_PASSES', 1):
            result = allocate_students(cohort, AllocationOptions(ethnicity_mode='ignore'))

        self.assertTrue(result.search_limited)