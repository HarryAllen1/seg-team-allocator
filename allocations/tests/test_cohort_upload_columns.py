
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from allocations.models import User

PASSWORD = 'Allocation123'


WITH_ATTRIBUTES = (
    b'first_name,last_name,email,schedule,ambition\n'
    b'Ann,Lee,ann@x.ac.uk,1: Yes,1: Exceed workload\n'
    b'Bob,Ng,bob@x.ac.uk,2: No,3: Reduce workload\n'
    b'Cat,Ody,cat@x.ac.uk,1: Yes,0\n'
)


class ScheduleAndAmbitionUploadTests(TestCase):
    """The schedule and ambition columns are stored as the student's committed and workload fields."""

    def setUp(self):
        User.objects.create_superuser(
            'johndoe', password=PASSWORD, first_name='John', last_name='Doe', email='j@x.ac.uk'
        )
        self.url = reverse('upload_cohort')
        self.client.login(username='johndoe', password=PASSWORD)

    def upload(self, content):
        return self.client.post(self.url, {'file': SimpleUploadedFile('cohort.csv', content)}, follow=True)

    def student(self, email):
        return User.objects.get(email=email)

    def test_new_students_get_their_committed_and_workload_values(self):
        response = self.upload(WITH_ATTRIBUTES)
        self.assertContains(response, 'Imported 3 students: 3 new, 0 updated.')
        self.assertNotContains(response, 'accepted but are not stored')
        ann, bob = self.student('ann@x.ac.uk'), self.student('bob@x.ac.uk')
        self.assertEqual((ann.committed, ann.workload), (True, User.Workload.EXCEED))
        self.assertEqual((bob.committed, bob.workload), (False, User.Workload.REDUCED))
        self.assertEqual(self.student('cat@x.ac.uk').workload, User.Workload.NOT_PROVIDED)

    def test_students_without_the_columns_get_the_model_defaults(self):
        self.upload(b'first_name,last_name,email\nAnn,Lee,ann@x.ac.uk\n')
        ann = self.student('ann@x.ac.uk')
        self.assertEqual((ann.committed, ann.workload), (True, User.Workload.NOT_PROVIDED))

    def test_existing_students_are_updated(self):
        self.upload(WITH_ATTRIBUTES)
        response = self.upload(
            b'first_name,last_name,email,schedule,ambition\n'
            b'Ann,Lee,ann@x.ac.uk,2: No,2: Meet workload\n'
        )
        self.assertContains(response, '0 new, 1 updated')
        ann = self.student('ann@x.ac.uk')
        self.assertEqual((ann.committed, ann.workload), (False, User.Workload.MEET))

    def test_a_file_that_does_not_give_the_answers_keeps_the_saved_ones(self):
        self.upload(WITH_ATTRIBUTES)
        self.upload(b'first_name,last_name,email\nBob,Ng,bob@x.ac.uk\n')
        self.upload(b'first_name,last_name,email,schedule,ambition\nBob,Ng,bob@x.ac.uk,,\n')
        bob = self.student('bob@x.ac.uk')
        self.assertEqual((bob.committed, bob.workload), (False, User.Workload.REDUCED))

    def test_an_unknown_code_rejects_the_whole_file(self):
        before = User.objects.count()
        response = self.upload(
            b'first_name,last_name,email,schedule,ambition\n'
            b'Ann,Lee,ann@x.ac.uk,1: Yes,2: Meet workload\n'
            b'Bob,Ng,bob@x.ac.uk,5: Perhaps,2: Meet workload\n'
        )
        self.assertContains(response, 'Nothing was imported.')
        self.assertContains(response, 'not a valid schedule code')
        self.assertEqual(User.objects.count(), before)

    def test_a_skipped_staff_row_keeps_its_own_answers(self):
        boss = User.objects.create_superuser(
            'boss', first_name='Bo', last_name='Ss', email='bob@x.ac.uk', password=PASSWORD
        )
        self.upload(WITH_ATTRIBUTES)
        boss.refresh_from_db()
        self.assertEqual((boss.committed, boss.workload), (True, User.Workload.NOT_PROVIDED))
