"""Tests of the user list view in allocations/views/user_management_views.py."""

from django.test import TestCase
from django.urls import reverse

from allocations.models import ProjectTeam, User
from allocations.tests.helpers import (
    create_superuser,
    create_user,
)
from allocations.tests.team_helpers import create_project
from allocations.tests.views.superuser_view_tests import SuperuserOnlyViewTests


class UserListViewTestCase(SuperuserOnlyViewTests, TestCase):
    """Tests of the list of users."""

    def setUp(self):
        self.url = reverse('user_list')
        self.superuser = create_superuser()
        self.user = create_user()
        self.client.force_login(self.superuser)

    def create_users(self, count):
        for number in range(count):
            create_user(f'user{number:02}', 'User', f'Number{number:02}')

    def test_user_list_url(self):
        self.assertEqual(self.url, '/users/')

    def test_get_user_list(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'user_list.html')

    def test_list_shows_details_of_users(self):
        response = self.client.get(self.url)
        for user in [self.user, self.superuser]:
            self.assertContains(response, user.username)
            self.assertContains(response, user.get_full_name())
            self.assertContains(response, user.email)

    def test_list_shows_which_users_are_superusers(self):
        response = self.client.get(self.url)
        self.assertContains(response, '<td>Yes</td>', count=1)
        self.assertContains(response, '<td>No</td>', count=1)

    def test_list_links_to_each_user(self):
        response = self.client.get(self.url)
        self.assertContains(response, reverse('user_detail', args=[self.user.id]))
        self.assertContains(response, reverse('user_detail', args=[self.superuser.id]))

    def test_list_links_to_create_user(self):
        response = self.client.get(self.url)
        self.assertContains(response, reverse('user_create'))

    def test_list_is_ordered_by_first_name_then_last_name(self):
        create_user('alicechen', 'Alice', 'Chen')
        create_user('alicesmith', 'Alice', 'Smith')
        response = self.client.get(self.url)
        usernames = [user.username for user in response.context['page']]
        self.assertEqual(usernames, ['alicechen', 'alicesmith', 'janedoe', 'johndoe'])

    def test_list_shows_10_users_per_page(self):
        self.create_users(23)  # 25 users in total
        response = self.client.get(self.url)
        self.assertEqual(len(response.context['page']), 10)
        self.assertContains(response, 'Page 1 of 3')

    def test_last_page_shows_remaining_users(self):
        self.create_users(23)
        response = self.client.get(self.url, {'page': 3})
        self.assertEqual(len(response.context['page']), 5)
        self.assertContains(response, 'Page 3 of 3')

    def test_pages_do_not_overlap(self):
        self.create_users(23)
        first_page = self.client.get(self.url, {'page': 1}).context['page']
        second_page = self.client.get(self.url, {'page': 2}).context['page']
        self.assertFalse(set(first_page) & set(second_page))

    def test_first_page_links_to_next_and_last_pages_only(self):
        self.create_users(23)
        response = self.client.get(self.url)
        self.assertContains(response, 'href="?page=2"')
        self.assertContains(response, 'href="?page=3"')
        self.assertNotContains(response, 'Previous')
        self.assertNotContains(response, 'First')

    def test_middle_page_links_to_all_neighbouring_pages(self):
        self.create_users(23)
        response = self.client.get(self.url, {'page': 2})
        for text in ['First', 'Previous', 'Next', 'Last']:
            self.assertContains(response, text)

    def test_last_page_links_to_first_and_previous_pages_only(self):
        self.create_users(23)
        response = self.client.get(self.url, {'page': 3})
        self.assertContains(response, 'href="?page=1"')
        self.assertContains(response, 'href="?page=2"')
        self.assertNotContains(response, 'Next')
        self.assertNotContains(response, '>Last<')

    def test_single_page_has_no_page_links(self):
        response = self.client.get(self.url)
        self.assertContains(response, 'Page 1 of 1')
        self.assertNotContains(response, '?page=')

    def test_page_number_that_is_too_high_shows_last_page(self):
        self.create_users(23)
        response = self.client.get(self.url, {'page': 99})
        self.assertEqual(response.context['page'].number, 3)

    def test_page_number_that_is_not_a_number_shows_first_page(self):
        self.create_users(23)
        response = self.client.get(self.url, {'page': 'abc'})
        self.assertEqual(response.context['page'].number, 1)

    # Teams

    def add_to_project(self, username):
        """Add a user to the test project, creating the project the first time."""
        if not hasattr(self, 'project'):
            self.project = create_project(self.superuser)
        user = User.objects.get(username=username)
        self.project.members.add(user)
        return user

    def put_in_team(self, username, team_name):
        user = self.add_to_project(username)
        team, _ = ProjectTeam.objects.get_or_create(project=self.project, name=team_name)
        team.members.add(user)

    def usernames_listed(self, **filters):
        response = self.client.get(self.url, filters)
        return [user.username for user in response.context['page']]

    def test_all_users_are_listed_to_begin_with(self):
        self.add_to_project('johndoe')
        self.assertEqual(self.usernames_listed(), ['janedoe', 'johndoe'])

    def test_list_shows_the_projects_of_each_user(self):
        self.add_to_project('johndoe')
        other = create_project(self.superuser, 'Web app')
        other.members.add(self.user)
        response = self.client.get(self.url)
        for name in [self.project.name, 'Web app']:
            self.assertContains(response, f'text-primary-emphasis">{name}</span>', count=1)
        self.assertContains(response, 'None</span>', count=1)

    def test_filter_by_project_shows_only_its_members(self):
        self.add_to_project('johndoe')
        self.assertEqual(self.usernames_listed(project=self.project.id), ['johndoe'])
        self.assertContains(
            self.client.get(self.url, {'project': self.project.id}),
            f'<option value="{self.project.id}" selected>',
        )

    def test_filter_shows_only_students_without_any_team(self):
        create_user('bobsmith', 'Bob', 'Smith')
        self.put_in_team('bobsmith', 'Alpha')
        self.add_to_project('johndoe')
        response = self.client.get(self.url, {'team': 'none'})
        self.assertEqual([user.username for user in response.context['page']], ['johndoe'])
        self.assertContains(response, '<option value="none" selected>')
        self.assertContains(response, 'Clear search')

    def test_without_a_team_looks_only_at_the_chosen_project(self):
        self.put_in_team('johndoe', 'Alpha')
        other = create_project(self.superuser, 'Web app')
        other.members.add(self.user)
        self.assertEqual(self.usernames_listed(team='none', project=other.id), ['johndoe'])
        self.assertEqual(self.usernames_listed(team='none', project=self.project.id), [])

    def test_user_in_two_teams_is_listed_once(self):
        self.put_in_team('johndoe', 'Alpha')
        self.put_in_team('johndoe', 'Beta')
        self.assertEqual(self.usernames_listed(), ['janedoe', 'johndoe'])

    def test_unknown_project_filter_shows_everyone(self):
        for value in ['9999', 'abc', '²']:
            with self.subTest(value=value):
                self.assertEqual(self.usernames_listed(project=value), ['janedoe', 'johndoe'])

    # Searching

    def usernames_found(self, query):
        """Return the usernames listed when searching for query."""
        response = self.client.get(self.url, {'q': query})
        return [user.username for user in response.context['page']]

    def test_search_checks_username_names_and_email(self):
        user = create_user('xyz123', 'Alice', 'Chen')
        user.email = 'ac@kcl.ac.uk'
        user.save()
        # Each search term matches only one of the four fields.
        for query in ['xyz', 'Alice', 'Chen', 'kcl']:
            with self.subTest(query=query):
                self.assertEqual(self.usernames_found(query), ['xyz123'])

    def test_search_ignores_case(self):
        self.assertEqual(self.usernames_found('JANE'), ['janedoe'])

    def test_page_links_keep_the_search(self):
        self.create_users(43)  # All 43 match "number", giving 5 pages.
        response = self.client.get(self.url, {'q': 'number', 'page': 3})
        # First, Previous, Next and Last each go to a different page.
        for number in [1, 2, 4, 5]:
            with self.subTest(page=number):
                self.assertContains(response, f'href="?q=number&amp;page={number}"')

    def test_list_has_search_box(self):
        response = self.client.get(self.url)
        self.assertContains(response, 'name="q"')

    def test_search_with_no_matches_shows_no_users(self):
        self.assertEqual(self.usernames_found('nobody'), [])

    # Sorting

    def usernames_sorted_by(self, sort):
        """Return the usernames listed when sorting by sort."""
        response = self.client.get(self.url, {'sort': sort})
        return [user.username for user in response.context['page']]

    def create_sort_test_users(self):
        create_user('alicechen', 'Alice', 'Chen')
        create_user('bobsmith', 'Bob', 'Smith')

    def test_sort_by_username(self):
        self.create_sort_test_users()
        self.assertEqual(
            self.usernames_sorted_by('username'),
            ['alicechen', 'bobsmith', 'janedoe', 'johndoe'],
        )

    def test_name_order_ignores_case(self):
        create_user('abe', 'abe', 'Young')
        create_user('zed', 'Zed', 'Brown')
        self.assertEqual(self.usernames_sorted_by('name'), ['abe', 'janedoe', 'johndoe', 'zed'])

    def test_invalid_sort_uses_default_order(self):
        self.create_sort_test_users()
        self.assertEqual(
            self.usernames_sorted_by('password'),
            self.usernames_sorted_by('name'),
        )

    def test_page_links_keep_the_sort(self):
        self.create_users(23)
        response = self.client.get(self.url, {'sort': 'username', 'page': 2})
        for number in [1, 3]:
            with self.subTest(page=number):
                self.assertContains(response, f'href="?sort=username&amp;page={number}"')

    def test_list_has_sort_dropdown_showing_current_sort(self):
        response = self.client.get(self.url, {'sort': 'username'})
        self.assertContains(response, 'name="sort"')
        self.assertContains(response, '<option value="username" selected>')

    def test_sort_by_name_ascending(self):
        self.create_sort_test_users()
        self.assertEqual(
            self.usernames_sorted_by('name'),
            ['alicechen', 'bobsmith', 'janedoe', 'johndoe'],
        )

    def test_invalid_sort_values_do_not_cause_an_error(self):
        self.create_sort_test_users()
        for sort in ['', 'password', '-id', 'name; DROP TABLE', 'NAME']:
            with self.subTest(sort=sort):
                response = self.client.get(self.url, {'sort': sort})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.context['sort'], 'name')

    def test_users_that_sort_equally_keep_the_same_order(self):
        first = create_user('first', 'Sam', 'Lee')
        second = create_user('second', 'Sam', 'Lee')
        for sort in ['name', 'username']:
            with self.subTest(sort=sort):
                usernames = self.usernames_sorted_by(sort)
                self.assertLess(usernames.index(first.username), usernames.index(second.username))

    def test_search_and_sort_work_together(self):
        create_user('adam', 'Zed', 'Doe')
        self.create_sort_test_users()
        response = self.client.get(self.url, {'q': 'doe', 'sort': 'username'})
        usernames = [user.username for user in response.context['page']]
        self.assertEqual(usernames, ['adam', 'janedoe', 'johndoe'])

    def test_page_links_keep_search_and_sort_together(self):
        self.create_users(43)  # All 43 match "number", giving 5 pages.
        response = self.client.get(self.url, {'q': 'number', 'sort': 'username', 'page': 3})
        for number in [1, 2, 4, 5]:
            with self.subTest(page=number):
                self.assertContains(response, f'href="?q=number&amp;sort=username&amp;page={number}"')

    # Search edge cases

    def test_search_ignores_surrounding_whitespace(self):
        self.assertEqual(self.usernames_found('  jane  '), ['janedoe'])

    def test_whitespace_only_search_shows_all_users(self):
        self.assertEqual(self.usernames_found('   '), ['janedoe', 'johndoe'])

    def test_no_matches_shows_a_message(self):
        response = self.client.get(self.url, {'q': 'nobody'})
        self.assertContains(response, 'No users match your search.')

    def test_message_is_not_shown_when_users_are_listed(self):
        response = self.client.get(self.url)
        self.assertNotContains(response, 'No users match your search.')

    def test_clear_search_link_is_only_shown_when_searching(self):
        self.assertNotContains(self.client.get(self.url), 'Clear search')
        response = self.client.get(self.url, {'q': 'jane'})
        self.assertContains(response, f'href="{self.url}">Clear search</a>')

    def test_search_text_is_escaped(self):
        response = self.client.get(self.url, {'q': '<b>x</b>'})
        self.assertNotContains(response, '<b>x</b>')
        self.assertContains(response, '&lt;b&gt;x&lt;/b&gt;')
