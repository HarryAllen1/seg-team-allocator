# run project writes within a transaction and retry when sqlite is locked

from functools import wraps
from sqlite3 import SQLITE_BUSY, SQLITE_LOCKED
from time import sleep

from django.contrib import messages
from django.db import OperationalError, connection, transaction
from django.shortcuts import redirect


def project_write(view):
    # retry the whole write and publish messages only from the successful attempt
    @wraps(view)
    def wrapped(request, project_id, *args, **kwargs):
        if request.method != 'POST':
            return view(request, project_id, *args, notify=None, **kwargs)

        can_retry = connection.vendor == 'sqlite' and not connection.in_atomic_block
        delays = (0.025, 0.05, 0.1, None) if can_retry else (None,)
        notifications = []

        def notify(level, message):
            notifications.append((level, message))

        for delay in delays:
            notifications.clear()
            try:
                with transaction.atomic():
                    response = view(request, project_id, *args, notify=notify, **kwargs)
            except OperationalError as error:
                if not can_retry or not _sqlite_lock_error(error):
                    raise
                if delay is None:
                    messages.error(request, 'The project is busy. Please try again.')
                    return redirect('project_detail', project_id=project_id)
                sleep(delay)
            else:
                for level, message in notifications:
                    messages.add_message(request, level, message)
                return response

    return wrapped


def _sqlite_lock_error(error):
    code = getattr(error.__cause__, 'sqlite_errorcode', None)
    return code is not None and (code & 0xff) in (SQLITE_BUSY, SQLITE_LOCKED)
