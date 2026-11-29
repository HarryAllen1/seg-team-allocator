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

    def test_authenticated_user_cannot_register_another_account(self):
        current_user = create_user()
        self.client.force_login(current_user)

        response = self.client.get(self.url)

        self.assertRedirects(response, reverse('dashboard'))
        self.assertEqual(User.objects.count(), 1)
