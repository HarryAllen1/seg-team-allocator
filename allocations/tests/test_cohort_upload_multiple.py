from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from allocations.models import User

PASSWORD = 'Allocation123'


class MultipleFilesUploadTests(TestCase):
    """Each upload field accepts more than one file, and the files are combined into one cohort."""

    def setUp(self):
        User.objects.create_superuser(
            'johndoe', password=PASSWORD, first_name='John', last_name='Doe', email='j@x.ac.uk'
        )
        self.url = reverse('upload_cohort')
        self.client.login(username='johndoe', password=PASSWORD)

    def post(self, registrations, marks=()):
        data = {'file': [SimpleUploadedFile(name, content) for name, content in registrations]}
        if marks:
            data['marks_file'] = [SimpleUploadedFile(name, content) for name, content in marks]
        return self.client.post(self.url, data, follow=True)

    def test_the_form_lets_the_user_choose_several_files(self):
        response = self.client.get(self.url)
        self.assertContains(response, 'name="file"')
        self.assertContains(response, 'multiple', count=2)  # one on each file input

    def test_several_registration_files_are_imported_together(self):
        response = self.post([
            ('a.csv', b'first_name,last_name,email\nAnn,Lee,ann@x.ac.uk\nBob,Ng,bob@x.ac.uk\n'),
            ('b.csv', b'first_name,last_name,email\nCat,Ody,cat@x.ac.uk\n'),
        ])
        self.assertContains(response, 'Imported 3 students: 3 new, 0 updated.')
        self.assertEqual(User.objects.filter(email__endswith='@x.ac.uk').exclude(username='johndoe').count(), 3)

    def test_several_marks_files_each_give_their_students_a_score(self):
        response = self.post(
            [('r.csv', b'first_name,last_name,email\nAnn,Lee,ann@x.ac.uk\nBob,Ng,bob@x.ac.uk\n')],
            [
                ('m1.csv', b'name,email,c-score\nAnn Lee,ann@x.ac.uk,70\n'),
                ('m2.csv', b'name,email,c-score\nBob Ng,bob@x.ac.uk,55\n'),
            ],
        )
        self.assertContains(response, 'Imported 2 students: 2 new, 0 updated.')
        self.assertEqual(User.objects.get(email='ann@x.ac.uk').c_score, Decimal(70))
        self.assertEqual(User.objects.get(email='bob@x.ac.uk').c_score, Decimal(55))
        self.assertNotContains(response, 'Registered students without a c-score')

    def test_a_student_in_two_registration_files_rejects_everything(self):
        before = User.objects.count()
        response = self.post([
            ('a.csv', b'first_name,last_name,email\nAnn,Lee,ann@x.ac.uk\n'),
            ('b.csv', b'first_name,last_name,email\nBob,Ng,bob@x.ac.uk\nAnn,Lee,ANN@x.ac.uk\n'),
        ])
        self.assertContains(response, 'Nothing was imported.')
        self.assertContains(response, 'Registrations file (b.csv): 1 problem')
        self.assertNotContains(response, 'Registrations file (a.csv): 1 problem')
        self.assertContains(response, "first used in &#x27;a.csv&#x27;, row 2")
        self.assertEqual(User.objects.count(), before)

    def test_a_student_in_two_marks_files_rejects_everything(self):
        before = User.objects.count()
        response = self.post(
            [('r.csv', b'first_name,last_name,email\nAnn,Lee,ann@x.ac.uk\n')],
            [
                ('m1.csv', b'name,email,c-score\nAnn Lee,ann@x.ac.uk,70\n'),
                ('m2.csv', b'name,email,c-score\nAnn Lee,ann@x.ac.uk,71\n'),
            ],
        )
        self.assertContains(response, 'Nothing was imported.')
        self.assertContains(response, 'Marks file (m2.csv): 1 problem')
        self.assertEqual(User.objects.count(), before)

    def test_one_invalid_file_among_several_rejects_all_of_them_with_its_own_row_numbers(self):
        before = User.objects.count()
        response = self.post([
            ('a.csv', b'first_name,last_name,email\nAnn,Lee,ann@x.ac.uk\n'),
            ('b.csv', b'first_name,last_name,email\nBob,Ng,bob@x.ac.uk\nCat,Ody,not-an-email\n'),
        ])
        self.assertContains(response, 'Registrations file (b.csv): 1 problem')
        self.assertContains(response, '<td>3</td>')
        self.assertEqual(User.objects.count(), before)

    def test_the_lists_after_an_import_say_which_file_each_row_is_in(self):
        User.objects.create_superuser('boss', first_name='Bo', last_name='Ss', email='cat@x.ac.uk', password=PASSWORD)
        response = self.post(
            [
                ('a.csv', b'first_name,last_name,email\nAnn,Lee,ann@x.ac.uk\n'),
                ('b.csv', b'first_name,last_name,email\nBob,Ng,bob@x.ac.uk\nCat,Ody,cat@x.ac.uk\n'),
            ],
            [('m.csv', b'name,email,c-score\nAnn Lee,ann@x.ac.uk,70\nZed Zee,zed@x.ac.uk,90\n')],
        )
        self.assertContains(response, '<td>b.csv</td><td>3</td><td>cat@x.ac.uk</td>')  # skipped (staff)
        self.assertContains(response, '<td>b.csv</td><td>2</td><td>Bob Ng</td>')  # imported without a mark
        self.assertContains(response, '<td>m.csv</td><td>3</td><td>Zed Zee</td>')  # a mark that was not used

    def test_a_file_that_is_not_a_csv_is_named_in_the_error(self):
        response = self.post([
            ('a.csv', b'first_name,last_name,email\nAnn,Lee,ann@x.ac.uk\n'),
            ('b.xlsx', b'not a csv'),
        ])
        self.assertContains(response, 'b.xlsx')
        self.assertContains(response, '.csv extension')
        self.assertFalse(User.objects.filter(email='ann@x.ac.uk').exists())

    def test_choosing_no_registration_file_is_still_an_error(self):
        response = self.client.post(self.url, {}, follow=True)
        self.assertContains(response, 'This field is required')
