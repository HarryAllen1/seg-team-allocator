"""Tests of the user detail view in allocations/views/user_management_views.py."""

from django.test import TestCase
from django.urls import reverse

from allocations.models import ProjectTeam
from allocations.tests.helpers import (
    create_superuser,
    create_user,
)
from allocations.tests.team_helpers import create_project, create_project_team
from allocations.tests.views.superuser_view_tests import SuperuserOnlyViewTests


class UserDetailViewTestCase(SuperuserOnlyViewTests, TestCase):
    """Tests of the page showing the details of one user."""

    def setUp(self):
        self.superuser = create_superuser()
        self.user = create_user()
        self.url = reverse('user_detail', args=[self.user.id])
        self.client.force_login(self.superuser)

    def test_user_detail_url(self):
        self.assertEqual(self.url, f'/users/{self.user.id}/')

    def test_get_user_detail(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'user_detail.html')
        self.assertEqual(response.context['shown_user'], self.user)

    def test_page_shows_all_details(self):
        response = self.client.get(self.url)
        self.assertContains(response, '<dd>johndoe</dd>')
        self.assertContains(response, '<dd>John</dd>')
        self.assertContains(response, '<dd>Doe</dd>')
        self.assertContains(response, '<dd>johndoe@example.org</dd>')
        self.assertContains(response, '<dd>No</dd>')

    def test_page_shows_the_team_in_each_project(self):
        for name, team_name in [('Coding lab', 'Team Alpha'), ('Web app', 'Team Beta')]:
            project = create_project(self.superuser, name)
            project.members.add(self.user)
            ProjectTeam.objects.create(project=project, name=team_name).members.add(self.user)
        response = self.client.get(self.url)
        for text in ['Coding lab', 'Team Alpha', 'Web app', 'Team Beta']:
            self.assertContains(response, text)
        self.assertContains(response, 'Change team', count=2)

    def test_team_that_breaks_a_rule_is_red_and_says_why(self):
        project = create_project(self.superuser)
        project.members.add(self.user)
        ProjectTeam.objects.create(project=project, name='alpha').members.add(self.user)
        response = self.client.get(self.url)
        self.assertContains(response, 'bg-danger bg-opacity-10')
        self.assertContains(response, 'Breaks a hard rule')
        self.assertContains(response, 'alpha has 1 students, needs 4 to 5.')

    def test_team_that_follows_the_rules_is_green(self):
        team = create_project_team(create_project(self.superuser), 'alpha', 4)
        member = team.members.first()
        team.project.members.add(member)
        response = self.client.get(reverse('user_detail', args=[member.id]))
        self.assertContains(response, 'bg-success bg-opacity-10')
        self.assertNotContains(response, 'bg-danger bg-opacity-10')

    def test_team_actions_are_for_the_project_in_their_row(self):
        project = create_project(self.superuser)
        project.members.add(self.user)
        response = self.client.get(self.url)
        for name in ['user_move', 'user_auto_assign']:
            self.assertContains(response, f'{reverse(name, args=[self.user.id])}?project={project.id}')

    def test_page_says_when_there_are_no_projects(self):
        self.assertContains(self.client.get(self.url), 'Not in any project.')

    def test_page_shows_superuser_status(self):
        response = self.client.get(reverse('user_detail', args=[self.superuser.id]))
        self.assertContains(response, '<dd>Yes</dd>')

    def test_page_shows_profile_choice_labels(self):
        self.user.ethnicity = self.user.Ethnicity.ASIAN
        self.user.gender = self.user.Gender.WOMAN
        self.user.save()

        response = self.client.get(self.url)

        self.assertContains(response, '<dd>Asian, or Asian British</dd>')
        self.assertContains(response, '<dd>Woman</dd>')
        self.assertNotContains(response, '<dd>1</dd>')

    def test_page_does_not_show_password(self):
        response = self.client.get(self.url)
        self.assertNotContains(response, self.user.password)

    def test_page_links_to_update_delete_and_list(self):
        response = self.client.get(self.url)
        self.assertContains(response, reverse('user_update', args=[self.user.id]))
        self.assertContains(response, reverse('user_delete', args=[self.user.id]))
        self.assertContains(response, reverse('user_list'))

    def test_page_heading_shows_full_name_and_username(self):
        response = self.client.get(self.url)
        self.assertContains(
            response,
            '<h1 class="h3 mb-3">John Doe <small class="text-body-secondary">johndoe</small></h1>',
            html=True,
        )

    def test_page_has_a_button_back_to_the_list(self):
        response = self.client.get(self.url)
        self.assertContains(
            response,
            f'<a href="{reverse("user_list")}" class="btn btn-outline-light btn-sm mb-3">&larr; Back</a>',
            html=True,
        )

    def test_page_groups_details_into_cards(self):
        response = self.client.get(self.url)
        for heading in ['Account', 'Profile', 'Allocation']:
            with self.subTest(heading=heading):
                self.assertContains(response, f'<h2 class="h6 text-body-secondary">{heading}</h2>', html=True)

    def test_unknown_user_gives_404(self):
        response = self.client.get(reverse('user_detail', args=[9999]))
        self.assertEqual(response.status_code, 404)
