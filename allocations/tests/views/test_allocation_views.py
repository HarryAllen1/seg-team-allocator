from django.test import TestCase
from django.urls import reverse

from allocations.services.project_rules import default_rule_config
from allocations.tests.helpers import create_staff, create_superuser, create_user
from allocations.tests.team_helpers import (
    create_project,
    create_project_team,
    make_one_woman,
)
from allocations.tests.views.superuser_view_tests import SuperuserOnlyViewTests


class AllocationsAccessTestCase(SuperuserOnlyViewTests, TestCase):
    """Students may not see the allocations page."""

    def setUp(self):
        self.url = reverse('allocations')
        self.user = create_user('student')
        self.superuser = create_superuser()

    def test_url(self):
        self.assertEqual(self.url, '/allocations/')

    def test_page_uses_the_allocations_template(self):
        self.client.force_login(self.superuser)
        self.assertTemplateUsed(self.client.get(self.url), 'allocations.html')


class AllocationsPageTestCase(TestCase):
    """The team cards, and their colours."""

    def setUp(self):
        self.url = reverse('allocations')
        self.superuser = create_superuser()
        self.client.force_login(self.superuser)
        self.project = create_project(self.superuser)

    def create_team(self, name, size):
        return create_project_team(self.project, name, size)

    def create_team_with_lone_woman(self, name):
        return make_one_woman(self.create_team(name, 4))

    def test_warnings_box_covers_teams_on_every_page(self):
        for number in range(1, 10):
            self.create_team(f'team{number}', 4)
        self.create_team('oversized', 6)
        response = self.client.get(self.url)
        self.assertNotIn('oversized', [status.team.name for status in response.context['statuses']])
        self.assertContains(response, 'Warnings (1)')
        self.assertContains(response, 'oversized has 6 students')

    def test_no_warnings_box_when_every_rule_is_met(self):
        self.create_team('alpha', 4)
        self.assertNotContains(self.client.get(self.url), 'Warnings (')

    def test_message_when_there_are_no_projects(self):
        self.project.delete()
        self.assertContains(self.client.get(self.url), 'There are no teams yet.')

    def test_message_when_the_project_has_no_teams(self):
        response = self.client.get(self.url)
        self.assertContains(response, 'This project has no teams yet.')
        self.assertContains(response, reverse('project_detail', args=[self.project.id]))

    def test_only_the_chosen_projects_teams_are_shown(self):
        other = create_project(self.superuser, 'Web app')
        self.create_team('alpha', 4)
        create_project_team(other, 'beta', 4)
        response = self.client.get(self.url, {'project': other.id})
        self.assertEqual([status.team.name for status in response.context['statuses']], ['beta'])

    def test_team_2_comes_before_team_10(self):
        for name in ['Team 2', 'Team 10']:
            self.create_team(name, 4)
        statuses = self.client.get(self.url).context['statuses']
        self.assertEqual([status.team.name for status in statuses], ['Team 2', 'Team 10'])

    def test_there_is_no_new_project_button(self):
        self.assertNotContains(self.client.get(self.url), 'New project')
        self.assertContains(self.client.get(reverse('dashboard')), 'New project')

    def test_each_member_has_a_change_team_button(self):
        member = self.create_team('alpha', 4).members.first()
        url = f'{reverse("user_move", args=[member.id])}?project={self.project.id}&next=/allocations/'
        self.assertContains(self.client.get(self.url), f'href="{url}">Change team</a>')

    def test_only_the_creator_can_remove_members_from_here(self):
        member = self.create_team('alpha', 4).members.first()
        url = reverse('project_remove_member', args=[self.project.id, member.id])
        self.assertContains(self.client.get(self.url), url)
        self.client.force_login(create_staff())
        self.assertNotContains(self.client.get(self.url), url)

    def test_nine_teams_to_a_page(self):
        for number in range(1, 11):
            self.create_team(f'Team {number}', 4)
        statuses = self.client.get(self.url, {'page': 2}).context['statuses']
        self.assertEqual([status.team.name for status in statuses], ['Team 10'])

    def test_team_that_follows_the_rules_is_green(self):
        self.create_team('alpha', 4)
        response = self.client.get(self.url)
        self.assertContains(response, 'card bg-success ', count=1)
        self.assertContains(response, 'Follows all rules')
        self.assertNotContains(response, 'card bg-danger ')

    def test_team_that_is_too_big_is_red_and_says_why(self):
        self.create_team('alpha', 6)
        response = self.client.get(self.url)
        self.assertContains(response, 'card bg-danger ', count=1)
        self.assertContains(response, 'Breaks a hard rule')
        self.assertContains(response, 'alpha has 6 students; teams must have no more than 5.')

    def test_team_that_is_too_small_is_red(self):
        self.create_team('alpha', 3)
        self.assertContains(self.client.get(self.url), 'card bg-danger ', count=1)

    def test_team_that_only_misses_a_soft_rule_is_amber(self):
        self.create_team_with_lone_woman('alpha')
        self.create_team_with_lone_woman('beta')
        response = self.client.get(self.url)
        self.assertContains(response, 'card bg-warning ', count=2)
        self.assertContains(response, 'Soft rule not met')
        self.assertNotContains(response, 'card bg-danger ')

    def test_each_team_has_its_own_colour(self):
        self.create_team('alpha', 4)
        self.create_team('beta', 6)
        response = self.client.get(self.url)
        self.assertContains(response, 'card bg-success ', count=1)
        self.assertContains(response, 'card bg-danger ', count=1)

    def save_team_size(self, smallest, largest):
        """Save rules that check the team size only."""
        rules = default_rule_config()
        rules.update(min_team_size=smallest, max_team_size=largest)
        for rule in rules['rules'].values():
            rule['mode'] = 'ignore'
        self.project.allocation_rules = rules
        self.project.save(update_fields=['allocation_rules'])

    def test_configured_projects_are_checked_against_their_own_rules(self):
        self.save_team_size(2, 2)
        team = self.create_team('alpha', 2)
        self.create_team('beta', 3)

        for url in [self.url, reverse('project_detail', args=[self.project.pk])]:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertContains(response, 'card bg-danger ', count=1)
                self.assertContains(response, 'beta has 3 students; teams must have no more than 2')
                self.assertNotContains(response, 'alpha has 2 students')
                self.assertContains(response, 'card bg-success ', count=1)

        response = self.client.get(reverse('user_detail', args=[team.members.first().pk]))
        self.assertContains(response, 'bg-success bg-opacity-10')

    def test_saving_a_smaller_team_size_turns_the_teams_red(self):
        self.create_team('alpha', 4)
        self.assertContains(self.client.get(self.url), 'card bg-success ', count=1)
        self.save_team_size(1, 2)
        response = self.client.get(self.url)
        self.assertContains(response, 'card bg-danger ', count=1)
        self.assertContains(response, 'alpha has 4 students; teams must have no more than 2')

    def test_ignored_rules_are_not_checked(self):
        for name in ('alpha', 'beta'):
            self.create_team_with_lone_woman(name)
        self.save_team_size(4, 5)
        self.assertNotContains(self.client.get(self.url), 'card bg-warning ')

    def test_team_with_missing_answers_is_grey_and_says_why(self):
        self.create_team('alpha', 4).members.update(ethnicity=0)
        response = self.client.get(self.url)
        self.assertContains(response, 'card bg-secondary ', count=1)
        self.assertContains(response, 'Not fully checked')
        self.assertContains(response, 'so diversity could not be fully checked')
        self.assertNotContains(response, 'Follows all rules')
        
    def test_members_are_links_to_their_user_page(self):
        team = self.create_team('alpha', 4)
        member = team.members.first()
        response = self.client.get(self.url)
        self.assertContains(response, f'<a class="link-body-emphasis" href="{reverse("user_detail", kwargs={"user_id": member.id})}?next=/allocations/">')
        self.assertContains(response, member.get_full_name())


class DashboardAllocationsLinkTestCase(TestCase):
    """The dashboard card that opens the allocations page."""

    def setUp(self):
        self.url = reverse('dashboard')

    def test_superuser_sees_the_view_allocations_link(self):
        self.client.force_login(create_superuser())
        response = self.client.get(self.url)
        self.assertContains(response, 'View allocations')
        self.assertContains(response, f'href="{reverse("allocations")}"')

    def test_student_does_not_see_the_link(self):
        self.client.force_login(create_user('student'))
        response = self.client.get(self.url)
        self.assertNotContains(response, 'View allocations')
        self.assertNotContains(response, f'href="{reverse("allocations")}"')