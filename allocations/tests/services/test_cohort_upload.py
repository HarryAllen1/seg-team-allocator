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
        User.objects.create_user('ann', first_name='Old', last_name='Name', email='Ann@X.ac.uk')
        response = self.upload(GOOD_FILE)
        self.assertContains(response, '1 new, 1 updated')
        self.assertEqual(User.objects.filter(email__iexact='ann@x.ac.uk').count(), 1)
        ann = User.objects.get(username='ann')
        self.assertEqual((ann.first_name, ann.email, ann.c_score), ('Ann', 'ann@x.ac.uk', Decimal(70)))

    def test_users_missing_from_the_file_are_left_alone(self):
        User.objects.create_user('zed', first_name='Zed', last_name='Z', email='zed@x.ac.uk')
        self.upload(GOOD_FILE)
        self.assertTrue(User.objects.filter(username='zed').exists())

    def test_staff_email_in_file_is_an_error_and_nothing_is_saved(self):
        # Make another superuser whose email appears in the file.
        User.objects.create_superuser('boss', first_name='Bo', last_name='Ss', email='bob@x.ac.uk', password=PASSWORD)
        response = self.upload(GOOD_FILE)
        self.assertContains(response, 'belongs to a staff account')
        self.assertFalse(User.objects.filter(email='ann@x.ac.uk').exists())
        self.assertEqual(User.objects.get(username='boss').first_name, 'Bo')

    def test_username_clash_is_an_error(self):
        User.objects.create_user('ann@x.ac.uk', first_name='Other', last_name='Person', email='other@x.ac.uk')
        response = self.upload(GOOD_FILE)
        self.assertContains(response, 'already used by another account')
        self.assertFalse(User.objects.filter(email='ann@x.ac.uk').exists())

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
        self.assertContains(response, 'Marks CSV file (optional)')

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

    def test_marks_file_alone_is_not_enough(self):
        response = self.client.post(self.url, {'marks_file': SimpleUploadedFile('marks.csv', MARKS)})
        self.assertContains(response, 'This field is required')
        self.assertFalse(User.objects.filter(email='ann@x.ac.uk').exists())

    def test_staff_email_in_the_registrations_file_still_blocks_everything(self):
        User.objects.create_superuser('boss', first_name='Bo', last_name='Ss', email='bob@x.ac.uk', password=PASSWORD)
        response = self.upload()
        self.assertContains(response, 'belongs to a staff account')
        self.assertFalse(User.objects.filter(email='ann@x.ac.uk').exists())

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
