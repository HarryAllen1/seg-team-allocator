from django.test import TestCase
from django.urls import reverse

from allocations.models import Project
from allocations.tests.helpers import create_user, log_in_url_for


class ProjectListViewTestCase(TestCase):
    def setUp(self):
        self.url = reverse('project_list')
        self.user = create_user()

    def test_project_page_requires_login(self):
        response = self.client.get(self.url)

        self.assertRedirects(response, log_in_url_for(self.url))

    def test_signed_in_user_can_view_projects(self):
        self.client.force_login(self.user)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'projects/project_list.html')
        self.assertContains(response, 'No projects yet.')

    def test_signed_in_user_can_create_a_project(self):
        self.client.force_login(self.user)

        response = self.client.post(self.url, {'name': 'Research project'})

        project = Project.objects.get()
        self.assertRedirects(
            response,
            reverse('project_detail', args=[project.id]),
        )
        self.assertEqual(project.name, 'Research project')
        self.assertEqual(project.created_by, self.user)

    def test_project_list_links_to_each_project(self):
        project = Project.objects.create(name='Research project', created_by=self.user)
        self.client.force_login(self.user)

        response = self.client.get(self.url)

        self.assertContains(
            response,
            f'href="{reverse("project_detail", args=[project.id])}">Research project</a>',
        )

    def test_blank_project_name_is_rejected(self):
        self.client.force_login(self.user)

        response = self.client.post(self.url, {'name': ''})

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Project.objects.exists())
        self.assertContains(response, 'This field is required.')


class ProjectDetailViewTestCase(TestCase):
    def setUp(self):
        self.creator = create_user('creator')
        self.member = create_user('member')
        self.project = Project.objects.create(
            name='Research project',
            created_by=self.creator,
        )
        self.url = reverse('project_detail', args=[self.project.id])

    def test_project_detail_requires_login(self):
        response = self.client.get(self.url)

        self.assertRedirects(response, log_in_url_for(self.url))

    def test_added_user_can_see_their_membership(self):
        self.project.members.add(self.member)
        self.client.force_login(self.member)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'You are a member')
        self.assertContains(response, self.member.username)
        self.assertNotContains(response, 'Update project')
        self.assertNotContains(response, 'Update members')
        self.assertNotContains(response, 'Delete project')

    def test_project_creator_can_update_project_name(self):
        self.client.force_login(self.creator)

        response = self.client.post(
            reverse('project_update', args=[self.project.id]),
            {'name': 'Updated project'},
        )

        self.assertRedirects(response, self.url)
        self.project.refresh_from_db()
        self.assertEqual(self.project.name, 'Updated project')

    def test_project_creator_can_assign_users(self):
        existing_member = create_user('existingmember')
        self.project.members.add(existing_member)
        self.client.force_login(self.creator)

        response = self.client.post(
            reverse('project_update_members', args=[self.project.id]),
            {'members': [self.member.id]},
        )

        self.assertRedirects(response, self.url)
        self.assertQuerySetEqual(
            self.project.members.order_by('username'),
            [existing_member, self.member],
        )

    def test_add_users_form_only_offers_users_not_already_added(self):
        self.project.members.add(self.member)
        self.client.force_login(self.creator)

        response = self.client.get(self.url)

        choices = response.context['members_form'].fields['members'].queryset
        self.assertNotIn(self.member, choices)
        self.assertIn(self.creator, choices)

    def test_added_user_cannot_be_added_again_by_submitting_form(self):
        self.project.members.add(self.member)
        self.client.force_login(self.creator)

        response = self.client.post(
            reverse('project_update_members', args=[self.project.id]),
            {'members': [self.member.id]},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.project.members.count(), 1)
        self.assertContains(response, 'Select a valid choice')

    def test_project_creator_can_remove_a_member(self):
        self.project.members.add(self.member)
        self.client.force_login(self.creator)

        response = self.client.post(
            reverse(
                'project_remove_member',
                args=[self.project.id, self.member.id],
            ),
        )

        self.assertRedirects(response, self.url)
        self.assertFalse(self.project.members.filter(pk=self.member.pk).exists())

    def test_project_creator_can_remove_themselves(self):
        self.project.members.add(self.creator)
        self.client.force_login(self.creator)

        response = self.client.post(
            reverse(
                'project_remove_member',
                args=[self.project.id, self.creator.id],
            ),
        )

        self.assertRedirects(response, self.url)
        self.assertFalse(self.project.members.filter(pk=self.creator.pk).exists())

    def test_non_creator_cannot_remove_a_member(self):
        self.project.members.add(self.member)
        self.client.force_login(self.member)

        response = self.client.post(
            reverse(
                'project_remove_member',
                args=[self.project.id, self.member.id],
            ),
        )

        self.assertEqual(response.status_code, 403)
        self.assertTrue(self.project.members.filter(pk=self.member.pk).exists())

    def test_project_creator_can_delete_project(self):
        self.client.force_login(self.creator)

        response = self.client.post(reverse('project_delete', args=[self.project.id]))

        self.assertRedirects(response, reverse('project_list'))
        self.assertFalse(Project.objects.filter(pk=self.project.id).exists())

    def test_non_creator_cannot_modify_project_name(self):
        self.client.force_login(self.member)

        response = self.client.post(
            reverse('project_update', args=[self.project.id]),
            {'name': 'Unauthorized update'},
        )

        self.assertEqual(response.status_code, 403)
        self.project.refresh_from_db()
        self.assertEqual(self.project.name, 'Research project')

    def test_non_creator_cannot_assign_users(self):
        self.client.force_login(self.member)

        response = self.client.post(
            reverse('project_update_members', args=[self.project.id]),
            {'members': [self.member.id]},
        )

        self.assertEqual(response.status_code, 403)
        self.assertFalse(self.project.members.exists())

    def test_non_creator_cannot_delete_project(self):
        self.client.force_login(self.member)

        response = self.client.post(reverse('project_delete', args=[self.project.id]))

        self.assertEqual(response.status_code, 403)
        self.assertTrue(Project.objects.filter(pk=self.project.id).exists())

    def test_project_detail_returns_not_found_for_unknown_project(self):
        self.client.force_login(self.member)

        response = self.client.get(reverse('project_detail', args=[9999]))

        self.assertEqual(response.status_code, 404)
