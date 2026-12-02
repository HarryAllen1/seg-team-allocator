from decimal import Decimal
from unittest import TestCase

from allocations.services.allocation import (
    AllocationError,
    AllocationOptions,
    allocate_students,
)
from allocations.services.late_allocation import allocate_late_student
from allocations.tests.allocation_helpers import students


class LateAllocationTests(TestCase):
    def test_unmarked_student_can_fill_vacancy_unless_scores_are_required(self):
        cohort = students(5)
        teams = allocate_students(cohort[:4]).teams
        newcomer = cohort[-1]
        newcomer.c_score = None

        result = allocate_late_student(teams, newcomer)
        self.assertEqual(result.teams, ((*teams[0], newcomer),))
        with self.assertRaisesRegex(AllocationError, 'C-score is required'):
            allocate_late_student(teams, newcomer, AllocationOptions(use_c_score=True))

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
                result = allocate_late_student(teams, cohort[-1], AllocationOptions(use_c_score=True))

                self.assertEqual(result.teams, tuple(expected))

    def test_three_full_teams_give_one_student_to_new_team(self):
        cohort = students(16)
        teams = [cohort[:5], cohort[5:10], cohort[10:15]]
        newcomer = cohort[-1]
        expected_moves = (cohort[3], cohort[9], cohort[12])
        for member in (*expected_moves, newcomer):
            member.c_score = Decimal(90)

        result = allocate_late_student(teams, newcomer, AllocationOptions(use_c_score=True))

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
        options = AllocationOptions(use_c_score=True, min_team_size=4, max_team_size=6)

        result = allocate_late_student(teams, cohort[-1], options)

        self.assertEqual(tuple(map(len, result.teams)), (4, 5, 6, 4))
        self.assertEqual(result.teams[2], tuple(teams[2]))
        self.assertCountEqual(result.teams[-1], [cohort[index] for index in (0, 5, 11, 18)])
