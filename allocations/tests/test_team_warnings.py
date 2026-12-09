from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse

from allocations.choices import Ethnicity, Gender, Workload
from allocations.models import Project, ProjectTeam
from allocations.services import team_warnings
from allocations.services.allocation_runner import AllocationRun
from allocations.services.project_results import project_team_statuses
from allocations.services.project_rules import default_rule_config
from allocations.services.team_warnings import (
    TeamWarning,
    WarningGroup,
    warning_groups,
    warning_total,
)
from allocations.tests.helpers import create_staff, create_user, messages_in

DIFFERENT_ETHNICITIES = [Ethnicity.ASIAN, Ethnicity.BLACK, Ethnicity.MIXED, Ethnicity.WHITE]


def saved_rules(**modes):
    """The default saved settings, with some rules changed: saved_rules(gender={'mode': 'hard'})."""
    config = default_rule_config()
    for key, changes in modes.items():
        config['rules'][key].update(changes)
    return config


def fake_result(name, is_hard, **violations):
    """A policy result that says: the team called <key> broke the policy with these messages."""
    return SimpleNamespace(
        policy_name=name,
        is_hard=is_hard,
        violations=[
            SimpleNamespace(team_name=team_name, message=message)
            for team_name, messages in violations.items()
            for message in messages
        ],
    )


def fake_evaluation(*results):
    return SimpleNamespace(results=list(results), is_valid=True)


class TeamWarningsTestCase(TestCase):
    """Three teams of four students, so the team size policy has nothing to say until a test changes that."""

    def setUp(self):
        self.creator = create_staff()
        self.project = Project.objects.create(name='Research project', created_by=self.creator)
        self.teams = [ProjectTeam.objects.create(project=self.project, name=f'Team {n}') for n in (1, 2, 3)]
        for team in self.teams:
            for number in range(4):
                team.members.add(create_user(f'team{team.pk}student{number}'))
            self.change(team, ethnicity=DIFFERENT_ETHNICITIES, workload=Workload.MEET, gender=Gender.WOMAN)

    def change(self, team, **attributes):
        """Give the students of a team these values: one value for all of them, or a list with one each."""
        for number, student in enumerate(team.members.order_by('pk')):
            for name, value in attributes.items():
                setattr(student, name, value[number] if isinstance(value, list) else value)
            student.save()

    def found(self, rules):
        """[(rule, is hard, [team names])] for every group."""
        return [(g.name, g.is_hard, [t.team_name for t in g.teams]) for g in self.groups(rules)]

    def messages_of(self, rules, name):
        group = next(g for g in self.groups(rules) if g.name == name)
        return {t.team_name: t.messages for t in group.teams}

    def groups(self, rules=None):
        return warning_groups(self.project.teams.order_by('pk'), rules)

    def groups_for(self, *results, rules=None):
        with patch.object(team_warnings, 'evaluate_policies', return_value=fake_evaluation(*results)):
            return self.groups(rules)


class WarningGroupsTests(TeamWarningsTestCase):
    def test_teams_that_follow_every_policy_have_no_warnings(self):
        self.assertEqual(self.groups(), [])

    def test_no_warnings_without_teams(self):
        self.assertEqual(warning_groups(ProjectTeam.objects.none()), [])

    def test_a_team_of_the_wrong_size_is_a_hard_group(self):
        self.teams[1].members.remove(self.teams[1].members.first())
        groups = self.groups()
        found = [(g.name, g.is_hard, [t.team_name for t in g.teams]) for g in groups]
        self.assertEqual(found, [('Team size', True, ['Team 2'])])

    def test_each_policy_that_is_broken_is_a_group_with_its_teams(self):
        groups = self.groups_for(
            fake_result('Team size', True, **{'Team 2': ['Too big.'], 'Team 1': ['Too small.']}),
            fake_result('A future policy', False, **{'Team 3': ['Not met.']}),
        )
        size, future = groups
        self.assertEqual((size.name, size.is_hard), ('Team size', True))
        # the teams are listed in the order they were made, not the order the policy found them
        self.assertEqual([t.team_name for t in size.teams], ['Team 1', 'Team 2'])
        self.assertEqual(size.teams[0].messages, ('Team 1: Too small.',))
        self.assertEqual([(t.team_name, t.messages) for t in future.teams], [('Team 3', ('Team 3: Not met.',))])

    def test_a_team_that_breaks_a_policy_in_two_ways_is_listed_once_with_both_messages(self):
        groups = self.groups_for(fake_result('Team size', True, **{'Team 1': ['Too small.', 'Needs 4.']}))
        self.assertEqual(groups[0].teams[0].messages, ('Team 1: Too small.', 'Team 1: Needs 4.'))

    def test_hard_policies_come_before_soft_policies(self):
        groups = self.groups_for(
            fake_result('A soft policy', False, **{'Team 1': ['x']}),
            fake_result('A hard policy', True, **{'Team 2': ['y']}),
        )
        self.assertEqual([(g.name, g.is_hard) for g in groups], [('A hard policy', True), ('A soft policy', False)])

    def test_policies_nobody_breaks_are_left_out(self):
        self.assertEqual(self.groups_for(fake_result('Team size', True)), [])

    def test_the_total_counts_each_team_and_policy_once(self):
        groups = self.groups_for(
            fake_result('Team size', True, **{'Team 1': ['a', 'b'], 'Team 2': ['c']}),
            fake_result('A future policy', False, **{'Team 1': ['d']}),
        )
        self.assertEqual(warning_total(groups), 3)

    def test_the_teams_are_checked_against_the_same_policies_as_the_team_cards(self):
        seen = []

        def evaluate(policies, allocation):
            seen.append(policies)
            return fake_evaluation()

        with (
            patch.object(team_warnings, 'evaluate_policies', side_effect=evaluate),
            patch.object(team_warnings, 'project_policies', return_value='the project policies') as chosen,
        ):
            self.groups({'saved': 'rules'})
        chosen.assert_called_once_with({'saved': 'rules'})
        self.assertEqual(seen, ['the project policies'])

    def test_a_message_that_already_names_the_team_is_not_given_the_name_twice(self):
        groups = self.groups_for(
            fake_result('Size', True, **{'Team 1': ['Has 3 students.']}),
            fake_result('Spread', True, **{'Team 2': ['Team 2: scores range widely.']}),
            fake_result('Answers', False, **{'Team 3': ['Team 3 has 2 different answers.']}),
        )
        self.assertEqual(
            [t.messages for group in groups for t in group.teams],
            [('Team 1: Has 3 students.',), ('Team 2: scores range widely.',), ('Team 3 has 2 different answers.',)],
        )


class SavedRulesTests(TeamWarningsTestCase):
    """A project with saved allocation settings is checked against those settings."""

    def test_teams_that_follow_the_saved_rules_have_no_warnings(self):
        self.assertEqual(self.found(default_rule_config()), [])

    def test_a_team_outside_the_saved_team_size_is_a_hard_group(self):
        rules = default_rule_config()
        rules['min_team_size'] = 5
        rules['max_team_size'] = 5
        self.assertEqual(self.found(rules), [('Team size', True, ['Team 1', 'Team 2', 'Team 3'])])
        (message,) = self.messages_of(rules, 'Team size')['Team 1']
        self.assertTrue(message.startswith('Team 1'))
        self.assertIn('4', message)
        self.assertIn('5', message)

    def test_a_hard_rule_that_is_broken_is_a_hard_group(self):
        self.change(self.teams[0], committed=[True, True, False, False])
        rules = default_rule_config()  # commitment is hard by default
        self.assertEqual(self.found(rules), [('Commitment similarity', True, ['Team 1'])])
        self.assertEqual(
            self.messages_of(rules, 'Commitment similarity')['Team 1'],
            ('Team 1 has 2 different commitment answers; at most 1 expected.',),
        )

    def test_a_soft_rule_that_is_not_met_is_a_soft_group(self):
        self.change(self.teams[1], ethnicity=Ethnicity.ASIAN)
        rules = default_rule_config()
        self.assertEqual(self.found(rules), [('Ethnicity diversity', False, ['Team 2'])])
        self.assertEqual(
            self.messages_of(rules, 'Ethnicity diversity')['Team 2'],
            ('Team 2 has 1 disclosed ethnicity categories (at least 2 expected).',),
        )

    def test_a_team_with_missing_answers_is_not_a_warning(self):
        self.change(self.teams[1], ethnicity=Ethnicity.NOT_PROVIDED)
        self.assertEqual(self.found(default_rule_config()), [])

    def test_a_rule_that_is_ignored_is_not_checked(self):
        self.change(self.teams[0], workload=[Workload.REDUCED, Workload.MEET, Workload.EXCEED, Workload.MEET])
        self.assertEqual(self.found(saved_rules(workload={'mode': 'ignore'})), [])
        self.assertEqual(
            self.found(saved_rules(workload={'mode': 'soft'})), [('Workload similarity', False, ['Team 1'])]
        )

    def test_the_limits_saved_with_a_rule_are_used(self):
        self.change(self.teams[2], ethnicity=[Ethnicity.ASIAN, Ethnicity.ASIAN, Ethnicity.ASIAN, Ethnicity.WHITE])
        rules = saved_rules(ethnicity={'mode': 'hard', 'max_per_category': 2})
        self.assertEqual(self.found(rules), [('Ethnicity diversity', True, ['Team 3'])])
        self.assertEqual(
            self.messages_of(rules, 'Ethnicity diversity')['Team 3'],
            ('Team 3 has 3 students share one ethnicity answer (at most 2 expected).',),
        )

    def test_gender_pairing_names_the_student_without_a_partner(self):
        self.change(self.teams[0], gender=[Gender.WOMAN, Gender.MAN, Gender.MAN, Gender.MAN])
        self.change(self.teams[1], gender=[Gender.WOMAN, Gender.WOMAN, Gender.MAN, Gender.MAN])
        rules = default_rule_config()  # gender pairing is soft by default
        self.assertEqual(self.found(rules), [('Gender representation', False, ['Team 1'])])

    def test_the_c_score_spread_limit_is_used_when_the_aim_is_similarity(self):
        self.change(self.teams[0], c_score=[60, 61, 62, 95])
        self.assertEqual(self.found(default_rule_config()), [])  # c-score is ignored by default
        rules = saved_rules(c_score={'mode': 'hard', 'aim': 'similarity', 'max_spread': 10})
        self.assertEqual(self.found(rules), [('Prior attainment spread', True, ['Team 1'])])
        self.assertEqual(
            self.messages_of(rules, 'Prior attainment spread')['Team 1'],
            ('Team 1: c-scores range from 60.00 to 95.00 (a gap of 35.00); the limit is 10.',),
        )

    def test_c_score_bands_name_each_band_that_has_no_mark(self):
        self.change(self.teams[0], c_score=[60, 61, 62, 45])
        rules = saved_rules(c_score={'mode': 'hard', 'aim': 'diversity'})
        self.assertEqual(self.found(rules), [('Prior attainment bands', True, ['Team 1'])])
        self.assertEqual(
            self.messages_of(rules, 'Prior attainment bands')['Team 1'],
            ('Team 1 has no students in the mark band(s): 0 to 39.99, 70 to 100.',),
        )

    def test_a_mark_on_the_edge_of_a_band_counts_as_in_it(self):
        self.change(self.teams[0], c_score=[Decimal(10), Decimal('69.99'), Decimal(70), Decimal('39.99')])
        rules = saved_rules(c_score={'mode': 'hard', 'aim': 'diversity'})
        self.assertEqual(self.found(rules), [])

    def test_hard_groups_come_before_soft_groups(self):
        self.change(self.teams[0], committed=[True, False, True, True], ethnicity=Ethnicity.ASIAN)
        self.assertEqual(
            [(name, hard) for name, hard, _ in self.found(default_rule_config())],
            [('Commitment similarity', True), ('Ethnicity diversity', False)],
        )

    def test_a_team_without_students_breaks_the_team_size_first(self):
        self.teams[0].members.clear()
        self.assertEqual(self.found(default_rule_config())[0], ('Team size', True, ['Team 1']))


class WarningsOnTheProjectPageTests(TeamWarningsTestCase):
    def setUp(self):
        super().setUp()
        self.url = reverse('project_detail', args=[self.project.pk])
        self.client.force_login(self.creator)

    def test_the_creator_sees_a_collapsed_warnings_box_with_a_group_for_each_policy(self):
        self.teams[0].members.remove(self.teams[0].members.first())
        response = self.client.get(self.url)
        self.assertContains(response, 'Warnings (1)')
        self.assertContains(response, 'Team size')
        self.assertContains(response, 'Hard rule')
        self.assertContains(response, 'Team 1 has 3 students')
        self.assertNotContains(response, '<details open')

    def test_no_warnings_box_when_nothing_is_wrong(self):
        response = self.client.get(self.url)
        self.assertNotContains(response, 'Warnings (')
        self.assertNotContains(response, 'saved allocation settings')

    def test_a_student_member_does_not_see_the_warnings(self):
        self.teams[0].members.remove(self.teams[0].members.first())
        member = self.teams[0].members.first()
        self.project.members.add(member)
        self.client.force_login(member)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'Warnings (')
        self.assertNotContains(response, 'Hard rule')

    def test_the_groups_are_rendered_from_the_service(self):
        groups = [
            WarningGroup('Ethnicity', False, (TeamWarning('Team 2', ('Team 2: Only one ethnicity.',)),)),
        ]
        with patch('allocations.views.project_views.warning_groups', return_value=groups):
            response = self.client.get(self.url)
        self.assertContains(response, 'Warnings (1)')
        self.assertContains(response, 'Soft rule')
        self.assertContains(response, 'Team 2: Only one ethnicity.')
        self.assertContains(response, '1 team')

    def test_a_project_with_saved_settings_shows_the_warnings_of_those_settings(self):
        self.change(self.teams[0], committed=[True, True, False, False])
        self.project.allocation_rules = default_rule_config()
        self.project.save()
        response = self.client.get(self.url)
        self.assertContains(response, 'Warnings (1)')
        self.assertContains(response, 'Commitment similarity')
        self.assertContains(response, 'Team 1 has 2 different commitment answers; at most 1 expected.')


class AssignTeamsMessageTests(TeamWarningsTestCase):
    def assign(self, groups, rules=None):
        students = [create_user(f'member{n}') for n in range(4)]
        self.project.members.add(*students)
        self.project.allocation_rules = rules
        self.project.save()
        run = AllocationRun(
            allocation={'Team 1': [{'email': s.email} for s in students]},
            evaluation=SimpleNamespace(is_valid=True),
            warnings=['Team 1: commitment answers are different.'],
        )
        self.client.force_login(self.creator)
        with (
            patch('allocations.views.project_views.run_project_allocation', return_value=run),
            patch('allocations.views.project_views.warning_groups', return_value=groups) as checker,
        ):
            response = self.client.post(reverse('project_assign_teams', args=[self.project.pk]), follow=True)
        return response, checker

    def test_the_warnings_are_summarised_in_one_message_pointing_to_the_box(self):
        groups = [
            WarningGroup('Team size', True, (TeamWarning('Team 1', ('Too small.',)),)),
            WarningGroup('Gender', False, (TeamWarning('Team 1', ('x',)), TeamWarning('Team 2', ('y',)))),
        ]
        response, _ = self.assign(groups)
        messages = messages_in(response)
        self.assertIn('The teams have 3 warning(s) across 2 rule(s). Open Warnings on this page to see them.', messages)
        self.assertFalse(any('soft rule issue' in m for m in messages))

    def test_the_allocators_own_warnings_are_still_shown(self):
        response, _ = self.assign([])
        self.assertTrue(any('commitment answers are different' in m for m in messages_in(response)))

    def test_no_summary_message_when_the_teams_follow_every_policy(self):
        response, _ = self.assign([])
        self.assertFalse(any('Open Warnings' in m for m in messages_in(response)))

    def test_the_new_teams_are_checked_with_the_saved_rules_of_the_project(self):
        rules = default_rule_config()
        _, checker = self.assign([], rules=rules)
        self.assertEqual(checker.call_args.args[1], rules)


class SavedRulesTeamCardsTests(TeamWarningsTestCase):
    """The team cards of a project with saved settings use the same checks as the Warnings box."""

    def statuses(self, rules):
        return {s.team.name: s for s in project_team_statuses(self.project.teams.order_by('pk'), rules)}

    def test_cards_follow_the_saved_rules(self):
        self.change(self.teams[0], committed=[True, True, False, False])
        self.change(self.teams[1], ethnicity=Ethnicity.ASIAN)
        self.change(self.teams[2], workload=Workload.NOT_PROVIDED)
        statuses = self.statuses(default_rule_config())
        self.assertEqual(statuses['Team 1'].state, 'invalid')
        self.assertEqual(statuses['Team 1'].label, 'Breaks a hard rule')
        self.assertEqual(
            statuses['Team 1'].hard_problems, ['Team 1 has 2 different commitment answers; at most 1 expected.']
        )
        self.assertEqual(statuses['Team 2'].state, 'warning')
        self.assertEqual(statuses['Team 3'].state, 'unchecked')
        self.assertEqual(statuses['Team 3'].label, 'Not fully checked')
        self.assertEqual(
            statuses['Team 3'].unchecked,
            ['Team 3: 0 of 4 students gave a workload answer, so the workload rule could not be fully checked.'],
        )

    def test_cards_keep_the_order_the_teams_were_made(self):
        statuses = self.statuses(default_rule_config())
        self.assertEqual(list(statuses), ['Team 1', 'Team 2', 'Team 3'])

    def test_projects_without_saved_settings_still_use_the_policies(self):
        self.teams[0].members.remove(self.teams[0].members.first())
        self.assertEqual(self.statuses(None)['Team 1'].state, 'invalid')

    def test_the_project_page_shows_the_card_colour_and_label(self):
        self.change(self.teams[0], committed=[True, True, False, False])
        self.project.allocation_rules = default_rule_config()
        self.project.save()
        self.client.force_login(self.creator)
        response = self.client.get(reverse('project_detail', args=[self.project.pk]))
        self.assertContains(response, 'card bg-danger ')
        self.assertContains(response, 'Breaks a hard rule')
        self.assertContains(response, 'Follows all rules')