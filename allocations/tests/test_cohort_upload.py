from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from allocations.models import User
from allocations.tests.helpers import create_user

PASSWORD = 'Allocation123'
GOOD_FILE = (
    b'first_name,last_name,email,gender,ethnicity,c-score,programme\n'
    b'Ann,Lee,ann@x.ac.uk,1,4,70,Maths\n'
    b'Bob,Ng,bob@x.ac.uk,2,1,55,CS\n'
)
BAD_FILE = (
    b'first_name,last_name,email,gender,ethnicity,c-score\nAnn,Lee,ann@x.ac.uk,9,4,170\nBob,Ng,ann@x.ac.uk,2,1,55\n'
)


class UploadCohortViewTests(TestCase):
    """Tests for uploading a cohort CSV file, which creates and updates students (users)."""

    def setUp(self):
        self.user = User.objects.create_user(
            'johndoe', password=PASSWORD, first_name='John', last_name='Doe', email='john@x.ac.uk'
        )
        self.user.is_staff = True
        self.user.is_superuser = True
        self.user.save()
        self.url = reverse('upload_cohort')
        self.client.login(username='johndoe', password=PASSWORD)

    def upload(self, content, name='cohort.csv', marks=None, marks_name='marks.csv'):
        data = {'file': SimpleUploadedFile(name, content)}
        if marks is not None:
            data['marks_file'] = SimpleUploadedFile(marks_name, marks)
        return self.client.post(self.url, data, follow=True)

    def test_requires_log_in(self):
        self.client.logout()
        response = self.client.get(self.url)
        self.assertRedirects(response, f'{reverse("log_in")}?next={self.url}', fetch_redirect_response=False)

    def test_get_shows_upload_form(self):
        self.assertContains(self.client.get(self.url), 'Upload and validate')

    def test_normal_user_cannot_upload_or_modify_other_users(self):
        student = create_user('student')
        self.client.force_login(student)
        before = User.objects.count()

        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.upload(GOOD_FILE).status_code, 403)
        self.assertEqual(User.objects.count(), before)

    def test_valid_file_creates_students(self):
        response = self.upload(GOOD_FILE)
        self.assertContains(response, 'Imported 2 students: 2 new, 0 updated.')
        ann = User.objects.get(email='ann@x.ac.uk')
        self.assertEqual((ann.first_name, ann.gender, ann.ethnicity, ann.c_score), ('Ann', 1, 4, Decimal(70)))
        self.assertEqual(ann.username, 'ann@x.ac.uk')
        self.assertFalse(ann.has_usable_password())
        self.assertFalse(ann.is_staff)
        self.assertEqual(User.objects.get(email='bob@x.ac.uk').c_score, Decimal(55))

    def test_unstored_extra_columns_are_reported(self):
        self.assertContains(self.upload(GOOD_FILE), 'programme were accepted but are not stored yet')

    def test_existing_student_is_updated_not_duplicated(self):
        User.objects.create_user('ann', first_name='Old', last_name='Name', email='ann@x.ac.uk')
        User.objects.filter(username='ann').update(email='Ann@X.ac.uk')  # old data, not lower-cased
        response = self.upload(GOOD_FILE)
        self.assertContains(response, '1 new, 1 updated')
        self.assertEqual(User.objects.filter(email__iexact='ann@x.ac.uk').count(), 1)
        ann = User.objects.get(username='ann')
        self.assertEqual((ann.first_name, ann.email, ann.c_score), ('Ann', 'ann@x.ac.uk', Decimal(70)))

    def test_new_students_are_stored_with_lower_case_emails(self):
        self.upload(b'first_name,last_name,email\nAnn,Lee,Ann@X.ac.uk\n')
        self.assertEqual(User.objects.get(username='ann@x.ac.uk').email, 'ann@x.ac.uk')

    def test_users_missing_from_the_file_are_left_alone(self):
        User.objects.create_user('zed', first_name='Zed', last_name='Z', email='zed@x.ac.uk')
        self.upload(GOOD_FILE)
        self.assertTrue(User.objects.filter(username='zed').exists())

    def test_staff_email_in_file_is_skipped_with_a_warning_and_the_rest_is_imported(self):
        # Make another superuser whose email appears in the file (Bob's row, which is row 3).
        User.objects.create_superuser('boss', first_name='Bo', last_name='Ss', email='bob@x.ac.uk', password=PASSWORD)
        response = self.upload(GOOD_FILE)
        self.assertContains(response, 'Imported 1 student: 1 new, 0 updated.')
        self.assertContains(response, '1 row(s) were skipped')
        self.assertContains(response, 'Rows that were skipped (1)')
        self.assertContains(response, '<td>3</td><td>bob@x.ac.uk</td><td>Belongs to a staff account')
        self.assertTrue(User.objects.filter(email='ann@x.ac.uk').exists())
        boss = User.objects.get(username='boss')
        self.assertEqual((boss.first_name, boss.gender, boss.c_score, boss.is_superuser), ('Bo', 0, None, True))

    def test_staff_account_without_superuser_rights_is_skipped_too(self):
        staff = User.objects.create_user('staffer', first_name='Sam', last_name='Staff', email='bob@x.ac.uk')
        staff.is_staff = True
        staff.save()
        response = self.upload(GOOD_FILE)
        self.assertContains(response, 'Rows that were skipped (1)')
        self.assertEqual(User.objects.get(username='staffer').first_name, 'Sam')
        self.assertTrue(User.objects.filter(email='ann@x.ac.uk').exists())

    def test_staff_email_is_matched_ignoring_case(self):
        User.objects.create_superuser('boss', first_name='Bo', last_name='Ss', email='bob@x.ac.uk', password=PASSWORD)
        User.objects.filter(username='boss').update(email='BOB@X.ac.uk')  # old data, not lower-cased
        response = self.upload(GOOD_FILE)
        self.assertContains(response, 'Rows that were skipped (1)')
        self.assertEqual(User.objects.get(username='boss').first_name, 'Bo')

    def test_every_row_skipped_reports_that_nothing_was_imported(self):
        User.objects.create_superuser('ann', first_name='An', last_name='N', email='ann@x.ac.uk', password=PASSWORD)
        User.objects.create_superuser('bob', first_name='Bo', last_name='B', email='bob@x.ac.uk', password=PASSWORD)
        response = self.upload(GOOD_FILE)
        self.assertContains(response, 'No students were imported, because every row was skipped.')
        self.assertContains(response, 'Rows that were skipped (2)')
        self.assertNotContains(response, 'Imported ')

    def test_username_clash_is_skipped_with_a_warning_and_the_rest_is_imported(self):
        User.objects.create_user('ann@x.ac.uk', first_name='Other', last_name='Person', email='other@x.ac.uk')
        response = self.upload(GOOD_FILE)
        self.assertContains(response, 'Imported 1 student: 1 new, 0 updated.')
        self.assertContains(response, 'Already used by another account as its username.')
        self.assertFalse(User.objects.filter(email='ann@x.ac.uk').exists())
        self.assertTrue(User.objects.filter(email='bob@x.ac.uk').exists())

    def test_a_problem_in_the_file_still_rejects_everything_even_with_a_staff_row(self):
        User.objects.create_superuser('boss', first_name='Bo', last_name='Ss', email='bob@x.ac.uk', password=PASSWORD)
        before = User.objects.count()
        response = self.upload(BAD_FILE)
        self.assertContains(response, 'Nothing was imported.')
        self.assertNotContains(response, 'Rows that were skipped')
        self.assertEqual(User.objects.count(), before)

    def test_the_skipped_list_is_shown_once(self):
        User.objects.create_superuser('boss', first_name='Bo', last_name='Ss', email='bob@x.ac.uk', password=PASSWORD)
        self.upload(GOOD_FILE)
        self.assertNotContains(self.client.get(self.url), 'Rows that were skipped')

    def test_invalid_file_imports_nothing_and_lists_problems(self):
        before = User.objects.count()
        response = self.upload(BAD_FILE)
        self.assertContains(response, 'Nothing was imported.')
        self.assertContains(response, 'Duplicate email')
        self.assertContains(response, 'not a valid gender code')
        self.assertEqual(User.objects.count(), before)

    def test_file_without_csv_extension_is_rejected(self):
        response = self.upload(GOOD_FILE, name='cohort.xlsx')
        self.assertContains(response, '.csv extension')
        self.assertEqual(User.objects.count(), 1)

    def test_warnings_are_shown_after_a_successful_import(self):
        response = self.upload(b'first_name,last_name,email\nAnn,Lee,ann@x.ac.uk\n')
        self.assertContains(response, 'Imported 1 student: 1 new, 0 updated.')
        self.assertContains(response, 'No &#x27;gender&#x27; column')
        self.assertContains(response, 'alert-warning')
