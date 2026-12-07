from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse

from allocations.choices import Ethnicity, Gender, Workload
from allocations.models import Project, ProjectTeam
from allocations.policies.attainment import AttainmentSpreadPolicy
from allocations.policies.team_size import TeamSizePolicy
from allocations.services import team_warnings
from allocations.services.allocation_runner import AllocationRun
from allocations.services.allocation_settings import AllocationSettings
from allocations.services.team_warnings import (
    TeamWarning,
    WarningGroup,
    warning_groups,
    warning_total,
)
from allocations.tests.helpers import create_staff, create_user, messages_in

DIFFERENT_ETHNICITIES = [Ethnicity.ASIAN, Ethnicity.BLACK, Ethnicity.MIXED, Ethnicity.WHITE]


def fake_result(name, is_hard, **violations):
    """A policy result that says: the team called <key> broke the rule with these messages."""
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
    """Three teams of four students, who follow every rule until a test changes them.

    Every team has a valid size and four different ethnicities, so no rule has anything to say and the tests
    only see the rule they are about.
    """

    def setUp(self):
        self.creator = create_staff()
        self.project = Project.objects.create(name='Research project', created_by=self.creator)
        self.teams = [ProjectTeam.objects.create(project=self.project, name=f'Team {n}') for n in (1, 2, 3)]
        for team in self.teams:
            for number in range(4):
                team.members.add(create_user(f'team{team.pk}student{number}'))
            self.change(team, ethnicity=DIFFERENT_ETHNICITIES)

    def change(self, team, **attributes):
        """Give the students of a team these values: one value for all of them, or a list with one each."""
        for number, student in enumerate(team.members.order_by('pk')):
            for name, value in attributes.items():
                setattr(student, name, value[number] if isinstance(value, list) else value)
            student.save()

    def groups(self, settings=None):
        return warning_groups(self.project.teams.order_by('pk'), settings)

    def found(self, settings=None):
        """[(rule, is hard, [team names])] for every group."""
        return [(g.name, g.is_hard, [t.team_name for t in g.teams]) for g in self.groups(settings)]

    def messages_of(self, rule, settings=None):
        group = next(g for g in self.groups(settings) if g.name == rule)
        return {t.team_name: t.messages for t in group.teams}


class TeamsThatFollowTheRulesTests(TeamWarningsTestCase):
    def test_teams_that_follow_every_rule_have_no_warnings(self):
        self.assertEqual(self.found(), [])

    def test_no_warnings_without_teams(self):
        self.assertEqual(warning_groups(ProjectTeam.objects.none()), [])


class PolicyWarningsTests(TeamWarningsTestCase):
    """The policies the allocator's rules do not cover, such as team size, are shown under their own names."""

    def groups_for(self, *results):
        with patch.object(team_warnings, 'evaluate_policies', return_value=fake_evaluation(*results)):
            return self.groups()

    def test_each_rule_that_is_broken_is_a_group_with_its_teams(self):
        groups = self.groups_for(
            fake_result('Team size', True, **{'Team 2': ['Too big.'], 'Team 1': ['Too small.']}),
            fake_result('A future rule', False, **{'Team 3': ['Not met.']}),
        )
        size, future = groups
        self.assertEqual((size.name, size.is_hard), ('Team size', True))
        # the teams are listed in the order they were made, not the order the policy found them
        self.assertEqual([t.team_name for t in size.teams], ['Team 1', 'Team 2'])
        self.assertEqual(size.teams[0].messages, ('Too small.',))
        self.assertEqual([(t.team_name, t.messages) for t in future.teams], [('Team 3', ('Not met.',))])

    def test_a_team_that_breaks_a_rule_in_two_ways_is_listed_once_with_both_messages(self):
        groups = self.groups_for(fake_result('Team size', True, **{'Team 1': ['Too small.', 'Needs 4.']}))
        self.assertEqual(groups[0].teams[0].messages, ('Too small.', 'Needs 4.'))

    def test_hard_rules_come_before_soft_rules(self):
        self.change(self.teams[0], committed=[True, True, False, False])  # a hard commitment problem
        groups = self.groups_for(fake_result('A soft rule', False, **{'Team 2': ['x']}))
        self.assertEqual([(g.name, g.is_hard) for g in groups], [('Commitment', True), ('A soft rule', False)])

    def test_rules_nobody_breaks_are_left_out(self):
        self.assertEqual(self.groups_for(fake_result('Team size', True)), [])

    def test_the_total_counts_each_team_and_rule_once(self):
        groups = self.groups_for(
            fake_result('Team size', True, **{'Team 1': ['a', 'b'], 'Team 2': ['c']}),
            fake_result('A future rule', False, **{'Team 1': ['d']}),
        )
        self.assertEqual(warning_total(groups), 3)

    def test_only_the_policies_the_allocator_rules_do_not_cover_are_evaluated(self):
        seen = []

        def evaluate(policies, allocation):
            seen.append(list(policies))
            return fake_evaluation()

        with patch.object(team_warnings, 'evaluate_policies', side_effect=evaluate):
            self.groups(AllocationSettings(use_c_score=True))
        self.assertEqual(len(seen), 1)
        self.assertEqual({type(policy) for policy in seen[0]}, {TeamSizePolicy})


class AllocatorRulesTests(TeamWarningsTestCase):
    def test_c_score_spread_is_only_checked_when_the_c_score_is_used(self):
        self.change(self.teams[0], c_score=[60, 61, 62, 95])
        self.assertEqual(self.found(), [])  # the defaults do not use the c-score
        settings = AllocationSettings(use_c_score=True)
        self.assertEqual(self.found(settings), [('C-score spread', False, ['Team 1'])])
        self.assertEqual(
            self.messages_of('C-score spread', settings)['Team 1'], ('C-score spread 35.00 exceeds the target 10.',)
        )

    def test_a_spread_within_the_target_and_students_without_a_score_are_fine(self):
        self.change(self.teams[0], c_score=[60, 65, 70, None])
        self.assertEqual(self.found(AllocationSettings(use_c_score=True)), [])

    def test_a_student_with_no_one_of_the_same_gender_is_flagged(self):
        self.change(self.teams[0], gender=[Gender.WOMAN, Gender.MAN, Gender.MAN, Gender.MAN])
        self.change(self.teams[1], gender=[Gender.WOMAN, Gender.WOMAN, Gender.MAN, Gender.MAN])
        self.assertEqual(self.found(), [('Gender', False, ['Team 1'])])
        woman = self.teams[0].members.order_by('pk').first().email
        self.assertEqual(self.messages_of('Gender')['Team 1'], (f'Gender preference is not met for {woman}.',))

    def test_a_team_that_mixes_committed_and_uncommitted_students_is_a_hard_problem(self):
        self.change(self.teams[0], committed=[True, True, False, False])
        self.assertEqual(self.found(), [('Commitment', True, ['Team 1'])])
        self.assertEqual(self.messages_of('Commitment')['Team 1'], ('Commitment answers are different.',))

    def test_the_commitment_rule_follows_the_commitment_mode(self):
        self.change(self.teams[0], committed=[True, True, False, False])
        for mode, expected in (('soft', [('Commitment', False, ['Team 1'])]), ('ignore', [])):
            with self.subTest(mode=mode):
                self.assertEqual(self.found(AllocationSettings(commitment_mode=mode)), expected)

    def test_students_with_different_workload_answers_are_a_soft_problem(self):
        self.change(self.teams[0], workload=[Workload.REDUCED, Workload.MEET, Workload.MEET, Workload.EXCEED])
        self.assertEqual(self.found(), [('Workload', False, ['Team 1'])])
        # pairs that differ: reduced-meet x2, reduced-exceed, meet-exceed x2 (the meet-meet pair is the same)
        self.assertEqual(
            self.messages_of('Workload')['Team 1'], ('Workload answers are different in 5 student pair(s).',)
        )

    def test_students_who_gave_no_workload_answer_are_ignored(self):
        answers = [Workload.MEET, Workload.NOT_PROVIDED, Workload.NOT_PROVIDED, Workload.MEET]
        self.change(self.teams[0], workload=answers)
        self.assertEqual(self.found(), [])

    def test_the_workload_rule_is_off_when_workload_is_not_used(self):
        self.change(self.teams[0], workload=[Workload.REDUCED, Workload.EXCEED, Workload.MEET, Workload.MEET])
        self.assertEqual(self.found(AllocationSettings(use_workload=False)), [])

    def test_a_team_with_fewer_than_two_disclosed_ethnicities_is_flagged(self):
        self.change(self.teams[1], ethnicity=Ethnicity.NOT_PROVIDED)
        self.assertEqual(self.found(), [('Ethnicity', False, ['Team 2'])])
        self.assertEqual(
            self.messages_of('Ethnicity')['Team 2'], ('Fewer than two different ethnicities were disclosed.',)
        )

    def test_students_who_share_an_ethnicity_category_are_flagged_as_pairs(self):
        self.change(self.teams[2], ethnicity=[Ethnicity.ASIAN, Ethnicity.ASIAN, Ethnicity.BLACK, Ethnicity.WHITE])
        self.assertEqual(self.messages_of('Ethnicity')['Team 3'], ('1 student pair(s) share an ethnicity category.',))

    def test_the_ethnicity_rule_is_off_when_ethnicity_is_not_used(self):
        self.change(self.teams[1], ethnicity=Ethnicity.NOT_PROVIDED)
        self.assertEqual(self.found(AllocationSettings(use_ethnicity=False)), [])

    def test_a_team_that_breaks_several_rules_is_listed_under_each(self):
        self.change(self.teams[0], committed=[True, False, True, True], workload=[1, 2, 2, 2])
        self.assertEqual({name for name, _, _ in self.found()}, {'Commitment', 'Workload'})

    def test_the_c_score_message_is_worded_like_the_allocators_own_warning(self):
        # The allocator says 'Team 1: C-score spread 35.00 exceeds the target 10.'; the box has the same text.
        self.change(self.teams[0], c_score=[60, 61, 62, 95])
        spread = Decimal(95) - Decimal(60)
        message = self.messages_of('C-score spread', AllocationSettings(use_c_score=True))['Team 1'][0]
        self.assertEqual(message, f'C-score spread {spread:.2f} exceeds the target 10.')

    def test_the_policies_that_are_run_still_follow_the_settings(self):
        # A hard rule from a policy is hard, whatever the allocator rules say.
        policy_classes = {type(policy) for policy in AllocationSettings(use_c_score=True).to_policies()}
        self.assertIn(AttainmentSpreadPolicy, policy_classes)


class WarningsOnTheProjectPageTests(TeamWarningsTestCase):
    def setUp(self):
        super().setUp()
        self.url = reverse('project_detail', args=[self.project.pk])
        self.client.force_login(self.creator)

    def test_the_creator_sees_a_collapsed_warnings_box_with_a_group_for_each_rule(self):
        self.change(self.teams[0], committed=[True, True, False, False], workload=[1, 2, 3, 3])
        response = self.client.get(self.url)
        self.assertContains(response, 'Warnings (2)')
        self.assertContains(response, 'Commitment')
        self.assertContains(response, 'Hard rule')
        self.assertContains(response, 'Team 1: Workload answers are different in 5 student pair(s).')
        self.assertNotContains(response, '<details open')

    def test_no_warnings_box_when_nothing_is_wrong(self):
        self.assertNotContains(self.client.get(self.url), 'Warnings (')

    def test_a_student_member_does_not_see_the_warnings(self):
        self.change(self.teams[0], committed=[True, True, False, False])
        member = self.teams[0].members.first()
        self.project.members.add(member)
        self.client.force_login(member)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'Warnings (')
        self.assertNotContains(response, 'Hard rule')

    def test_the_groups_are_rendered_from_the_service(self):
        groups = [
            WarningGroup('Ethnicity', False, ()),
            WarningGroup('Ethnicity', False, (TeamWarning('Team 2', ('Only one ethnicity.',)),)),
        ]
        with patch('allocations.views.project_views.warning_groups', return_value=groups):
            response = self.client.get(self.url)
        self.assertContains(response, 'Warnings (1)')
        self.assertContains(response, 'Soft rule')
        self.assertContains(response, 'Team 2: Only one ethnicity.')
        self.assertContains(response, '1 team')

    def test_the_project_page_uses_the_settings_of_the_allocation(self):
        self.change(self.teams[0], c_score=[60, 61, 62, 95])
        self.assertNotContains(self.client.get(self.url), 'C-score spread')
        settings = AllocationSettings(use_c_score=True)
        with patch('allocations.views.project_views.AllocationSettings', return_value=settings):
            response = self.client.get(self.url)
        self.assertContains(response, 'Team 1: C-score spread 35.00 exceeds the target 10.')


class AssignTeamsMessageTests(TeamWarningsTestCase):
    def assign(self, groups):
        students = [create_user(f'member{n}') for n in range(4)]
        self.project.members.add(*students)
        run = AllocationRun(
            allocation={'Team 1': [{'email': s.email} for s in students]},
            evaluation=SimpleNamespace(is_valid=True),
            warnings=['Team 1: commitment answers are different.'],
        )
        self.client.force_login(self.creator)
        with (
            patch('allocations.views.project_views.run_allocation', return_value=run),
            patch('allocations.views.project_views.warning_groups', return_value=groups),
        ):
            return self.client.post(reverse('project_assign_teams', args=[self.project.pk]), follow=True)

    def test_the_warnings_are_summarised_in_one_message_pointing_to_the_box(self):
        groups = [
            WarningGroup('Team size', True, (TeamWarning('Team 1', ('Too small.',)),)),
            WarningGroup('Workload', False, (TeamWarning('Team 1', ('x',)), TeamWarning('Team 2', ('y',)))),
        ]
        messages = messages_in(self.assign(groups))
        self.assertIn('The teams have 3 warning(s) across 2 rule(s). Open Warnings on this page to see them.', messages)
        self.assertFalse(any('soft rule issue' in m or 'commitment answers' in m for m in messages))

    def test_no_warning_message_when_the_teams_follow_every_rule(self):
        messages = messages_in(self.assign([]))
        # setUp made three teams, so this is a regeneration
        self.assertIn('Teams have been regenerated for this project.', messages)
        self.assertFalse(any('warning' in m for m in messages))
