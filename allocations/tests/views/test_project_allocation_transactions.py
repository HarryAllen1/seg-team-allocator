from sqlite3 import SQLITE_BUSY, SQLITE_LOCKED
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

from django.db import OperationalError, connection
from django.db.models.signals import m2m_changed
from django.test import RequestFactory, SimpleTestCase, TransactionTestCase
from django.urls import reverse

from allocations.models import Project, ProjectTeam
from allocations.services.late_allocation import allocate_late_student
from allocations.services.project_results import run_project_allocation
from allocations.services.project_rules import default_rule_config
from allocations.tests.helpers import create_staff, create_user
from allocations.views.project_transactions import (
    ProjectChanged,
    _sqlite_lock_error,
    retry_project_write,
)

MODULE = 'allocations.views.project_transactions'


class FakeSqliteError(Exception):
    def __init__(self, sqlite_errorcode):
        super().__init__('database is locked')
        self.sqlite_errorcode = sqlite_errorcode


def locked_error(code=SQLITE_BUSY):
    error = OperationalError('database is locked')
    error.__cause__ = FakeSqliteError(code)
    return error


class ProjectAllocationTransactionTests(TransactionTestCase):
    def setUp(self):
        self.creator = create_staff()
        self.members = [create_user(f'member{index}') for index in range(8)]
        rules = default_rule_config()
        rules.update(min_team_size=4, max_team_size=4)
        self.project = Project.objects.create(name='Research project', created_by=self.creator, allocation_rules=rules)
        self.project.members.add(*self.members)
        self.client.force_login(self.creator)
        self.assign_url = reverse('project_assign_teams', args=[self.project.pk])

    def saved_rosters(self):
        return {
            team.pk: (team.name, {member.pk for member in team.members.all()})
            for team in self.project.teams.prefetch_related('members')
        }

    def post_with_failing_roster_write(self, url, *, fail_at=1):
        writes = 0

        def fail_after_members_added(sender, action, **kwargs):
            nonlocal writes
            if action == 'post_add':
                writes += 1
                self.assertTrue(connection.in_atomic_block)
                if writes == fail_at:
                    raise RuntimeError('Roster write failed')

        through = ProjectTeam.members.through
        m2m_changed.connect(fail_after_members_added, sender=through)
        try:
            with self.assertRaisesMessage(RuntimeError, 'Roster write failed'):
                self.client.post(url)
        finally:
            m2m_changed.disconnect(fail_after_members_added, sender=through)

    def test_generation_recalculates_outside_transaction_after_rules_change(self):
        seen_sizes = []

        def calculate(members, rules):
            self.assertFalse(connection.in_atomic_block)
            seen_sizes.append(rules['max_team_size'])
            if len(seen_sizes) == 1:
                updated_rules = dict(rules, min_team_size=8, max_team_size=8)
                Project.objects.filter(pk=self.project.pk).update(allocation_rules=updated_rules)
            return run_project_allocation(members, rules)

        with patch('allocations.views.project_views.run_project_allocation', side_effect=calculate):
            response = self.client.post(self.assign_url)

        self.assertRedirects(response, reverse('project_detail', args=[self.project.pk]), fetch_redirect_response=False)
        self.assertEqual(seen_sizes, [4, 8])
        team = self.project.teams.get()
        self.assertCountEqual(team.members.all(), self.members)

    def test_generation_rolls_back_roster_replacement_when_a_write_fails(self):
        team = self.project.teams.create(name='Original team')
        team.members.add(*self.members)
        old_rosters = self.saved_rosters()

        self.post_with_failing_roster_write(self.assign_url)

        self.assertEqual(self.saved_rosters(), old_rosters)

    def test_late_placement_calculates_outside_transaction_and_rolls_back_failed_writes(self):
        rules = self.project.allocation_rules
        rules['min_team_size'] = 3
        rules['rules']['c_score']['mode'] = 'hard'
        self.project.save(update_fields=['allocation_rules'])
        scores = [20, 20, 20, None, 80, 80, 80, 20]
        for member, score in zip(self.members, scores, strict=True):
            member.c_score = score
            member.save(update_fields=['c_score'])
        first = self.project.teams.create(name='Team 1')
        second = self.project.teams.create(name='Team 2')
        first.members.add(*self.members[:4])
        second.members.add(*self.members[4:7])
        old_rosters = self.saved_rosters()
        url = reverse('project_place_member', args=[self.project.pk, self.members[-1].pk])

        def calculate(rosters, member, options):
            self.assertFalse(connection.in_atomic_block)
            return allocate_late_student(rosters, member, options)

        with patch('allocations.views.project_placement.allocate_late_student', side_effect=calculate):
            self.post_with_failing_roster_write(url, fail_at=2)

        self.assertEqual(self.saved_rosters(), old_rosters)


class SqliteLockErrorTests(SimpleTestCase):
    def test_busy_and_locked_codes_are_lock_errors(self):
        for code in (SQLITE_BUSY, SQLITE_LOCKED):
            with self.subTest(code=code):
                self.assertTrue(_sqlite_lock_error(locked_error(code)))

    def test_extended_result_codes_are_lock_errors(self):
        self.assertTrue(_sqlite_lock_error(locked_error(SQLITE_BUSY | (1 << 8))))

    def test_other_codes_are_not_lock_errors(self):
        self.assertFalse(_sqlite_lock_error(locked_error(1)))

    def test_error_without_sqlite_code_is_not_a_lock_error(self):
        self.assertFalse(_sqlite_lock_error(OperationalError('boom')))


class RetryProjectWriteTests(SimpleTestCase):
    def setUp(self):
        self.request = RequestFactory().post('/')
        sleeper = patch(f'{MODULE}.sleep')
        self.sleep = sleeper.start()
        self.addCleanup(sleeper.stop)
        messenger = patch(f'{MODULE}.messages')
        self.messages = messenger.start()
        self.addCleanup(messenger.stop)

    def test_other_operational_errors_are_raised(self):
        view = Mock(side_effect=OperationalError('boom'))

        with self.assertRaisesMessage(OperationalError, 'boom'):
            retry_project_write(view)(self.request, 1)

        view.assert_called_once()
        self.sleep.assert_not_called()

    def test_lock_errors_are_raised_when_retrying_is_not_possible(self):
        view = Mock(side_effect=locked_error())

        with (
            patch(f'{MODULE}.connection', SimpleNamespace(vendor='postgresql', in_atomic_block=False)),
            self.assertRaises(OperationalError),
        ):
            retry_project_write(view)(self.request, 1)

        view.assert_called_once()

    def test_project_that_keeps_changing_gives_busy_message(self):
        view = Mock(side_effect=ProjectChanged)

        response = retry_project_write(view)(self.request, 1)

        self.assertEqual(view.call_count, 4)
        self.assertEqual(self.sleep.call_args_list, [call(0.025), call(0.05), call(0.1)])
        self.messages.error.assert_called_once_with(self.request, 'The project is busy. Please try again.')
        self.assertEqual(response.status_code, 302)

    def test_locked_sqlite_is_retried_then_gives_busy_message(self):
        view = Mock(side_effect=locked_error())

        with patch(f'{MODULE}.connection', SimpleNamespace(vendor='sqlite', in_atomic_block=False)):
            response = retry_project_write(view)(self.request, 1)

        self.assertEqual(view.call_count, 4)
        self.messages.error.assert_called_once()
        self.assertEqual(response.status_code, 302)

    def test_notifications_come_only_from_the_successful_attempt(self):
        attempts = []

        def view(request, project_id, *, notify):
            attempts.append(1)
            notify(20, f'attempt {len(attempts)}')
            if len(attempts) == 1:
                raise ProjectChanged
            return 'ok'

        response = retry_project_write(view)(self.request, 1)

        self.assertEqual(response, 'ok')
        self.messages.add_message.assert_called_once_with(self.request, 20, 'attempt 2')
        self.messages.error.assert_not_called()