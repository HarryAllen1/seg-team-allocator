from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase

from allocations.models import User


def create_test_user():
    return User.objects.create_user(
        username='johndoe',
        first_name='John',
        last_name='Doe',
        email='johndoe@example.org',
        password='Allocation123',
    )


class UserFieldsTestCase(TestCase):
    def test_c_score_must_be_between_zero_and_one_hundred(self):
        user = create_test_user()

        user.c_score = Decimal('-0.01')
        with self.assertRaises(ValidationError):
            user.full_clean()

        user.c_score = Decimal('100.01')
        with self.assertRaises(ValidationError):
            user.full_clean()

    def test_profile_attributes_are_optional(self):
        user = create_test_user()

        user.full_clean()

    def test_gender_accepts_only_defined_codes(self):
        user = create_test_user()

        for gender in range(4):
            user.gender = gender
            user.ethnicity = 0
            user.full_clean()

        user.gender = 4
        user.ethnicity = 0
        with self.assertRaises(ValidationError):
            user.full_clean()

    def test_ethnicity_accepts_only_defined_codes(self):
        user = create_test_user()

        for ethnicity in range(6):
            user.ethnicity = ethnicity
            user.gender = 0
            user.full_clean()

        user.ethnicity = 6
        user.gender = 0
        with self.assertRaises(ValidationError):
            user.full_clean()
