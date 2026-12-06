from pathlib import Path

from django.conf import settings
from django.test import TestCase
from django.urls import reverse

from allocations.tests.helpers import create_superuser, create_user
from allocations.tests.team_helpers import create_project

TEMPLATES_FOLDER = Path(settings.BASE_DIR) / 'allocations' / 'templates'


class BaseTemplateTestCase(TestCase):
    """Tests of the layout and menu that all pages share."""

    def setUp(self):
        self.user = create_user()
        self.superuser = create_superuser()

    def page_urls(self):
        """The URL of every page of the application."""
        return [
            reverse('dashboard'),
            reverse('project_list'),
            reverse('profile'),
            reverse('password'),
            reverse('user_list'),
            reverse('user_create'),
            reverse('user_detail', args=[self.user.id]),
            reverse('user_update', args=[self.user.id]),
            reverse('user_delete', args=[self.user.id]),
        ]

    def navbar_of(self, url):
        """Return the HTML of the menu bar on the page at url."""
        html = self.client.get(url).content.decode()
        start = html.index('<nav class="navbar')
        return html[start:html.index('</nav>', start)]

    def test_logged_out_pages_extend_base_template(self):
        for url in [reverse('home'), reverse('log_in')]:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertTemplateUsed(response, 'base.html')

    def test_logged_in_pages_extend_base_template(self):
        self.client.force_login(self.superuser)
        for url in self.page_urls():
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertTemplateUsed(response, 'base.html')

    def test_pages_use_bootstrap_css(self):
        response = self.client.get(reverse('home'))
        self.assertContains(response, 'bootstrap.min.css')

    def test_pages_load_the_bootstrap_javascript_bundle(self):
        self.client.force_login(self.superuser)
        for url in self.page_urls():
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertContains(
                    response,
                    'https://cdn.jsdelivr.net/npm/bootstrap@5.3.3/dist/js/bootstrap.bundle.min.js',
                )

    def test_templates_do_not_contain_inline_javascript(self):
        for template in TEMPLATES_FOLDER.rglob('*.html'):
            with self.subTest(template=template.name):
                self.assertNotIn('<script>', template.read_text())

    def test_application_has_no_javascript_files(self):
        app_folder = Path(settings.BASE_DIR) / 'allocations'
        self.assertEqual(list(app_folder.rglob('*.js')), [])

    # The menu

    def test_menu_when_logged_out(self):
        response = self.client.get(reverse('home'))
        self.assertContains(response, f'href="{reverse("log_in")}"')
        self.assertContains(response, f'href="{reverse("register")}"')
        self.assertNotContains(response, f'href="{reverse("dashboard")}"')
        self.assertNotContains(response, f'href="{reverse("profile")}"')
        self.assertNotContains(response, f'href="{reverse("password")}"')
        self.assertNotContains(response, f'href="{reverse("user_list")}"')
        self.assertNotContains(response, 'Log out')

    def test_menu_of_normal_user(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse('dashboard'))
        self.assertContains(response, f'href="{reverse("dashboard")}"')
        self.assertContains(response, f'href="{reverse("project_list")}"')
        self.assertContains(response, f'href="{reverse("profile")}"')
        self.assertNotContains(response, f'href="{reverse("password")}"')
        self.assertContains(response, 'Log out')
        self.assertNotContains(response, f'href="{reverse("user_list")}"')
        self.assertNotContains(response, f'href="{reverse("log_in")}"')

    def test_menu_of_superuser_also_has_users_option(self):
        self.client.force_login(self.superuser)
        response = self.client.get(reverse('dashboard'))
        self.assertContains(response, f'href="{reverse("dashboard")}"')
        self.assertContains(response, f'href="{reverse("project_list")}"')
        self.assertContains(response, f'href="{reverse("profile")}"')
        self.assertNotContains(response, f'href="{reverse("password")}"')
        self.assertContains(response, f'href="{reverse("user_list")}"')
        self.assertContains(response, 'Log out')

    def test_menu_has_no_password_option(self):
        for user in [self.user, self.superuser]:
            self.client.force_login(user)
            # The profile page links to the password page below the menu,
            # so only the menu itself is checked.
            for url in [reverse('dashboard'), reverse('profile'), reverse('password')]:
                with self.subTest(user=user.username, url=url):
                    navbar = self.navbar_of(url)
                    self.assertNotIn(f'href="{reverse("password")}"', navbar)
                    self.assertNotIn('>Password<', navbar)

    def test_menu_username_links_to_profile(self):
        self.client.force_login(self.user)
        navbar = self.navbar_of(reverse('dashboard'))
        self.assertIn(f'href="{reverse("profile")}">johndoe</a>', navbar)

    def test_log_out_menu_option_is_a_post_form(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse('dashboard'))
        self.assertContains(response, f'<form method="post" action="{reverse("log_out")}">')
        self.assertContains(response, 'csrfmiddlewaretoken')

    def test_menu_highlights_only_the_section_of_the_page(self):
        self.client.force_login(self.superuser)
        project = create_project(self.superuser)
        pages = [
            (reverse('allocations'), 'dashboard'),
            (reverse('project_detail', args=[project.id]), 'project_list'),
            (reverse('project_add_users', args=[project.id]), 'project_list'),
            (reverse('user_detail', args=[self.user.id]), 'user_list'),
        ]
        for url, section in pages:
            with self.subTest(url=url):
                navbar = self.navbar_of(url)
                self.assertEqual(navbar.count('bg-light text-dark'), 1)
                self.assertRegex(navbar, rf'bg-light text-dark border-light"\s+href="{reverse(section)}"')

    # Messages

    def test_success_message_is_shown_as_success_alert(self):
        self.client.force_login(self.user)
        data = {
            'username': 'johndoe',
            'first_name': 'John',
            'last_name': 'Doe',
            'email': 'johndoe@example.org',
        }
        response = self.client.post(reverse('profile'), data, follow=True)
        self.assertContains(response, '<div class="alert alert-success">Your profile has been updated.</div>')

    def test_error_message_is_shown_as_danger_alert(self):
        self.client.force_login(self.superuser)
        url = reverse('user_delete', args=[self.superuser.id])
        response = self.client.post(url, follow=True)
        self.assertContains(response, '<div class="alert alert-danger">You cannot delete your own account.</div>')

    def test_message_is_only_shown_once(self):
        self.client.force_login(self.superuser)
        self.client.post(reverse('user_delete', args=[self.superuser.id]), follow=True)
        response = self.client.get(reverse('dashboard'))
        self.assertNotContains(response, 'alert')
