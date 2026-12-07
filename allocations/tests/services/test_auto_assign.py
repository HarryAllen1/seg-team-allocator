from django.test import TestCase

from allocations.models import ProjectTeam
from allocations.services.allocation import AllocationError
from allocations.services.auto_assign import (
    next_team_name,
    save_placement,
    suggest_team,
    suggestion_code,
)
from allocations.services.team_names import team_names
from allocations.tests.helpers import create_user
from allocations.tests.team_helpers import (
    create_project,
    create_team,
    default_project,
)


class SuggestTeamTestCase(TestCase):
    """Where a student without a team should go."""

    def setUp(self):
        self.student = create_user('late')
        self.project = default_project()
        self.project.members.add(self.student)

    def test_team_with_room_is_suggested(self):
        team = create_team('alpha', 4)
        self.assertEqual(suggest_team(self.student, self.project), (team, []))

    def test_suggesting_saves_nothing(self):
        create_team('alpha', 4)
        suggest_team(self.student, self.project)
        self.assertFalse(self.student.project_teams.exists())

    def test_new_team_is_needed_when_every_team_is_full(self):
        teams = [create_team(name, 5) for name in ['alpha', 'beta', 'gamma']]
        team, movers = suggest_team(self.student, self.project)
        self.assertIsNone(team)
        # One student comes from each team, so that every team keeps at least 4.
        self.assertCountEqual([member.project_teams.get() for member in movers], teams)

    def test_no_teams_cannot_be_placed(self):
        with self.assertRaisesMessage(AllocationError, 'There are no teams yet. Run the allocation first.'):
            suggest_team(self.student, self.project)

    def test_empty_teams_are_ignored(self):
        ProjectTeam.objects.create(project=self.project, name='empty')
        team = create_team('alpha', 4)
        self.assertEqual(suggest_team(self.student, self.project), (team, []))

    def test_one_full_team_cannot_take_another_student(self):
        create_team('alpha', 5)
        with self.assertRaises(AllocationError):
            suggest_team(self.student, self.project)

    def test_uncommitted_student_cannot_join_committed_teams(self):
        create_team('alpha', 4)
        self.student.committed = False
        self.student.save()
        with self.assertRaises(AllocationError):
            suggest_team(self.student, self.project)


class SuggestionCodeTestCase(TestCase):
    """The short text used to check that a suggestion has not changed."""

    def test_code_for_joining_a_team(self):
        team = ProjectTeam.objects.create(project=default_project(), name='alpha')
        self.assertEqual(suggestion_code(team, []), f'{team.id}:[]')

    def test_code_for_a_new_team_does_not_depend_on_the_order(self):
        first = create_user('first')
        second = create_user('second')
        self.assertEqual(suggestion_code(None, [second, first]), f'new:[{first.id}, {second.id}]')


class SavePlacementTestCase(TestCase):
    """Saving a suggestion."""

    def setUp(self):
        self.student = create_user('late')
        self.project = default_project()
        self.project.members.add(self.student)

    def test_student_joins_the_suggested_team(self):
        team = create_team('alpha', 4)
        save_placement(self.student, self.project, team, [])
        self.assertEqual(self.student.project_teams.get(), team)

    def test_new_team_takes_the_student_and_the_movers(self):
        teams = [create_team(name, 5) for name in ['alpha', 'beta', 'gamma']]
        new_team = save_placement(self.student, self.project, *suggest_team(self.student, self.project))
        self.assertEqual(new_team.name, team_names(1)[0])
        self.assertEqual(new_team.members.count(), 4)
        self.assertEqual([team.members.count() for team in teams], [4, 4, 4])

    def test_new_team_name_is_one_that_is_not_used(self):
        first_name, second_name = team_names(2)
        ProjectTeam.objects.create(project=self.project, name=first_name)
        self.assertEqual(next_team_name(self.project), second_name)

    def test_movers_keep_their_team_in_another_project(self):
        teams = [create_team(name, 5) for name in ['alpha', 'beta', 'gamma']]
        mover = teams[0].members.first()
        other = create_project(self.project.created_by, 'Web app')
        other_team = ProjectTeam.objects.create(project=other, name='other')
        other_team.members.add(mover)
        save_placement(self.student, self.project, None, [mover])
        self.assertIn(mover, other_team.members.all())
        self.assertNotIn(mover, teams[0].members.all())
