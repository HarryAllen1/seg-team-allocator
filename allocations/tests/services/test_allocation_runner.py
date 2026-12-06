from types import SimpleNamespace
from unittest.mock import patch

from django.test import TestCase

from allocations.models import User
from allocations.services.allocation import AllocationError
from allocations.services.allocation_runner import run_allocation
from allocations.services.allocation_settings import AllocationSettings


def make_students(count):
    """Create `count` students with varied gender, ethnicity and c-scores."""
    return [
        User.objects.create_user(
            username=f"student{i}@kcl.ac.uk",
            email=f"student{i}@kcl.ac.uk",
            first_name="Student",
            last_name=f"Number{i}",
            gender=1 + i % 2,
            ethnicity=1 + i % 5,
            c_score=50 + i,
        )
        for i in range(count)
    ]


# Keep the tests focused on team size, gender and ethnicity.
SETTINGS = AllocationSettings(use_workload=False, commitment_mode="ignore")


class RunAllocationTest(TestCase):

    def test_feasible_cohort_produces_an_allocation(self):
        run = run_allocation(make_students(8), SETTINGS)

        self.assertTrue(run.succeeded)
        self.assertIsNone(run.error)
        self.assertIsNotNone(run.allocation)

    def test_every_student_is_allocated_exactly_once(self):
        students = make_students(9)
        run = run_allocation(students, SETTINGS)

        emails = [s["email"] for team in run.allocation.values() for s in team]
        self.assertEqual(sorted(emails), sorted(u.email for u in students))

    def test_returned_allocation_satisfies_hard_conditions(self):
        run = run_allocation(make_students(13), SETTINGS)

        self.assertTrue(run.evaluation.is_valid)

    def test_evaluation_uses_the_policies_from_the_settings(self):
        run = run_allocation(make_students(8), SETTINGS)
        names = {r.policy_name for r in run.evaluation.results}

        self.assertEqual(len(run.evaluation.results), len(SETTINGS.to_policies()))
        self.assertIn("Team size", names)

    def test_impossible_team_sizes_give_an_error_and_no_allocation(self):
        run = run_allocation(make_students(7), SETTINGS)     # 7 can't make teams of 4-5

        self.assertFalse(run.succeeded)
        self.assertIsNotNone(run.error)
        self.assertIsNone(run.allocation)
        self.assertIsNone(run.evaluation)

    def test_team_name_exhaustion_is_returned_as_an_allocation_error(self):
        with (
            patch(
                "allocations.services.allocation_runner.allocate_students",
                return_value=SimpleNamespace(teams=[()]),
            ),
            patch(
                "allocations.services.allocation_runner.teams_to_allocation",
                side_effect=AllocationError("No unique team names remain."),
            ),
        ):
            run = run_allocation([], SETTINGS)

        self.assertFalse(run.succeeded)
        self.assertEqual(run.error, "No unique team names remain.")
        self.assertIsNone(run.allocation)

    def test_warnings_are_a_list(self):
        run = run_allocation(make_students(8), SETTINGS)
        self.assertIsInstance(run.warnings, list)

    def test_default_settings_work_when_a_c_score_is_missing(self):
        students = make_students(8)
        students[0].c_score = None
        students[0].save()

        run = run_allocation(students, AllocationSettings(commitment_mode="ignore", use_workload=False))

        self.assertTrue(run.succeeded)