from decimal import Decimal
from unittest import TestCase
from unittest.mock import patch

from allocations.choices import Ethnicity, Gender, Workload
from allocations.services.allocation import (
    AllocationError,
    AllocationOptions,
    allocate_students,
)
from allocations.services.late_allocation import allocate_late_student
from allocations.services.project_rules import default_rule_config, options_for_rules
from allocations.tests.allocation_helpers import students


class LateAllocationTests(TestCase):
    def test_unmarked_student_can_fill_vacancy_in_every_score_mode(self):
        cohort = students(5)
        teams = allocate_students(cohort[:4]).teams
        newcomer = cohort[-1]
        newcomer.c_score = None

        for mode in ('hard', 'soft', 'ignore'):
            with self.subTest(mode=mode):
                result = allocate_late_student(teams, newcomer, AllocationOptions(c_score_mode=mode))
                self.assertEqual(result.teams, ((*teams[0], newcomer),))
                self.assertFalse(result.metrics[0]['c_score_exceeded'])

    def test_direct_placement_chooses_the_best_compatible_vacancy(self):
        for scenario, first_mark, second_high_mark, destination in (
            ('smallest penalty increase', 43, 80, 2),
            ('first compatible team wins a tie', 60, 60, 1),
        ):
            with self.subTest(scenario=scenario):
                cohort = students(13)
                teams = [cohort[:4], cohort[4:8], cohort[8:12]]
                for member in teams[0]:
                    member.committed = False
                for member in teams[1]:
                    member.c_score = Decimal(first_mark)
                teams[2][-1].c_score = Decimal(second_high_mark)

                expected = [tuple(team) for team in teams]
                expected[destination] += (cohort[-1],)
                result = allocate_late_student(teams, cohort[-1], AllocationOptions(c_score_mode='soft'))

                self.assertEqual(result.teams, tuple(expected))

    def test_three_full_teams_give_one_student_to_new_team(self):
        cohort = students(16)
        teams = [cohort[:5], cohort[5:10], cohort[10:15]]
        newcomer = cohort[-1]
        expected_moves = (cohort[3], cohort[9], cohort[12])
        for member in (*expected_moves, newcomer):
            member.c_score = Decimal(90)

        result = allocate_late_student(teams, newcomer, AllocationOptions(c_score_mode='soft'))

        self.assertEqual(result.teams[-1], (newcomer, *expected_moves))
        for original, updated, moved in zip(teams, result.teams[:-1], expected_moves, strict=True):
            self.assertEqual(updated, tuple(member for member in original if member != moved))

    def test_two_full_teams_cannot_accommodate_an_eleventh_student(self):
        cohort = students(11)
        teams = [cohort[:5], cohort[5:10]]

        with self.assertRaises(AllocationError):
            allocate_late_student(teams, cohort[-1])

        self.assertEqual(teams, [cohort[:5], cohort[5:10]])

    def test_an_incompatible_full_team_cant_give_the_missing_teammate(self):
        cohort = students(16)
        teams = [cohort[:5], cohort[5:10], cohort[10:15]]
        for member in teams[2]:
            member.committed = False

        with self.assertRaises(AllocationError):
            allocate_late_student(teams, cohort[-1])

        self.assertEqual(teams, [cohort[:5], cohort[5:10], cohort[10:15]])

    def test_registering_same_student_twice_keeps_original_placement(self):
        cohort = students(9)
        initial = allocate_students(cohort[:8])
        newcomer = cohort[-1]
        placed = allocate_late_student(initial.teams, newcomer)

        with self.assertRaises(AllocationError):
            allocate_late_student(placed.teams, newcomer)

        self.assertEqual(placed.teams, ((*initial.teams[0], newcomer), initial.teams[1]))

    def test_custom_sizes_allow_three_moves_from_only_two_teams(self):
        cohort = students(19)
        teams = [cohort[:6], cohort[6:12], cohort[12:18]]
        for index in (5, 11, 17, 18):
            cohort[index].c_score = Decimal(90)
        options = AllocationOptions(c_score_mode='soft', min_team_size=4, max_team_size=6)

        result = allocate_late_student(teams, cohort[-1], options)

        self.assertEqual(tuple(map(len, result.teams)), (4, 5, 6, 4))
        self.assertEqual(result.teams[2], tuple(teams[2]))
        self.assertCountEqual(result.teams[-1], [cohort[index] for index in (0, 5, 11, 18)])

    def test_hard_workload_and_score_reject_incompatible_vacancies(self):
        cohort = students(7, workload=Workload.MEET)
        teams = [cohort[:2], cohort[2:4], cohort[4:6]]
        for member in teams[0]:
            member.workload = Workload.REDUCED
        cohort[2].c_score = Decimal(35)
        cohort[5].workload = Workload.NOT_PROVIDED
        cohort[5].c_score = None
        options = AllocationOptions(
            workload_mode='hard', c_score_mode='hard', min_team_size=2, max_team_size=3,
            c_score_target=Decimal(25),
        )
        cohort[-1].c_score = Decimal(61)

        result = allocate_late_student(teams, cohort[-1], options)

        self.assertEqual(result.teams, (tuple(teams[0]), tuple(teams[1]), (*teams[2], cohort[-1])))

    def test_second_student_of_the_same_gender_needs_the_first_to_move(self):
        cohort = students(6, gender=Gender.MAN)
        cohort[0].gender = cohort[-1].gender = Gender.WOMAN
        teams = [cohort[:3], cohort[3:5]]
        options = AllocationOptions(gender_mode='hard', min_team_size=2, max_team_size=3)

        result = allocate_late_student(teams, cohort[-1], options)

        self.assertEqual(result.teams, (tuple(cohort[1:3]), tuple(teams[1]), (cohort[-1], cohort[0])))
        self.assertEqual(teams, [cohort[:3], cohort[3:5]])

    def test_pair_can_move_together_when_one_move_would_break_hard_gender(self):
        cohort = students(5, gender=Gender.MAN)
        cohort[0].gender = cohort[1].gender = Gender.WOMAN
        options = AllocationOptions(gender_mode='hard', min_team_size=2, max_team_size=4)

        result = allocate_late_student([cohort[:4]], cohort[-1], options)

        self.assertEqual(result.teams, (tuple(cohort[:2]), (cohort[-1], *cohort[2:4])))

    def test_hard_ethnicity_requires_diversity_in_the_source_and_new_team(self):
        cohort = students(5)
        cohort[0].ethnicity = cohort[1].ethnicity = Ethnicity.ASIAN
        cohort[2].ethnicity = cohort[3].ethnicity = Ethnicity.BLACK
        options = AllocationOptions(ethnicity_mode='hard', min_team_size=2, max_team_size=4)

        result = allocate_late_student([cohort[:4]], cohort[-1], options)

        self.assertEqual(result.teams, ((cohort[1], cohort[3]), (cohort[-1], cohort[0], cohort[2])))

    def test_new_team_can_grow_above_minimum_to_pair_two_moved_students(self):
        cohort = students(7, gender=Gender.MAN)
        cohort[-1].gender = Gender.WOMAN
        options = AllocationOptions(gender_mode='hard', min_team_size=2, max_team_size=3)

        result = allocate_late_student([cohort[:3], cohort[3:6]], cohort[-1], options)

        self.assertEqual(result.teams, (tuple(cohort[1:3]), tuple(cohort[4:6]), (cohort[-1], cohort[0], cohort[3])))

    def test_available_moves_depend_on_each_teams_current_size(self):
        cohort = students(9, c_score=Decimal(10))
        teams = [cohort[:4], cohort[4:8]]
        for index in (2, 3, 7):
            cohort[index].c_score = Decimal(20)
        cohort[-1].c_score = Decimal(30)
        options = AllocationOptions(c_score_mode='hard', min_team_size=3, max_team_size=5)

        result = allocate_late_student(teams, cohort[-1], options)
        self.assertEqual(tuple(map(len, result.teams)), (3, 3, 3))
        self.assertEqual(result.teams[-1], (cohort[-1], cohort[2], cohort[7]))

        cohort[7].c_score = Decimal(10)

        with self.assertRaisesRegex(AllocationError, 'Cannot place'):
            allocate_late_student(teams, cohort[-1], options)
        self.assertEqual(teams, [cohort[:4], cohort[4:8]])

    def test_search_limit_returns_a_valid_result_or_reports_the_limit(self):
        cohort = students(4)
        teams = [cohort[:3]]
        options = AllocationOptions(min_team_size=2, max_team_size=3)
        limit = 'allocations.services.late_allocation.MAX_DONOR_CHECKS'

        with patch(limit, 1):
            result = allocate_late_student(teams, cohort[-1], options)
        self.assertTrue(result.search_limited)
        self.assertEqual(result.teams, (tuple(cohort[1:3]), (cohort[-1], cohort[0])))

        with patch(limit, 0), self.assertRaisesRegex(AllocationError, 'search limit'):
            allocate_late_student(teams, cohort[-1], options)
        self.assertEqual(teams, [cohort[:3]])

    def test_teams_must_be_collections_of_students(self):
        with self.assertRaisesRegex(AllocationError, 'provide existing teams as collections of students'):
            allocate_late_student(None, students(1)[0])

    def test_a_full_cohort_cannot_take_another_student(self):
        cohort = students(3)

        with (
            patch('allocations.services.late_allocation.MAX_STUDENTS', 2),
            self.assertRaisesRegex(AllocationError, 'at most 2 students'),
        ):
            allocate_late_student([cohort[:2]], cohort[-1])

    def test_the_same_user_cannot_be_placed_twice_under_a_new_email(self):
        cohort = students(3)
        cohort[0].pk = cohort[-1].pk = 1

        with self.assertRaisesRegex(AllocationError, 'appears more than once'):
            allocate_late_student([cohort[:2]], cohort[-1])

    def test_ignored_gender_places_the_student_without_counting_genders(self):
        cohort = students(5)
        teams = allocate_students(cohort[:4]).teams

        result = allocate_late_student(teams, cohort[-1], AllocationOptions(gender_mode='ignore'))

        self.assertEqual(result.teams, ((*teams[0], cohort[-1]),))

    def test_a_new_team_without_moves_cannot_skip_the_affected_team(self):
        # min_team_size=1 makes the first search try a team of just the newcomer,
        # which is rejected because the first woman's team must give her up.
        cohort = students(4, gender=Gender.MAN)
        cohort[0].gender = cohort[-1].gender = Gender.WOMAN
        options = AllocationOptions(gender_mode='hard', min_team_size=1, max_team_size=3)

        result = allocate_late_student([cohort[:3]], cohort[-1], options)

        self.assertEqual(result.teams, (tuple(cohort[1:3]), (cohort[-1], cohort[0])))

    def test_donors_after_the_affected_team_are_not_used_on_their_own(self):
        cohort = students(7, gender=Gender.MAN)
        cohort[0].gender = cohort[-1].gender = Gender.WOMAN
        teams = [cohort[:3], cohort[3:6]]
        options = AllocationOptions(gender_mode='hard', min_team_size=2, max_team_size=3)

        result = allocate_late_student(teams, cohort[-1], options)

        self.assertEqual(result.teams, (tuple(cohort[1:3]), tuple(teams[1]), (cohort[-1], cohort[0])))

    def test_an_affected_team_at_minimum_size_cannot_give_up_a_member(self):
        cohort = students(6, gender=Gender.MAN)
        cohort[0].gender = cohort[-1].gender = Gender.WOMAN
        teams = [cohort[:2], cohort[2:5]]
        options = AllocationOptions(gender_mode='hard', min_team_size=2, max_team_size=3)

        with self.assertRaisesRegex(AllocationError, 'Cannot place'):
            allocate_late_student(teams, cohort[-1], options)
        self.assertEqual(teams, [cohort[:2], cohort[2:5]])

    def test_search_limit_inside_a_second_donor_stops_the_whole_search(self):
        cohort = students(9)
        teams = [cohort[:4], cohort[4:8]]
        options = AllocationOptions(min_team_size=3, max_team_size=4)

        with (
            patch('allocations.services.late_allocation.MAX_DONOR_CHECKS', 1),
            self.assertRaisesRegex(AllocationError, 'search limit'),
        ):
            allocate_late_student(teams, cohort[-1], options)
        self.assertEqual(teams, [cohort[:4], cohort[4:8]])


class ConfiguredLateAllocationTests(TestCase):
    def options(self, minimum=2, maximum=3, **rules):
        config = default_rule_config()
        config.update(min_team_size=minimum, max_team_size=maximum)
        for name, settings in rules.items():
            config['rules'][name].update(settings)
        return options_for_rules(config)

    def test_uses_first_hard_valid_vacancy_even_when_another_matches_soft_rule(self):
        cohort = students(7, c_score=Decimal(80))
        teams = [cohort[:2], cohort[2:4], cohort[4:6]]
        for member in teams[0]:
            member.committed = False
        for member in teams[1]:
            member.c_score = Decimal(20)

        result = allocate_late_student(teams, cohort[-1], self.options(c_score={'mode': 'soft'}))

        self.assertEqual(result.teams, (tuple(teams[0]), (*teams[1], cohort[-1]), tuple(teams[2])))
        self.assertFalse(result.search_limited)

    def test_moves_one_existing_student_between_teams_when_no_direct_placement_is_valid(self):
        cohort = students(8, c_score=Decimal(80))
        teams = [cohort[:4], cohort[4:7]]
        for index in (0, 1, 2, 7):
            cohort[index].c_score = Decimal(20)
        cohort[3].c_score = None

        result = allocate_late_student(teams, cohort[-1], self.options(3, 4, c_score={'mode': 'hard'}))

        self.assertEqual(result.teams, ((*cohort[:3], cohort[-1]), (*teams[1], cohort[3])))
        self.assertEqual(teams, [cohort[:4], cohort[4:7]])

    def test_equal_move_counts_do_not_compare_soft_scores(self):
        cohort = students(7, c_score=Decimal(80))
        teams = [cohort[:3], cohort[3:6]]
        for member in teams[0]:
            member.c_score = Decimal(20)

        result = allocate_late_student(teams, cohort[-1], self.options(c_score={'mode': 'soft'}))

        self.assertEqual(result.teams, (tuple(cohort[1:3]), tuple(teams[1]), (cohort[-1], cohort[0])))

    def test_can_move_two_students_through_different_existing_teams(self):
        cohort = students(12)
        teams = [cohort[:4], cohort[4:8], cohort[8:11]]
        marks = (20, 20, 20, 30, 40, 40, 40, 40, 50, 50, 50, 20)
        for member, mark in zip(cohort, marks, strict=True):
            member.c_score = Decimal(mark)

        result = allocate_late_student(teams, cohort[-1], self.options(3, 4, c_score={'mode': 'hard'}))

        self.assertEqual(result.teams, (
            (*cohort[:3], cohort[-1]), (*cohort[5:8], cohort[3]), (*teams[2], cohort[4]),
        ))

    def test_can_close_a_team_after_the_size_limits_change(self):
        cohort = students(5)
        teams = [cohort[:2], cohort[2:4]]

        result = allocate_late_student(teams, cohort[-1], self.options(5, 6))

        self.assertEqual(result.teams, ((), (*teams[1], cohort[-1], *teams[0])))

    def test_an_empty_existing_team_does_not_block_direct_placement(self):
        cohort = students(3)

        result = allocate_late_student([[], cohort[:2]], cohort[-1], self.options())

        self.assertEqual(result.teams, ((), tuple(cohort)))

    def test_can_reuse_an_empty_existing_team(self):
        cohort = students(4)

        result = allocate_late_student([[], cohort[:3]], cohort[-1], self.options())

        self.assertEqual(result.teams, ((cohort[-1], cohort[0]), tuple(cohort[1:3])))

    def test_hard_gender_pairing_allows_the_only_member_of_a_gender(self):
        cohort = students(3)
        cohort[-1].gender = Gender.WOMAN

        result = allocate_late_student([cohort[:2]], cohort[-1], self.options(gender={'mode': 'hard'}))

        self.assertEqual(result.teams, (tuple(cohort),))

    def test_second_member_of_a_gender_removes_the_hard_pairing_exception(self):
        cohort = students(6, gender=Gender.MAN)
        cohort[0].gender = cohort[-1].gender = Gender.WOMAN
        teams = [cohort[:3], cohort[3:5]]

        result = allocate_late_student(teams, cohort[-1], self.options(gender={'mode': 'hard'}))

        self.assertEqual(result.teams, (tuple(cohort[1:3]), tuple(teams[1]), (cohort[-1], cohort[0])))

    def test_configured_search_limit_is_distinct_from_impossible_team_sizes(self):
        cohort = students(4)
        teams = [cohort[:3]]
        limit = 'allocations.services.late_allocation.MAX_CONFIGURED_MOVE_CHECKS'

        with patch(limit, 0), self.assertRaisesRegex(AllocationError, 'search limit'):
            allocate_late_student(teams, cohort[-1], self.options())
        with self.assertRaisesRegex(AllocationError, 'Cannot place'):
            allocate_late_student(teams, cohort[-1], self.options(3, 3))

        self.assertEqual(teams, [cohort[:3]])

    def test_moves_that_leave_an_invalid_team_unchanged_are_skipped(self):
        # The first team breaks the hard spread before the newcomer arrives, so
        # moving nobody, or moving only from the second team, is skipped.
        cohort = students(5, c_score=Decimal(80))
        cohort[0].c_score = cohort[-1].c_score = Decimal(20)
        teams = [cohort[:2], cohort[2:4]]

        result = allocate_late_student(teams, cohort[-1], self.options(c_score={'mode': 'hard'}))

        self.assertEqual(result.teams, ((cohort[0], cohort[-1]), (*teams[1], cohort[1])))
        self.assertEqual(teams, [cohort[:2], cohort[2:4]])

    def test_reports_no_placement_after_trying_every_move_count(self):
        cohort = students(4, c_score=Decimal(20))
        cohort[-1].c_score = Decimal(80)
        teams = [cohort[:3]]

        with self.assertRaisesRegex(AllocationError, 'Cannot place'):
            allocate_late_student(teams, cohort[-1], self.options(c_score={'mode': 'hard'}))
        self.assertEqual(teams, [cohort[:3]])