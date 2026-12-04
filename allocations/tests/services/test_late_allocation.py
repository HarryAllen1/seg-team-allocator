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

