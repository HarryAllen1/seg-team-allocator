from decimal import Decimal
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from allocations.models import Project, ProjectTeam, User
from allocations.tests.helpers import (
    PASSWORD,
    create_staff,
    create_superuser,
    create_user,
    log_in_url_for,
    messages_in,
)

REGISTRATIONS = b'first_name,last_name,email\nAnn,Lee,ann@x.ac.uk\nBob,Ng,bob@x.ac.uk\n'


def upload(name, content):
    return SimpleUploadedFile(name, content)


class ProjectImportTestCase(TestCase):
    def setUp(self):
        self.creator = create_staff()
        self.project = Project.objects.create(name='Research project', created_by=self.creator)
        self.url = reverse('project_import_cohort', args=[self.project.pk])
        self.client.force_login(self.creator)

    def post(self, registrations=REGISTRATIONS, marks=None, project_url=None):
        data = {'file': [upload('registrations.csv', registrations)]}
        if marks is not None:
            data['marks_file'] = [upload('marks.csv', marks)]
        return self.client.post(project_url or self.url, data, follow=True)

    def member_emails(self, project=None):
        return sorted((project or self.project).members.values_list('email', flat=True))


class ProjectImportAccessTests(ProjectImportTestCase):
    def test_the_creator_sees_the_form_with_the_project_name_and_a_way_back(self):
        response = self.client.get(self.url)
        self.assertContains(response, 'Import students into Research project')
        self.assertContains(response, reverse('project_detail', args=[self.project.pk]))
        self.assertContains(response, 'multiple', count=2)

    def test_the_project_page_has_the_import_button_for_its_creator(self):
        response = self.client.get(reverse('project_detail', args=[self.project.pk]))
        self.assertContains(response, f'href="{self.url}"')
        self.assertContains(response, 'Import students')

    def test_someone_who_is_not_logged_in_is_sent_to_the_log_in_page(self):
        self.client.logout()
        self.assertRedirects(self.client.get(self.url), log_in_url_for(self.url))
        self.assertRedirects(self.client.post(self.url, {}), log_in_url_for(self.url))

    def test_a_superuser_who_did_not_create_the_project_may_use_it(self):
        self.client.force_login(create_superuser())
        self.assertEqual(self.client.get(self.url).status_code, 200)

    def test_students_and_other_staff_may_not_use_it(self):
        others = [create_user('student'), create_user('otherstaff')]
        others[1].is_staff = True
        others[1].save()
        before = User.objects.count()
        for other in others:
            with self.subTest(user=other.username):
                self.client.force_login(other)
                self.assertEqual(self.client.get(self.url).status_code, 403)
                self.assertEqual(self.post().status_code, 403)
        self.assertEqual(User.objects.count(), before)
        self.assertEqual(self.project.members.count(), 0)

    def test_an_unknown_project_is_not_found(self):
        self.assertEqual(self.client.get(reverse('project_import_cohort', args=[9999])).status_code, 404)

    def test_the_project_page_does_not_offer_the_button_to_a_member(self):
        member = create_user('member')
        self.project.members.add(member)
        self.client.force_login(member)
        response = self.client.get(reverse('project_detail', args=[self.project.pk]))
        self.assertNotContains(response, self.url)

    def test_the_cohort_page_without_a_project_is_unchanged(self):
        self.client.force_login(create_superuser())
        response = self.client.get(reverse('upload_cohort'))
        self.assertContains(response, 'Import cohort')
        self.assertNotContains(response, 'Import students into')


class ProjectImportBehaviourTests(ProjectImportTestCase):
    def test_new_students_are_created_and_become_members(self):
        response = self.post()
        self.assertRedirects(response, self.url)
        self.assertEqual(self.member_emails(), ['ann@x.ac.uk', 'bob@x.ac.uk'])
        self.assertEqual(User.objects.get(email='ann@x.ac.uk').first_name, 'Ann')
        messages = messages_in(response)
        self.assertIn('Imported 2 students: 2 new, 0 updated.', messages)
        self.assertIn('Added 2 students to Research project.', messages)

    def test_existing_students_are_updated_and_added_when_they_were_not_members(self):
        User.objects.create_user('ann@x.ac.uk', 'ann@x.ac.uk', PASSWORD, first_name='Old', last_name='Name')
        response = self.post()
        self.assertEqual(User.objects.get(email='ann@x.ac.uk').first_name, 'Ann')
        self.assertEqual(User.objects.filter(email='ann@x.ac.uk').count(), 1)
        self.assertEqual(self.member_emails(), ['ann@x.ac.uk', 'bob@x.ac.uk'])
        self.assertIn('Imported 2 students: 1 new, 1 updated.', messages_in(response))

    def test_students_already_in_the_project_are_not_added_twice(self):
        self.post()
        response = self.post()
        self.assertEqual(self.project.members.count(), 2)
        self.assertIn('Added 0 students to Research project. 2 were already in the project.', messages_in(response))

    def test_one_student_already_a_member_is_counted_as_such(self):
        ann = User.objects.create_user('ann@x.ac.uk', 'ann@x.ac.uk', PASSWORD, first_name='Ann', last_name='Lee')
        self.project.members.add(ann)
        response = self.post()
        self.assertIn('Added 1 student to Research project. 1 was already in the project.', messages_in(response))

    def test_marks_files_are_applied_as_in_the_normal_import(self):
        response = self.post(marks=b'name,email,c-score\nAnn Lee,ann@x.ac.uk,70\n')
        self.assertEqual(User.objects.get(email='ann@x.ac.uk').c_score, Decimal(70))
        self.assertIsNone(User.objects.get(email='bob@x.ac.uk').c_score)
        self.assertEqual(self.member_emails(), ['ann@x.ac.uk', 'bob@x.ac.uk'])
        self.assertContains(response, 'Registered students without a c-score')

    def test_students_who_are_not_in_the_files_are_not_added(self):
        create_user('other')
        self.post()
        self.assertEqual(self.member_emails(), ['ann@x.ac.uk', 'bob@x.ac.uk'])

    def test_other_projects_are_not_touched(self):
        other = Project.objects.create(name='Other', created_by=self.creator)
        self.post()
        self.assertEqual(other.members.count(), 0)

    def test_skipped_rows_are_reported_and_not_added(self):
        create_superuser()  # janedoe@example.org
        User.objects.create_user('bob@x.ac.uk', 'someone.else@x.ac.uk', PASSWORD, first_name='Bo', last_name='B')
        response = self.post(
            b'first_name,last_name,email\nJane,Doe,janedoe@example.org\nBob,Ng,bob@x.ac.uk\nAnn,Lee,ann@x.ac.uk\n'
        )
        self.assertEqual(self.member_emails(), ['ann@x.ac.uk'])
        self.assertContains(response, 'Belongs to a staff account')
        self.assertContains(response, 'Already used by another account as its username.')
        self.assertIn('Added 1 student to Research project.', messages_in(response))

    def test_when_every_row_is_skipped_nobody_is_added_and_no_added_message_is_shown(self):
        create_superuser()
        response = self.post(b'first_name,last_name,email\nJane,Doe,janedoe@example.org\n')
        self.assertEqual(self.project.members.count(), 0)
        self.assertIn('No students were imported, because every row was skipped.', messages_in(response))
        self.assertFalse(any(m.startswith('Added') for m in messages_in(response)))

    def test_an_invalid_file_imports_nothing_and_adds_nobody(self):
        before = User.objects.count()
        response = self.post(b'first_name,last_name,email\nAnn,Lee,ann@x.ac.uk\nBob,Ng,not-an-email\n')
        self.assertContains(response, 'Nothing was imported.')
        self.assertEqual(User.objects.count(), before)
        self.assertEqual(self.project.members.count(), 0)

    def test_the_page_after_an_import_offers_another_upload(self):
        response = self.post()
        self.assertContains(response, 'Import students into Research project')

    def test_the_form_warns_when_the_project_already_has_teams(self):
        self.assertNotContains(self.client.get(self.url), 'already has teams')
        ProjectTeam.objects.create(project=self.project, name='Team 1')
        self.assertContains(self.client.get(self.url), 'already has teams')

    def test_students_are_saved_and_added_together_or_not_at_all(self):
        before = User.objects.count()
        with (
            patch('allocations.views.cohort_upload.add_to_project', side_effect=RuntimeError('boom')),
            self.assertRaises(RuntimeError),
        ):
            self.post()
        self.assertEqual(User.objects.count(), before)
        self.assertEqual(self.project.members.count(), 0)