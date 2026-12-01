from unittest import TestCase

from allocations.policies.gender import GenderPolicy
from allocations.policies.team_size import TeamSizePolicy
from allocations.services.amendments import (
    AmendmentError,
    amend_allocation,
    find_team_of,
    move_student,
)


def student(email, gender=0):
    return {"first_name": email, "last_name": "Test", "email": email, "gender": gender}


def sample_allocation():
    return {
        "Team 1": [student("a@x", 1), student("b@x", 1), student("c@x", 2), student("d@x", 2)],
        "Team 2": [student("e@x", 1), student("f@x", 1), student("g@x", 2), student("h@x", 2)],
    }


def emails(team):
    return sorted(s["email"] for s in team)


class FindTeamOfTest(TestCase):

    def test_finds_student_in_first_team(self):
        self.assertEqual(find_team_of(sample_allocation(), "a@x"), "Team 1")

    def test_finds_student_in_later_team(self):
        self.assertEqual(find_team_of(sample_allocation(), "h@x"), "Team 2")

    def test_unknown_email_is_an_error(self):
        with self.assertRaises(AmendmentError):
            find_team_of(sample_allocation(), "nobody@x")


class MoveStudentTest(TestCase):

    def test_student_ends_up_in_target_team_only(self):
        result = move_student(sample_allocation(), "a@x", "Team 2")

        self.assertIn("a@x", emails(result["Team 2"]))
        self.assertNotIn("a@x", emails(result["Team 1"]))

    def test_every_student_still_appears_exactly_once(self):
        result = move_student(sample_allocation(), "a@x", "Team 2")
        all_emails = [s["email"] for team in result.values() for s in team]

        self.assertEqual(len(all_emails), 8)
        self.assertEqual(len(set(all_emails)), 8)

    def test_original_allocation_is_not_changed(self):
        original = sample_allocation()
        move_student(original, "a@x", "Team 2")

        self.assertIn("a@x", emails(original["Team 1"]))
        self.assertEqual(len(original["Team 2"]), 4)

    def test_moving_to_the_same_team_changes_nothing(self):
        result = move_student(sample_allocation(), "a@x", "Team 1")
        self.assertEqual(emails(result["Team 1"]), emails(sample_allocation()["Team 1"]))

    def test_unknown_student_is_an_error(self):
        with self.assertRaises(AmendmentError):
            move_student(sample_allocation(), "nobody@x", "Team 2")

    def test_unknown_team_is_an_error(self):
        with self.assertRaises(AmendmentError):
            move_student(sample_allocation(), "a@x", "Team 99")

    def test_student_can_be_moved_to_an_earlier_team(self):
        result = move_student(sample_allocation(), "e@x", "Team 1")

        self.assertIn("e@x", emails(result["Team 1"]))
        self.assertNotIn("e@x", emails(result["Team 2"]))


class AmendAllocationTest(TestCase):

    def setUp(self):
        self.policies = [TeamSizePolicy(min_size=4, max_size=4), GenderPolicy(is_hard=False)]

    def test_move_breaking_a_hard_condition_gives_a_warning(self):
        outcome = amend_allocation(sample_allocation(), "a@x", "Team 2", self.policies)

        self.assertFalse(outcome.evaluation.is_valid)
        self.assertIsNotNone(outcome.warning)

    def test_new_violations_name_the_teams_affected_by_the_move(self):
        outcome = amend_allocation(sample_allocation(), "a@x", "Team 2", self.policies)
        teams = {v.team_name for v in outcome.new_violations}

        # Team 1 shrinks to 3 and its remaining woman is left alone; Team 2 grows to 5.
        self.assertEqual(teams, {"Team 1", "Team 2"})

    def test_violations_that_existed_before_are_not_reported_as_new(self):
        allocation = {
            "Team 1": [student(f"{i}@one") for i in range(5)],   # already too big
            "Team 2": [student(f"{i}@two") for i in range(4)],
            "Team 3": [student(f"{i}@three") for i in range(4)],
        }
        policies = [TeamSizePolicy(min_size=4, max_size=4)]

        outcome = amend_allocation(allocation, "0@two", "Team 3", policies)
        teams = {v.team_name for v in outcome.new_violations}

        self.assertEqual(teams, {"Team 2", "Team 3"})

    def test_harmless_move_has_no_warning_and_no_new_violations(self):
        policies = [TeamSizePolicy(min_size=3, max_size=5)]
        outcome = amend_allocation(sample_allocation(), "a@x", "Team 2", policies)

        self.assertIsNone(outcome.warning)
        self.assertEqual(outcome.new_violations, [])