from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from allocations.models import User

PASSWORD = 'Allocation123'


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
        ann = User.objects.get(email='ann@x.ac.uk')
        self.assertEqual((ann.gender, ann.ethnicity), (1, 4))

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
        response = self.upload(
            marks=b'name,email,c-score\nAnn Lee,ann@x.ac.uk,70\nBob Ng,bob@x.ac.uk,55\nCat Ody,cat@x.ac.uk,60\n'
        )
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

    def marks_only(self, marks=MARKS):
        return self.client.post(self.url, {'marks_file': SimpleUploadedFile('marks.csv', marks)}, follow=True)

    def test_marks_file_can_be_uploaded_on_its_own(self):
        self.upload(marks=None)  # the students are registered first, without marks
        self.assertIsNone(User.objects.get(email='ann@x.ac.uk').c_score)
        response = self.marks_only()
        self.assertContains(response, 'Updated the c-score of 2 students.')
        self.assertEqual(User.objects.get(email='ann@x.ac.uk').c_score, 70)
        self.assertEqual(User.objects.get(email='bob@x.ac.uk').c_score, 55)
        self.assertIsNone(User.objects.get(email='cat@x.ac.uk').c_score)

    def test_marks_on_their_own_do_not_create_students(self):
        response = self.marks_only()
        self.assertContains(response, 'No c-scores were updated')
        self.assertContains(response, 'zed@x.ac.uk')
        self.assertFalse(User.objects.filter(email__in=['ann@x.ac.uk', 'zed@x.ac.uk']).exists())

    def test_marks_on_their_own_skip_staff_and_list_unknown_students(self):
        self.upload(marks=None)
        User.objects.create_superuser('boss', first_name='Bo', last_name='Ss', email='zed@x.ac.uk', password=PASSWORD)
        response = self.marks_only(MARKS + b'New Kid,new@x.ac.uk,60\n')
        self.assertContains(response, 'Updated the c-score of 2 students.')
        self.assertContains(response, '1 mark(s) were skipped because they belong to a staff account')
        self.assertContains(response, 'new@x.ac.uk')
        self.assertIsNone(User.objects.get(email='zed@x.ac.uk').c_score)

    def test_invalid_marks_on_their_own_change_nothing(self):
        self.upload(marks=None)
        response = self.marks_only(b'name,email,c-score\nAnn Lee,ann@x.ac.uk,500\n')
        self.assertContains(response, 'Nothing was imported')
        self.assertIsNone(User.objects.get(email='ann@x.ac.uk').c_score)

    def test_staff_email_in_the_registrations_file_is_skipped_and_the_rest_is_imported(self):
        User.objects.create_superuser('boss', first_name='Bo', last_name='Ss', email='bob@x.ac.uk', password=PASSWORD)
        response = self.upload()
        self.assertContains(response, 'Imported 2 students: 2 new, 0 updated.')
        self.assertContains(response, 'Rows that were skipped (1)')
        self.assertEqual(User.objects.get(email='ann@x.ac.uk').c_score, Decimal(70))
        self.assertIsNone(User.objects.get(username='boss').c_score)  # Bob's mark was not saved to the staff account

    def test_a_skipped_student_is_not_listed_as_missing_a_mark_or_as_an_unused_mark(self):
        User.objects.create_superuser('boss', first_name='Bo', last_name='Ss', email='cat@x.ac.uk', password=PASSWORD)
        response = self.upload()  # Cat has no mark, and Zed has a mark but no registration
        self.assertNotContains(response, 'Registered students without a c-score')
        self.assertContains(response, 'Marks that were not used (1)')  # Zed only
        self.assertContains(response, 'Rows that were skipped (1)')

    def test_a_staff_email_that_is_only_in_the_marks_file_is_just_an_unused_mark(self):
        User.objects.create_superuser('boss', first_name='Bo', last_name='Ss', email='zed@x.ac.uk', password=PASSWORD)
        response = self.upload()
        self.assertContains(response, 'Marks that were not used (1)')
        self.assertNotContains(response, 'Rows that were skipped')
        self.assertIsNone(User.objects.get(username='boss').c_score)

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