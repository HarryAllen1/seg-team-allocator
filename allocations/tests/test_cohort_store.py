from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from django.test import TestCase

from allocations.models import Project, User
from allocations.services.cohort_store import (
    STAFF_ACCOUNT_REASON,
    USERNAME_IN_USE_REASON,
    add_to_project,
    save_marks,
    save_students,
)
from allocations.services.csv_import import parse_cohort_csv

FILE = (
    b'first_name,last_name,email,gender,ethnicity,c-score\n'
    b'Ann,Lee,ann@x.ac.uk,1,4,70\n'
    b'Bob,Ng,bob@x.ac.uk,2,1,55\n'
    b'Cat,Ody,cat@x.ac.uk,3,0,60\n'
)


class SaveStudentsTests(TestCase):
    def save(self, raw=FILE):
        return save_students(parse_cohort_csv(raw))

    def test_counts_created_and_updated(self):
        User.objects.create_user('ann', first_name='Old', last_name='Name', email='ann@x.ac.uk')
        saved = self.save()
        self.assertEqual((saved.created, saved.updated, saved.skipped), (2, 1, []))

    def test_staff_rows_are_skipped_and_the_other_rows_are_saved(self):
        User.objects.create_superuser('boss', first_name='Bo', last_name='Ss', email='bob@x.ac.uk', password='x')
        saved = self.save()
        self.assertEqual((saved.created, saved.updated), (2, 0))
        skipped = [(s.row_number, s.email, s.reason) for s in saved.skipped]
        self.assertEqual(skipped, [(3, 'bob@x.ac.uk', STAFF_ACCOUNT_REASON)])
        self.assertEqual(saved.skipped_emails, {'bob@x.ac.uk'})
        self.assertEqual(User.objects.get(username='boss').first_name, 'Bo')
        self.assertEqual(User.objects.get(email='cat@x.ac.uk').c_score, Decimal(60))

    def test_username_clash_rows_are_skipped_with_their_own_reason(self):
        User.objects.create_user('cat@x.ac.uk', first_name='Other', last_name='Person', email='other@x.ac.uk')
        saved = self.save()
        self.assertEqual([(s.email, s.reason) for s in saved.skipped], [('cat@x.ac.uk', USERNAME_IN_USE_REASON)])
        self.assertEqual((saved.created, saved.updated), (2, 0))

    def test_every_row_skipped_saves_nothing(self):
        for name in ('ann', 'bob', 'cat'):
            User.objects.create_superuser(name, first_name=name, last_name='X', email=f'{name}@x.ac.uk', password='x')
        before = User.objects.count()
        saved = self.save()
        self.assertEqual((saved.created, saved.updated, len(saved.skipped)), (0, 0, 3))
        self.assertEqual(User.objects.count(), before)

    def test_an_invalid_result_is_refused(self):
        with self.assertRaises(ValueError):
            save_students(parse_cohort_csv(b'first_name,last_name,email\nAnn,Lee,not-an-email\n'))

    def test_lookups_in_several_batches_find_every_existing_account(self):
        User.objects.create_user('ann', first_name='Old', last_name='Name', email='ann@x.ac.uk')
        User.objects.create_superuser('boss', first_name='Bo', last_name='Ss', email='bob@x.ac.uk', password='x')
        User.objects.create_user('cat@x.ac.uk', first_name='Other', last_name='Person', email='other@x.ac.uk')
        with patch('allocations.services.cohort_store.LOOKUP_BATCH_SIZE', 1):
            saved = self.save()
        self.assertEqual((saved.created, saved.updated), (0, 1))
        self.assertEqual([s.email for s in saved.skipped], ['bob@x.ac.uk', 'cat@x.ac.uk'])

    def test_a_very_long_file_does_not_hit_the_database_variable_limit(self):
        rows = '\n'.join(f'F{i},L{i},s{i}@x.ac.uk' for i in range(40000))
        saved = save_students(parse_cohort_csv(f'first_name,last_name,email\n{rows}\n'.encode()))
        self.assertEqual((saved.created, saved.updated), (40000, 0))


class SaveMarksTests(TestCase):
    def test_an_invalid_marks_result_is_refused(self):
        before = list(User.objects.values_list('pk', 'c_score'))

        with self.assertRaisesMessage(ValueError, 'Refusing to save marks that failed validation.'):
            save_marks(SimpleNamespace(is_valid=False))

        self.assertEqual(list(User.objects.values_list('pk', 'c_score')), before)


class SavedEmailsAndProjectTests(TestCase):
    def setUp(self):
        owner = User.objects.create_user('owner', first_name='Ow', last_name='Ner', email='owner@x.ac.uk')
        self.project = Project.objects.create(name='P', created_by=owner)

    def test_saved_emails_list_created_and_updated_students_but_not_skipped_ones(self):
        User.objects.create_user('ann', first_name='Old', last_name='Name', email='ann@x.ac.uk')
        User.objects.create_superuser('boss', first_name='Bo', last_name='Ss', email='bob@x.ac.uk', password='x')
        saved = save_students(parse_cohort_csv(FILE))
        self.assertEqual(sorted(saved.emails), ['ann@x.ac.uk', 'cat@x.ac.uk'])

    def test_students_are_added_once_and_the_new_ones_are_counted(self):
        save_students(parse_cohort_csv(FILE))
        emails = ['ann@x.ac.uk', 'bob@x.ac.uk']
        self.assertEqual(add_to_project(self.project, emails), 2)
        self.assertEqual(add_to_project(self.project, emails + ['cat@x.ac.uk']), 1)
        self.assertEqual(add_to_project(self.project, emails), 0)
        self.assertEqual(self.project.members.count(), 3)

    def test_staff_unknown_and_differently_cased_emails(self):
        save_students(parse_cohort_csv(FILE))
        User.objects.create_superuser('boss', first_name='Bo', last_name='Ss', email='boss@x.ac.uk', password='x')
        User.objects.filter(email='cat@x.ac.uk').update(email='Cat@X.ac.uk')  # a legacy mixed-case email
        added = add_to_project(self.project, ['boss@x.ac.uk', 'nobody@x.ac.uk', 'cat@x.ac.uk'])
        self.assertEqual(added, 1)
        self.assertEqual(list(self.project.members.values_list('username', flat=True)), ['cat@x.ac.uk'])

    def test_a_list_longer_than_one_batch_is_added_without_a_database_error(self):
        rows = ''.join(f'S{n},Student,s{n}@x.ac.uk\n' for n in range(1200))
        saved = save_students(parse_cohort_csv(('first_name,last_name,email\n' + rows).encode()))
        self.assertEqual(add_to_project(self.project, saved.emails), 1200)
        self.assertEqual(add_to_project(self.project, saved.emails), 0)
        self.assertEqual(self.project.members.count(), 1200)

    def test_nothing_to_add(self):
        self.assertEqual(add_to_project(self.project, []), 0)