from django.test import TestCase
from django.urls import reverse

from allocations.models import Project
from allocations.services.team_names import team_names
from allocations.tests.helpers import create_staff, create_user, log_in_url_for


class ProjectAllocationSettingsTestCase(TestCase):
    def setUp(self):
        self.creator = create_staff()
        self.project = Project.objects.create(name='Research project', created_by=self.creator)
        self.detail_url = reverse('project_detail', args=[self.project.pk])
        self.settings_url = reverse('project_allocation_settings', args=[self.project.pk])
        self.assign_url = reverse('project_assign_teams', args=[self.project.pk])
        self.settings = {
            'min_team_size': '2',
            'max_team_size': '2',
            'gender_mode': 'soft',
            'gender_aim': 'diversity',
            'gender_priority': '2',
            'gender_min_categories': '2',
            'ethnicity_mode': 'ignore',
            'workload_mode': 'soft',
            'workload_aim': 'similarity',
            'workload_priority': '1',
            'workload_max_categories': '1',
            'commitment_mode': 'ignore',
            'c_score_mode': 'hard',
            'c_score_aim': 'similarity',
            'c_score_max_spread': '2.50',
        }

    def test_editor_requires_login(self):
        response = self.client.get(self.settings_url)
        self.assertRedirects(response, log_in_url_for(self.settings_url))

    def test_a_superuser_can_edit_somebody_elses_project(self):
        self.client.force_login(create_user('boss', is_superuser=True))
        self.assertContains(self.client.get(self.detail_url), 'Allocation settings')
        self.assertEqual(self.client.get(self.settings_url).status_code, 200)

    def test_editor_requires_staff_project_creator(self):
        member = create_user('member')
        member.is_staff = True
        member.save(update_fields=['is_staff'])
        self.project.members.add(member)
        self.client.force_login(member)
        self.assertNotContains(self.client.get(self.detail_url), 'Allocation settings')
        self.assertEqual(self.client.get(self.settings_url).status_code, 403)
        self.assertEqual(self.client.post(self.settings_url, self.settings).status_code, 403)

        self.creator.is_staff = False
        self.creator.save(update_fields=['is_staff'])
        self.client.force_login(self.creator)
        self.assertNotContains(self.client.get(self.detail_url), 'Allocation settings')
        self.assertEqual(self.client.post(self.settings_url, self.settings).status_code, 403)
        self.project.refresh_from_db()
        self.assertIsNone(self.project.allocation_rules)

    def test_each_rule_uses_its_own_words(self):
        self.client.force_login(self.creator)

        response = self.client.get(self.settings_url)

        for text in (
            'Fewest different genders in a team',
            'Most students with the same ethnicity',
            'Most different commitment answers in a team',
            'have a mix of ethnicities',
            'leave no one alone in their gender',
            'Biggest gap between marks',
        ):
            self.assertContains(response, text)

    def test_editor_loads_defaults_without_saving_them(self):
        self.client.force_login(self.creator)
        self.assertContains(self.client.get(self.detail_url), self.settings_url)

        response = self.client.get(self.settings_url)

        self.assertContains(response, 'uses the default rules')
        self.assertEqual(response.context['form']['min_team_size'].value(), 4)
        self.assertEqual(response.context['form']['gender_aim'].value(), 'pairing')
        self.assertEqual(response.context['form']['c_score_mode'].value(), 'ignore')
        self.project.refresh_from_db()
        self.assertIsNone(self.project.allocation_rules)

    def test_save_persists_strict_soft_order_and_limits_for_one_project(self):
        self.client.force_login(self.creator)
        other_project = Project.objects.create(name='Other project', created_by=self.creator)

        response = self.client.post(self.settings_url, self.settings)

        self.assertRedirects(response, self.detail_url)
        self.project.refresh_from_db()
        other_project.refresh_from_db()
        config = self.project.allocation_rules
        self.assertEqual(config['order'][:2], ['workload', 'gender'])
        self.assertEqual(config['rules']['gender']['aim'], 'diversity')
        self.assertEqual(config['rules']['c_score']['max_spread'], 2.5)
        self.assertIsNone(other_project.allocation_rules)
        response = self.client.get(self.settings_url)
        self.assertEqual(response.context['form']['workload_priority'].value(), 1)
        self.assertEqual(response.context['form']['c_score_mode'].value(), 'hard')
        self.assertEqual(response.context['form']['c_score_max_spread'].value(), 2.5)

    def test_soft_rule_limits_are_saved(self):
        self.client.force_login(self.creator)
        data = dict(self.settings, gender_min_categories='3', workload_max_categories='2')

        self.assertRedirects(self.client.post(self.settings_url, data), self.detail_url)

        self.project.refresh_from_db()
        self.assertEqual(self.project.allocation_rules['rules']['gender']['min_categories'], 3)
        self.assertEqual(self.project.allocation_rules['rules']['workload']['max_categories'], 2)

    def test_soft_rule_needs_its_limit(self):
        self.client.force_login(self.creator)
        response = self.client.post(self.settings_url, dict(self.settings, workload_max_categories=''))

        self.assertContains(response, 'Enter the limit for this rule.')
        self.project.refresh_from_db()
        self.assertIsNone(self.project.allocation_rules)

    def test_limit_fields_are_shown_for_both_kinds_of_active_rule(self):
        self.client.force_login(self.creator)
        response = self.client.get(self.settings_url)

        self.assertContains(response, 'data-visible-modes="hard soft" data-visible-aim="similarity"')
        self.assertNotContains(response, 'data-visible-modes="hard" ')

    def test_rejects_tied_soft_priorities(self):
        self.client.force_login(self.creator)
        response = self.client.post(self.settings_url, dict(self.settings, gender_priority='1'))

        self.assertContains(response, 'Priority 1 is already used')
        self.project.refresh_from_db()
        self.assertIsNone(self.project.allocation_rules)

    def test_inactive_fields_do_not_prevent_saving(self):
        self.client.force_login(self.creator)
        response = self.client.post(self.settings_url, dict(
            self.settings, gender_max_categories='invalid', ethnicity_aim='invalid', c_score_priority='invalid',
        ))

        self.assertRedirects(response, self.detail_url)
        self.project.refresh_from_db()
        self.assertEqual(self.project.allocation_rules['rules']['gender']['mode'], 'soft')
        self.assertEqual(self.project.allocation_rules['rules']['ethnicity']['mode'], 'ignore')
        self.assertEqual(self.project.allocation_rules['rules']['c_score']['mode'], 'hard')

    def test_rejects_reversed_team_size_limits(self):
        self.client.force_login(self.creator)
        response = self.client.post(self.settings_url, dict(self.settings, min_team_size='3'))

        self.assertContains(response, 'Minimum team size cannot exceed maximum team size.')
        self.project.refresh_from_db()
        self.assertIsNone(self.project.allocation_rules)

    def test_rejects_overlapping_c_score_bands(self):
        self.client.force_login(self.creator)
        response = self.client.post(self.settings_url, dict(
            self.settings, c_score_aim='diversity', c_score_bands='0-40, 40-100',
        ))

        self.assertContains(response, 'Enter C-score bands in ascending order without overlap.')
        self.project.refresh_from_db()
        self.assertIsNone(self.project.allocation_rules)

    def test_generation_uses_saved_team_size_and_keeps_teams_on_failure(self):
        members = [create_user(f'student{index}') for index in range(4)]
        self.project.members.add(*members)
        self.client.force_login(self.creator)
        self.assertRedirects(self.client.post(self.settings_url, self.settings), self.detail_url)

        response = self.client.post(self.assign_url, follow=True)

        for name in team_names(2):
            self.assertContains(response, name)
        self.assertCountEqual([team.members.count() for team in self.project.teams.all()], [2, 2])
        self.assertRedirects(
            self.client.post(self.settings_url, dict(self.settings, min_team_size='3', max_team_size='3')),
            self.detail_url,
        )

        response = self.client.post(self.assign_url, follow=True)

        self.assertContains(response, 'Teams were not assigned')
        self.assertCountEqual([team.members.count() for team in self.project.teams.all()], [2, 2])
