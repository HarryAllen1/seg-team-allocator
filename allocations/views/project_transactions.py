# run project writes within a transaction and retry when sqlite is locked

from contextlib import contextmanager, nullcontext
from functools import wraps
from operator import attrgetter
from sqlite3 import SQLITE_BUSY, SQLITE_LOCKED
from time import sleep

from django.contrib import messages
from django.db import OperationalError, connection, transaction
from django.shortcuts import get_object_or_404, redirect

from allocations.models import Project
from allocations.policies.adapters import STUDENT_FIELDS


class ProjectChanged(Exception):
    pass


class ProjectAllocationState:
    def __init__(self, project, *, lock=False):
        self.project = project
        members = project.members.order_by('pk')
        teams = project.teams.order_by('pk')
        if lock:
            members = members.select_for_update()
            teams = teams.select_for_update()
        self.members = list(members)
        self.teams = list(teams.prefetch_related('members'))
        self.rosters = [list(team.members.all()) for team in self.teams]

    def _inputs(self):
        student_fields = attrgetter('pk', *STUDENT_FIELDS, 'workload', 'committed')
        return (
            self.project.created_by_id,
            self.project.allocation_rules,
            [student_fields(member) for member in self.members],
            [(team.pk, team.name, sorted(map(student_fields, roster)))
             for team, roster in zip(self.teams, self.rosters, strict=True)],
        )

    @contextmanager
    def save_if_current(self):
        with transaction.atomic():
            latest = get_object_or_404(Project.objects.select_for_update(), pk=self.project.pk)
            if ProjectAllocationState(latest, lock=True)._inputs() != self._inputs():
                raise ProjectChanged
            yield


def project_write(view):
    return retry_project_write(view, atomic=True)


def retry_project_write(view, *, atomic=False):
    # retry the whole write and publish messages only from the successful attempt
    @wraps(view)
    def wrapped(request, project_id, *args, **kwargs):
        if request.method != 'POST':
            return view(request, project_id, *args, notify=None, **kwargs)

        can_retry = connection.vendor == 'sqlite' and not connection.in_atomic_block
        notifications = []

        def notify(level, message):
            notifications.append((level, message))

        for delay in (0.025, 0.05, 0.1, None):  # pragma: no branch
            notifications.clear()
            try:
                with transaction.atomic() if atomic else nullcontext():
                    response = view(request, project_id, *args, notify=notify, **kwargs)
            except OperationalError as error:
                if not can_retry or not _sqlite_lock_error(error):
                    raise
            except ProjectChanged:
                pass
            else:
                for level, message in notifications:
                    messages.add_message(request, level, message)
                return response
            if delay is None:
                messages.error(request, 'The project is busy. Please try again.')
                return redirect('project_detail', project_id=project_id)
            sleep(delay)

    return wrapped


def _sqlite_lock_error(error):
    code = getattr(error.__cause__, 'sqlite_errorcode', None)
    return code is not None and (code & 0xff) in (SQLITE_BUSY, SQLITE_LOCKED)
