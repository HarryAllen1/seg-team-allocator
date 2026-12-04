from django.test import TestCase
from django.urls import reverse

from allocations.forms import StudentRegistrationForm
from allocations.models import User
from allocations.tests.helpers import create_user, logged_in_user_id


class RegistrationViewTestCase(TestCase):
    def setUp(self):
        self.url = reverse('register')
        self.data = {
            'username': 'student',
            'first_name': 'Sam',
            'last_name': 'Student',
            'email': 'sam@example.org',
            'password1': 'Sufficiently-strong-password-123',
            'password2': 'Sufficiently-strong-password-123',
        }

    def test_registration_url(self):
        self.assertEqual(self.url, '/register/')

    def test_get_registration_form(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'register.html')
        self.assertIsInstance(response.context['form'], StudentRegistrationForm)

    def test_successful_registration_creates_and_logs_in_student(self):
        self.data['is_superuser'] = 'on'
        self.data['is_staff'] = 'on'
        response = self.client.post(self.url, self.data)

        user = User.objects.get(username='student')
        self.assertRedirects(response, reverse('dashboard'))
        self.assertEqual(logged_in_user_id(self.client), user.id)
        self.assertEqual(
            (user.first_name, user.last_name, user.email),
            ('Sam', 'Student', 'sam@example.org'),
        )
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)

    def test_registration_stores_the_profile_fields(self):
        self.data.update(gender='1', ethnicity='2', workload='3', committed='on')
        self.client.post(self.url, self.data)
        student = User.objects.get(username='student')
        self.assertEqual(student.gender, User.Gender.WOMAN)
        self.assertEqual(student.ethnicity, User.Ethnicity.BLACK)
        self.assertEqual(student.workload, User.Workload.EXCEED)
        self.assertTrue(student.committed)

    def test_student_cannot_set_their_own_c_score(self):
        self.data['c_score'] = '95'
        self.client.post(self.url, self.data)
        self.assertIsNone(User.objects.get(username='student').c_score)

    def test_newly_registered_student_can_update_own_profile(self):
        self.client.post(self.url, self.data)
        student = User.objects.get(username='student')
        other_user = create_user('other', 'Other', 'Student')
        updated_profile = {
            'username': 'updated-student',
            'first_name': 'Updated',
            'last_name': 'Student',
            'email': 'updated@example.org',
        }

        response = self.client.post(reverse('profile'), updated_profile, follow=True)

        self.assertRedirects(response, reverse('dashboard'))
        self.assertEqual(logged_in_user_id(self.client), student.id)
        student.refresh_from_db()
        other_user.refresh_from_db()
        self.assertEqual(
            (student.username, student.first_name, student.last_name, student.email),
            ('updated-student', 'Updated', 'Student', 'updated@example.org'),
        )
        self.assertEqual(
            (other_user.username, other_user.first_name, other_user.last_name, other_user.email),
            ('other', 'Other', 'Student', 'other@example.org'),
        )

    def test_newly_registered_student_cannot_access_other_users_or_admin_pages(self):
        other_user = create_user('other', 'Other', 'Student')
        self.client.post(self.url, self.data)
        restricted_urls = [
            reverse('user_list'),
            reverse('user_create'),
            reverse('user_detail', args=[other_user.id]),
            reverse('user_update', args=[other_user.id]),
            reverse('user_delete', args=[other_user.id]),
            reverse('upload_cohort'),
            reverse('export_allocation'),
        ]

        for url in restricted_urls:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 403)
                self.assertNotContains(response, other_user.email, status_code=403)

    def test_registration_rejects_password_mismatch_without_creating_user(self):
        self.data['password2'] = 'another-password'

        response = self.client.post(self.url, self.data)

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['form'].errors)
        self.assertFalse(User.objects.filter(username='student').exists())

    def test_registration_rejects_duplicate_email_without_creating_user(self):
        User.objects.create_user(
            'existing', password='Existing-password-123', first_name='Existing',
            last_name='Student', email='sam@example.org',
        )

        response = self.client.post(self.url, self.data)

        self.assertEqual(response.status_code, 200)
        self.assertIn('email', response.context['form'].errors)
        self.assertFalse(User.objects.filter(username='student').exists())

    def test_registration_rejects_duplicate_email_with_different_case(self):
        User.objects.create_user(
            'existing', password='Existing-password-123', first_name='Existing',
            last_name='Student', email='sam@example.org',
        )
        self.data['email'] = 'SAM@EXAMPLE.ORG'

        response = self.client.post(self.url, self.data)

        self.assertEqual(response.status_code, 200)
        self.assertIn('email', response.context['form'].errors)
        self.assertFalse(User.objects.filter(username='student').exists())

    def test_authenticated_user_cannot_register_another_account(self):
        current_user = create_user()
        self.client.force_login(current_user)

        response = self.client.get(self.url)

        self.assertRedirects(response, reverse('dashboard'))
        self.assertEqual(User.objects.count(), 1)
