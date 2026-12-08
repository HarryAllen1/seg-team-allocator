from decimal import Decimal
from types import SimpleNamespace

from django import forms
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from allocations.forms import MAX_UPLOAD_BYTES, MultipleFileField, _check_csv_upload
from allocations.models import User
from allocations.services.cohort_store import save_students
from allocations.tests.helpers import create_user
from allocations.views.cohort_upload import REPORT_SESSION_KEY

PASSWORD = 'Allocation123'
GOOD_FILE = (
    b'first_name,last_name,email,gender,ethnicity,c-score,programme\n'
    b'Ann,Lee,ann@x.ac.uk,1,4,70,Maths\n'
    b'Bob,Ng,bob@x.ac.uk,2,1,55,CS\n'
)
BAD_FILE = (
    b'first_name,last_name,email,gender,ethnicity,c-score\nAnn,Lee,ann@x.ac.uk,9,4,170\nBob,Ng,ann@x.ac.uk,2,1,55\n'
)


class MultipleFileFieldTests(SimpleTestCase):
    """The upload form's file fields are optional, so the required case is tested on the field directly."""

    def test_a_required_field_rejects_no_files(self):
        field = MultipleFileField(required=True)
        for data in ([], None, [None, '']):
            with self.subTest(data=data), self.assertRaises(forms.ValidationError) as error:
                field.clean(data)
            self.assertEqual(error.exception.code, 'required')

    def test_a_required_field_cleans_to_the_list_of_files(self):
        upload = SimpleUploadedFile('cohort.csv', GOOD_FILE)
        self.assertEqual(MultipleFileField(required=True).clean([upload]), [upload])


class UploadCohortViewTests(TestCase):
    """Tests for uploading a cohort CSV file, which creates and updates students (users)."""
    def test_rejects_file_over_size_limit(self):
        upload = SimpleUploadedFile(
            'big.csv',
            b'a' * (MAX_UPLOAD_BYTES + 1),
            content_type='text/csv',
        )
        with self.assertRaisesMessage(forms.ValidationError, 'larger than 2 MB'):
            _check_csv_upload(upload)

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
        self.assertContains(self.upload(GOOD_FILE), 'programme were accepted but are not stored')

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


REGISTRATIONS = (
    b'first_name,last_name,email,gender,ethnicity\n'
    b'Ann,Lee,ann@x.ac.uk,1,4\n'
    b'Bob,Ng,bob@x.ac.uk,2,1\n'
    b'Cat,Ody,cat@x.ac.uk,3,0\n'
)
MARKS = b'name,email,c-score\nAnn Lee,ann@x.ac.uk,70\nBob Ng,BOB@x.ac.uk,55\nZed Zee,zed@x.ac.uk,90\n'


class UploadWithMarksFileTests(TestCase):
    """Tests for uploading a registrations file together with a separate marks file."""

    def setUp(self):
        User.objects.create_superuser(
            'johndoe', password=PASSWORD, first_name='John', last_name='Doe', email='john@x.ac.uk'
        )
        self.url = reverse('upload_cohort')
        self.client.login(username='johndoe', password=PASSWORD)

    def upload(self, registrations=REGISTRATIONS, marks=MARKS, marks_name='marks.csv'):
        data = {'file': SimpleUploadedFile('registrations.csv', registrations)}
        if marks is not None:
            data['marks_file'] = SimpleUploadedFile(marks_name, marks)
        return self.client.post(self.url, data, follow=True)

    def test_form_shows_both_file_inputs(self):
        response = self.client.get(self.url)
        self.assertContains(response, 'Registrations CSV file')
        self.assertContains(response, 'Marks CSV file')

    def test_scores_come_from_the_marks_file_and_students_from_the_registrations(self):
        response = self.upload()
        self.assertContains(response, 'Imported 3 students: 3 new, 0 updated.')
        self.assertEqual(User.objects.get(email='ann@x.ac.uk').c_score, Decimal(70))
        self.assertEqual(User.objects.get(email='bob@x.ac.uk').c_score, Decimal(55))
        self.assertEqual((User.objects.get(email='ann@x.ac.uk').gender, User.objects.get(email='ann@x.ac.uk').ethnicity), (1, 4))

    def test_registered_student_without_a_mark_is_imported_and_listed(self):
        response = self.upload()
        cat = User.objects.get(email='cat@x.ac.uk')
        self.assertIsNone(cat.c_score)
        self.assertContains(response, 'Registered students without a c-score (1)')
        self.assertContains(response, 'Cat Ody')
        self.assertContains(response, '1 registered student(s) have no c-score')

    def test_mark_without_a_registration_is_listed_and_creates_nobody(self):
        response = self.upload()
        self.assertContains(response, 'Marks that were not used (1)')
        self.assertContains(response, 'zed@x.ac.uk')
        self.assertFalse(User.objects.filter(email='zed@x.ac.uk').exists())

    def test_the_lists_are_shown_once(self):
        self.upload()
        again = self.client.get(self.url)
        self.assertNotContains(again, 'Registered students without a c-score')

    def test_no_lists_when_every_student_matches(self):
        response = self.upload(marks=b'name,email,c-score\nAnn Lee,ann@x.ac.uk,70\nBob Ng,bob@x.ac.uk,55\nCat Ody,cat@x.ac.uk,60\n')
        self.assertContains(response, 'Imported 3 students')
        self.assertNotContains(response, 'without a c-score')
        self.assertNotContains(response, 'Marks that were not used')

    def test_no_missing_column_warning_when_a_marks_file_is_given(self):
        self.assertNotContains(self.upload(), 'No &#x27;c-score&#x27; column')

    def test_invalid_marks_file_imports_nothing(self):
        before = User.objects.count()
        response = self.upload(marks=b'name,email,c-score\nAnn Lee,ann@x.ac.uk,170\n')
        self.assertContains(response, 'Nothing was imported.')
        self.assertContains(response, 'Marks file: 1 problem')
        self.assertContains(response, 'outside the allowed range')
        self.assertEqual(User.objects.count(), before)

    def test_invalid_registrations_file_imports_nothing_even_with_good_marks(self):
        before = User.objects.count()
        response = self.upload(registrations=b'first_name,last_name,email\nAnn,Lee,not-an-email\n')
        self.assertContains(response, 'Registrations file: 1 problem')
        self.assertEqual(User.objects.count(), before)

    def test_problems_in_both_files_are_shown_together(self):
        response = self.upload(
            registrations=b'first_name,last_name,email\nAnn,Lee,not-an-email\n',
            marks=b'name,email,c-score\nAnn Lee,ann@x.ac.uk,abc\n',
        )
        self.assertContains(response, 'Registrations file: 1 problem')
        self.assertContains(response, 'Marks file: 1 problem')

    def test_marks_file_must_be_a_csv(self):
        response = self.upload(marks_name='marks.xlsx')
        self.assertContains(response, '.csv extension')
        self.assertEqual(User.objects.filter(email='ann@x.ac.uk').count(), 0)

    def test_uploading_registrations_alone_keeps_scores_saved_earlier(self):
        self.upload()
        self.upload(marks=None)
        self.assertEqual(User.objects.get(email='ann@x.ac.uk').c_score, Decimal(70))

    def test_a_corrected_marks_file_fills_in_the_missing_score(self):
        self.upload()
        fixed = MARKS + b'Cat Ody,cat@x.ac.uk,66\n'
        response = self.upload(marks=fixed)
        self.assertContains(response, 'Imported 3 students: 0 new, 3 updated.')
        self.assertEqual(User.objects.get(email='cat@x.ac.uk').c_score, Decimal(66))
        self.assertNotContains(response, 'without a c-score')
        
    def test_refuses_to_save_invalid_result(self):
        users_before = User.objects.count()
        invalid = SimpleNamespace(is_valid=False)

        with self.assertRaisesMessage(ValueError, 'failed validation'):
            save_students(invalid)

        self.assertEqual(User.objects.count(), users_before)
        
class MarksOnlyUploadTests(TestCase):
    """Tests for uploading only a marks file, which sets the c-score of students already in the system."""

    def setUp(self):
        User.objects.create_superuser(
            'johndoe', password=PASSWORD, first_name='John', last_name='Doe', email='john@x.ac.uk'
        )
        User.objects.create_user('ann', first_name='Ann', last_name='Lee', email='ann@x.ac.uk')
        User.objects.create_user('bob', first_name='Bob', last_name='Ng', email='bob@x.ac.uk')
        self.url = reverse('upload_cohort')
        self.client.login(username='johndoe', password=PASSWORD)

    def upload_marks(self, marks):
        data = {'marks_file': SimpleUploadedFile('marks.csv', marks)}
        return self.client.post(self.url, data, follow=True)

    def test_marks_for_existing_students_update_their_scores_and_leave_no_report(self):
        response = self.upload_marks(b'name,email,c-score\nAnn Lee,ann@x.ac.uk,70\nBob Ng,bob@x.ac.uk,55\n')
        self.assertContains(response, 'Updated the c-score of 2 students.')
        self.assertEqual(User.objects.get(email='ann@x.ac.uk').c_score, Decimal(70))
        self.assertNotContains(response, 'Marks that were not used')
        self.assertNotContains(response, 'Rows that were skipped')
        self.assertNotIn(REPORT_SESSION_KEY, self.client.session)

    def test_marks_file_warnings_are_shown_for_a_marks_only_upload(self):
        response = self.upload_marks(
            b'name,email,c-score,programme\n'
            b'Ann Lee,ann@x.ac.uk,70,Maths\n'
        )
        self.assertContains(response, 'Updated the c-score of 1 student.')
        self.assertContains(response, 'These marks file columns were ignored: programme.')