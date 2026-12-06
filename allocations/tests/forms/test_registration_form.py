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

    def test_form_only_exposes_student_fields(self):
        form = StudentRegistrationForm()
        self.assertEqual(
            set(form.fields),
            {'username', 'first_name', 'last_name', 'email', 'password1', 'password2',
             'gender', 'ethnicity', 'committed', 'workload'},
        )

    def test_profile_fields_can_be_left_out(self):
        user = StudentRegistrationForm(self.data).save()
        self.assertEqual(user.gender, User.Gender.NOT_PROVIDED)
        self.assertEqual(user.ethnicity, User.Ethnicity.NOT_PROVIDED)
        self.assertEqual(user.workload, User.Workload.NOT_PROVIDED)

    def test_save_stores_profile_fields(self):
        data = dict(self.data, gender='3', ethnicity='5', workload='1', committed='on')
        user = StudentRegistrationForm(data).save()
        self.assertEqual(user.gender, User.Gender.OTHER_NON_BINARY)
        self.assertEqual(user.ethnicity, User.Ethnicity.OTHER)
        self.assertEqual(user.workload, User.Workload.REDUCED)
        self.assertTrue(user.committed)

    def test_committed_is_ticked_by_default(self):
        self.assertTrue(StudentRegistrationForm()['committed'].value())

    def test_committed_explains_what_it_means(self):
        help_text = StudentRegistrationForm()['committed'].help_text
        self.assertIn('committed to the project', help_text)

    def test_form_rejects_invalid_choices(self):
        for field_name in ['gender', 'ethnicity', 'workload']:
            with self.subTest(field=field_name):
                form = StudentRegistrationForm(dict(self.data, **{field_name: '99'}))
                self.assertFalse(form.is_valid())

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
