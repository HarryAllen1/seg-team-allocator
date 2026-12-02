from django.test import TestCase

from allocations.forms import StudentRegistrationForm
from allocations.models import User


class StudentRegistrationFormTestCase(TestCase):
    def setUp(self):
        self.data = {
            'username': 'student',
            'first_name': 'Sam',
            'last_name': 'Student',
            'email': 'sam@example.org',
            'password1': 'Sufficiently-strong-password-123',
            'password2': 'Sufficiently-strong-password-123',
        }

    def test_form_only_exposes_student_account_fields(self):
        form = StudentRegistrationForm()
        self.assertEqual(
            set(form.fields),
            {'username', 'first_name', 'last_name', 'email', 'password1', 'password2'},
        )

    def test_valid_form_creates_a_non_staff_non_superuser(self):
        self.data['email'] = 'SAM@Example.ORG'
        form = StudentRegistrationForm(self.data)
        self.assertTrue(form.is_valid(), form.errors)

        user = form.save()

        self.assertEqual(user.email, 'sam@example.org')
        self.assertTrue(user.check_password(self.data['password1']))
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)

    def test_form_rejects_duplicate_email(self):
        User.objects.create_user(
            'existing', password='Existing-password-123', first_name='Existing',
            last_name='Student', email='sam@example.org',
        )

        form = StudentRegistrationForm(self.data)

        self.assertFalse(form.is_valid())
        self.assertIn('email', form.errors)

    def test_form_rejects_duplicate_email_with_different_case(self):
        User.objects.create_user(
            'existing', password='Existing-password-123', first_name='Existing',
            last_name='Student', email='sam@example.org',
        )
        self.data['email'] = 'SAM@EXAMPLE.ORG'

        form = StudentRegistrationForm(self.data)

        self.assertFalse(form.is_valid())
        self.assertIn('email', form.errors)
