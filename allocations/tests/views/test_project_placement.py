from django.test import TestCase
from django.urls import reverse

from allocations.models import Project
from allocations.services.project_rules import default_rule_config
from allocations.services.team_names import team_names
from allocations.tests.helpers import create_staff, create_user


class ProjectPlacementTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.creator = create_staff()
        cls.members = [create_user(f'member{index}') for index in range(8)]
        scores = [20, 20, 20, None, 80, 80, 80, 20]
        for user, score in zip(cls.members, scores, strict=True):
            user.c_score = score
            user.save(update_fields=['c_score'])
        config = default_rule_config()
        config.update(min_team_size=3, max_team_size=4)
        config['rules']['c_score']['mode'] = 'hard'
        cls.project = Project.objects.create(name='Design project', created_by=cls.creator, allocation_rules=config)
        cls.project.members.add(*cls.members)
        cls.first = cls.project.teams.create(name='Team 1')
        cls.second = cls.project.teams.create(name='Team 2')
        cls.first.members.add(*cls.members[:4])
        cls.second.members.add(*cls.members[4:7])
        cls.url = reverse('project_place_member', args=[cls.project.pk, cls.members[-1].pk])

    def setUp(self):
        self.client.force_login(self.creator)

    def test_places_member_and_applies_only_necessary_move_within_this_project(self):
        other = Project.objects.create(name='Other project', created_by=self.creator)
        other_team = other.teams.create(name='Team 1')
        other_team.members.add(self.members[3])

        response = self.client.post(self.url, follow=True)
        self.assertContains(response, 'Existing students moved: 1')
        self.assertCountEqual(self.first.members.all(), [*self.members[:3], self.members[-1]])
        self.assertCountEqual(self.second.members.all(), self.members[3:7])
        self.assertCountEqual(other_team.members.all(), [self.members[3]])
        self.assertContains(self.client.post(self.url, follow=True), 'already has a project team')

    def test_impossible_placement_preserves_saved_teams(self):
        config = self.project.allocation_rules
        config.update(min_team_size=3, max_team_size=3)
        self.project.save(update_fields=['allocation_rules'])
        self.client.post(self.url)
        self.assertCountEqual(self.first.members.all(), self.members[:4])
        self.assertCountEqual(self.second.members.all(), self.members[4:7])
        self.assertFalse(self.members[-1].project_teams.exists())

    def test_new_team_uses_the_next_available_generated_name(self):
        config = self.project.allocation_rules
        config.update(min_team_size=2, max_team_size=3)
        config['rules']['c_score']['mode'] = 'ignore'
        self.project.save(update_fields=['allocation_rules'])
        self.first.members.remove(self.members[3])
        self.project.members.remove(self.members[3])
        self.first.name, expected_name = team_names(2)
        self.first.save(update_fields=['name'])

        response = self.client.post(self.url, follow=True)

        self.assertContains(response, expected_name)
        new_team = self.project.teams.exclude(pk__in=[self.first.pk, self.second.pk]).get()
        self.assertEqual(new_team.name, expected_name)

    def test_placing_member_can_close_a_team_after_a_size_change(self):
        config = self.project.allocation_rules
        config.update(min_team_size=8, max_team_size=8)
        config['rules']['c_score']['mode'] = 'ignore'
        self.project.save(update_fields=['allocation_rules'])
        response = self.client.post(self.url, follow=True)
        self.assertContains(response, 'Existing students moved: 3')
        self.assertEqual(list(self.project.teams.all()), [self.first])
        self.assertCountEqual(self.first.members.all(), self.members)

    def test_only_staff_owner_can_place_a_project_member(self):
        self.assertEqual(self.client.get(self.url).status_code, 405)
        outsider = create_user('otherowner')
        outsider.is_staff = True
        outsider.save(update_fields=['is_staff'])
        self.client.force_login(outsider)
        self.assertEqual(self.client.post(self.url).status_code, 403)
        self.client.force_login(self.creator)
        self.assertEqual(self.client.post(reverse('project_place_member', args=[self.project.pk, outsider.pk])).status_code, 404)
        self.creator.is_staff = False
        self.creator.save(update_fields=['is_staff'])
        self.assertEqual(self.client.post(self.url).status_code, 403)

    def test_placement_needs_saved_rules_and_initial_teams(self):
        message = 'Save project rules and assign the initial teams before placing a late joiner.'
        no_rules = Project.objects.create(name='No rules', created_by=self.creator)
        no_teams = Project.objects.create(
            name='No teams', created_by=self.creator, allocation_rules=default_rule_config(),
        )
        for project in (no_rules, no_teams):
            project.members.add(self.members[-1])
            with self.subTest(project=project.name):
                url = reverse('project_place_member', args=[project.pk, self.members[-1].pk])

                response = self.client.post(url, follow=True)

                self.assertContains(response, message)
                self.assertFalse(project.teams.exists())