"""Tests of the views in allocations/views/session_views.py."""

from django.test import TestCase
from django.urls import reverse

from allocations.forms import LogInForm
from allocations.models import Team, User
from allocations.tests.helpers import (
    PASSWORD,
    create_superuser,
    create_user,
    log_in_url_for,
    logged_in_user_id,
)


class HomeViewTestCase(TestCase):
    """Tests of the home page."""

    def setUp(self):
        self.url = reverse('home')

    def test_home_url(self):
        self.assertEqual(self.url, '/')

    def test_get_home(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'home.html')

    def test_home_links_to_log_in(self):
        response = self.client.get(self.url)
        self.assertContains(response, f'href="{reverse("log_in")}"')

    def test_home_links_to_registration(self):
        response = self.client.get(self.url)
        self.assertContains(response, f'href="{reverse("register")}"')

    def test_home_redirects_logged_in_user_to_dashboard(self):
        self.client.force_login(create_user())
        response = self.client.get(self.url)
        self.assertRedirects(response, reverse('dashboard'))


class LogInViewTestCase(TestCase):
    """Tests of the log in view."""

    def setUp(self):
        self.url = reverse('log_in')
        self.user = create_user()
        self.data = {'username': 'johndoe', 'password': PASSWORD}

    def test_log_in_url(self):
        self.assertEqual(self.url, '/log_in/')

    def test_get_log_in(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'log_in.html')
        self.assertIsInstance(response.context['form'], LogInForm)
        self.assertFalse(response.context['form'].is_bound)

    def test_successful_log_in(self):
        response = self.client.post(self.url, self.data)
        self.assertRedirects(response, reverse('dashboard'))
        self.assertEqual(logged_in_user_id(self.client), self.user.id)

    def test_successful_log_in_of_superuser(self):
        superuser = create_user('janedoe', 'Jane', 'Doe', is_superuser=True)
        self.data['username'] = 'janedoe'
        response = self.client.post(self.url, self.data)
        self.assertRedirects(response, reverse('dashboard'))
        self.assertEqual(logged_in_user_id(self.client), superuser.id)

    def test_log_in_with_wrong_password(self):
        self.data['password'] = 'WrongPassword123'
        response = self.client.post(self.url, self.data)
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'log_in.html')
        self.assertTrue(response.context['form'].errors)
        self.assertIsNone(logged_in_user_id(self.client))

    def test_log_in_with_unknown_username(self):
        self.data['username'] = 'nobody'
        response = self.client.post(self.url, self.data)
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(logged_in_user_id(self.client))

    def test_log_in_with_blank_fields(self):
        response = self.client.post(self.url, {'username': '', 'password': ''})
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(logged_in_user_id(self.client))

    def test_inactive_user_cannot_log_in(self):
        self.user.is_active = False
        self.user.save()
        response = self.client.post(self.url, self.data)
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(logged_in_user_id(self.client))

    def test_unsuccessful_log_in_shows_an_error(self):
        self.data['password'] = 'WrongPassword123'
        response = self.client.post(self.url, self.data)
        self.assertContains(response, 'alert-danger')

    def test_unsuccessful_log_in_keeps_username_but_not_password(self):
        self.data['password'] = 'WrongPassword123'
        response = self.client.post(self.url, self.data)
        self.assertContains(response, 'value="johndoe"')
        self.assertNotContains(response, 'WrongPassword123')

    def test_get_log_in_redirects_logged_in_user_to_dashboard(self):
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertRedirects(response, reverse('dashboard'))

    def test_post_log_in_redirects_logged_in_user_to_dashboard(self):
        self.client.force_login(self.user)
        response = self.client.post(self.url, self.data)
        self.assertRedirects(response, reverse('dashboard'))


class LogOutViewTestCase(TestCase):
    """Tests of the log out view."""

    def setUp(self):
        self.url = reverse('log_out')
        self.user = create_user()

    def test_log_out_url(self):
        self.assertEqual(self.url, '/log_out/')

    def test_log_out(self):
        self.client.force_login(self.user)
        response = self.client.post(self.url)
        self.assertRedirects(response, reverse('home'))
        self.assertIsNone(logged_in_user_id(self.client))

    def test_logged_out_user_can_no_longer_see_dashboard(self):
        self.client.force_login(self.user)
        self.client.post(self.url)
        response = self.client.get(reverse('dashboard'))
        self.assertEqual(response.status_code, 302)

    def test_log_out_does_not_accept_get(self):
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 405)
        self.assertEqual(logged_in_user_id(self.client), self.user.id)

    def test_log_out_when_not_logged_in(self):
        response = self.client.post(self.url)
        self.assertRedirects(response, reverse('home'))


class DashboardViewTestCase(TestCase):
    """Tests of the dashboard."""

    def setUp(self):
        self.url = reverse('dashboard')
        self.user = create_user()

    def test_dashboard_url(self):
        self.assertEqual(self.url, '/dashboard/')

    def test_dashboard_requires_log_in(self):
        response = self.client.get(self.url)
        self.assertRedirects(response, log_in_url_for(self.url))

    def test_get_dashboard(self):
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'dashboard.html')

    def test_dashboard_greets_user(self):
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertContains(response, 'Welcome, John')
        self.assertContains(response, 'johndoe')

    def test_dashboard_hides_admin_tools_from_student(self):
        self.client.force_login(self.user)
        response = self.client.get(self.url)

        self.assertNotContains(response, reverse('upload_cohort'))
        self.assertNotContains(response, reverse('export_allocation'))
    def test_dashboard_button_and_menu_are_both_called_import_cohort(self):
        self.client.force_login(create_superuser())
        response = self.client.get(self.url)
        # Once in the menu bar and once as the dashboard button.
        self.assertContains(response, '>Import cohort</a>', count=2)
        self.assertNotContains(response, 'Upload cohort')

    def test_import_cohort_page_is_titled_import_cohort(self):
        self.client.force_login(create_superuser())
        response = self.client.get(reverse('upload_cohort'))
        self.assertContains(response, '<h1 class="h3 mb-3">Import cohort</h1>', html=True)
        self.assertNotContains(response, 'Upload cohort')


class DashboardStatisticsTestCase(TestCase):
    """Tests of the statistics shown on the dashboard."""

    def setUp(self):
        self.url = reverse('dashboard')
        # johndoe allocates students to teams, so he is staff, not a student.
        self.user = create_user()
        self.user.is_staff = True
        self.user.save()
        self.client.force_login(self.user)

    def stat(self, name):
        """Return one of the statistics passed to the dashboard template."""
        return self.client.get(self.url).context[name]

    def give_c_score(self, user, score):
        user.c_score = score
        user.save()

    def test_counts_students(self):
        create_user(username='alice')
        create_user(username='bob')
        self.assertEqual(self.stat('student_count'), 2)

    def test_superuser_is_not_counted_as_a_student(self):
        create_superuser()
        self.assertEqual(self.stat('student_count'), 0)

    def test_staff_user_is_not_counted_as_a_student(self):
        staff = create_user(username='staff')
        staff.is_staff = True
        staff.save()
        self.assertEqual(self.stat('student_count'), 0)

    def test_average_c_score(self):
        alice = create_user(username='alice')
        bob = create_user(username='bob')
        self.give_c_score(alice, 60)
        self.give_c_score(bob, 80)
        self.assertEqual(self.stat('average_c_score'), 70)

    def test_average_c_score_ignores_students_without_one(self):
        alice = create_user(username='alice')
        self.give_c_score(alice, 60)
        self.assertEqual(self.stat('average_c_score'), 60)

    def test_average_c_score_is_none_when_nobody_has_one(self):
        self.assertIsNone(self.stat('average_c_score'))

    def test_counts_students_missing_a_c_score(self):
        alice = create_user(username='alice')
        create_user(username='bob')
        self.give_c_score(alice, 60)
        # Only bob has no c-score.
        self.assertEqual(self.stat('missing_c_score'), 1)

    def test_missing_c_score_card_is_a_warning_only_when_a_student_has_none(self):
        self.assertNotContains(self.client.get(self.url), 'bg-warning-subtle')
        create_user(username='alice')
        self.assertContains(self.client.get(self.url), 'bg-warning-subtle')

    def test_counts_teams(self):
        Team.objects.create(name='Team A')
        Team.objects.create(name='Team B')
        self.assertEqual(self.stat('team_count'), 2)

    def create_student(self, username, **details):
        """Create a student with extra details, such as gender."""
        student = create_user(username=username)
        for name, value in details.items():
            setattr(student, name, value)
        student.save()
        return student

    def test_counts_students_by_gender(self):
        self.create_student('alice', gender=User.Gender.WOMAN)
        self.create_student('anna', gender=User.Gender.WOMAN)
        self.create_student('bob', gender=User.Gender.MAN)
        # Staff and superusers are not students, so they are not counted.
        self.create_student('staff', gender=User.Gender.WOMAN, is_staff=True)
        self.create_student('admin', gender=User.Gender.MAN, is_superuser=True)
        self.assertEqual(
            dict(self.stat('gender_counts')),
            {'Not provided': 0, 'Woman': 2, 'Man': 1, 'Other/Non-binary': 0},
        )

    def test_counts_students_by_ethnicity(self):
        self.create_student('alice', ethnicity=User.Ethnicity.ASIAN)
        self.create_student('anna', ethnicity=User.Ethnicity.ASIAN)
        self.create_student('bob', ethnicity=User.Ethnicity.WHITE)
        # Staff and superusers are not students, so they are not counted.
        self.create_student('staff', ethnicity=User.Ethnicity.ASIAN, is_staff=True)
        self.create_student('admin', ethnicity=User.Ethnicity.WHITE, is_superuser=True)
        self.assertEqual(
            dict(self.stat('ethnicity_counts')),
            {
                'Not provided': 0,
                'Asian, or Asian British': 2,
                'Black, Black British, Caribbean, or African': 0,
                'Mixed, or multiple ethnic groups': 0,
                'White': 1,
                'Other ethnic group (e.g. Arab)': 0,
            },
        )

    def test_dashboard_shows_the_student_count(self):
        alice = create_user(username='alice')
        # With a c-score, alice is not counted in the "Missing C-score" card, so only the
        # "Students" card shows a 1.
        self.give_c_score(alice, 60)
        response = self.client.get(self.url)
        self.assertContains(response, '<p class="display-6 mb-0">1</p>', html=True, count=1)


class StudentDashboardTestCase(TestCase):
    """Tests of the dashboard a student sees: their own team, not the statistics."""

    def setUp(self):
        self.url = reverse('dashboard')
        self.student = create_user('alice', 'Alice', 'Chen')
        self.client.force_login(self.student)

    def test_student_without_team_is_told_so(self):
        response = self.client.get(self.url)
        self.assertContains(response, 'Not allocated yet')
        self.assertContains(response, "You haven't been allocated to a team yet.")

    def test_student_sees_team_name_and_members_with_emails(self):
        ben = create_user('ben', 'Ben', 'Brown')
        team = Team.objects.create(name='Team 3')
        team.members.set([self.student, ben])
        response = self.client.get(self.url)
        self.assertContains(response, 'Team 3')
        self.assertContains(response, 'Ben Brown')
        self.assertContains(response, 'href="mailto:ben@example.org"')

    def test_student_is_marked_as_you_in_the_member_list(self):
        team = Team.objects.create(name='Team 3')
        team.members.add(self.student)
        self.assertContains(self.client.get(self.url), '(you)')

    def test_student_does_not_see_another_team(self):
        chloe = create_user('chloe', 'Chloe', 'Evans')
        Team.objects.create(name='Team 9').members.add(chloe)
        Team.objects.create(name='Team 3').members.add(self.student)
        response = self.client.get(self.url)
        self.assertNotContains(response, 'Team 9')
        self.assertNotContains(response, 'chloe@example.org')

    def test_student_does_not_see_cohort_statistics(self):
        response = self.client.get(self.url)
        for text in ('Average C-score', 'Missing C-score', 'Gender', 'Ethnicity'):
            self.assertNotContains(response, text)

    def test_superuser_sees_statistics_and_no_team_card(self):
        self.client.force_login(create_superuser())
        response = self.client.get(self.url)
        self.assertContains(response, 'Average C-score')
        self.assertNotContains(response, 'Your team')
