"""Saving a validated cohort to the database.

This is separate from csv_import.py so that parsing and validating a file can
be tested, and reused, without a database.
"""

from dataclasses import dataclass, field

from django.db import transaction
from django.db.models.functions import Lower

from allocations.models import User
from allocations.services.csv_import import ImportResult
from allocations.services.marks_import import MarkRow, MarksResult

STUDENT_FIELDS = ['first_name', 'last_name', 'email', 'gender', 'ethnicity', 'c_score', 'committed', 'workload']

# Emails are looked up in batches, because a database only accepts so many query variables at once
# (SQLite allows 999 in older versions and 32766 in newer ones), and a long file must not crash the save.
LOOKUP_BATCH_SIZE = 500

STAFF_ACCOUNT_REASON = 'Belongs to a staff account, which a cohort file cannot change.'
USERNAME_IN_USE_REASON = 'Already used by another account as its username.'


@dataclass(frozen=True)
class SkippedRow:
    """A row of a valid file that was not saved, and why."""

    row_number: int
    email: str
    reason: str
    source: str = ''  # the name of the file the row came from


@dataclass
class SaveResult:
    created: int = 0
    updated: int = 0
    skipped: list[SkippedRow] = field(default_factory=list)
    emails: list[str] = field(default_factory=list)  # of every student that was created or updated

    @property
    def skipped_emails(self) -> set[str]:
        return {row.email for row in self.skipped}


def save_students(result: ImportResult) -> SaveResult:
    """Create or update a user for every student of a valid import result, except the rows that must be skipped.

    Students are users of the application. They are matched on email address,
    ignoring case: a student whose email is already in the database is updated
    from the file, any other student gets a new account with an unusable
    password (students do not log in). Users who are not in the file are never
    changed or deleted. A student's c-score is only set when the import has one
    (from the registrations file or the marks file); an existing score is kept
    otherwise. The same holds for ``committed`` and ``workload``, which come from
    the registrations file's schedule and ambition columns.

    A row is skipped, with its reason in ``SaveResult.skipped``, and the rest of
    the file is still saved, if its email:

    - belongs to a staff or superuser account (not ``User.is_student``), which a cohort file must never change, or
    - is not used by any account yet, but is already another account's username,
      which would clash with the new student's username.

    Users are written with ``bulk_create`` and ``bulk_update``, which do not call ``User.save``, so the email
    is not lower-cased there. That is safe because the parser has already lower-cased every email.

    Raises ValueError if the result is not valid, because an invalid file must not be saved at all.
    """
    if not result.is_valid:
        raise ValueError('Refusing to save a cohort that failed validation.')

    emails = [row.email for row in result.students]
    existing = {}
    for batch in _batches(emails):
        for user in User.objects.annotate(lower_email=Lower('email')).filter(lower_email__in=batch):
            existing[user.email.lower()] = user
    usernames_in_use = set()
    for batch in _batches([email for email in emails if email not in existing]):
        usernames_in_use.update(User.objects.filter(username__in=batch).values_list('username', flat=True))

    saved = SaveResult()
    to_create, to_update = [], []
    for row in result.students:
        user = existing.get(row.email)
        if user is not None and not user.is_student:
            saved.skipped.append(SkippedRow(row.row_number, row.email, STAFF_ACCOUNT_REASON, row.source))
            continue
        if user is None and row.email in usernames_in_use:
            saved.skipped.append(SkippedRow(row.row_number, row.email, USERNAME_IN_USE_REASON, row.source))
            continue

        saved.emails.append(row.email)
        if user is None:
            user = User(username=row.email)
            user.set_unusable_password()
            to_create.append(user)
        else:
            to_update.append(user)
        user.first_name = row.first_name
        user.last_name = row.last_name
        user.email = row.email
        user.gender = row.gender
        user.ethnicity = row.ethnicity
        if row.c_score is not None:
            # A file without a score must not wipe a score saved by an earlier upload.
            user.c_score = row.c_score
        # The same goes for the schedule and ambition answers: a file that does not give them changes nothing.
        if row.committed is not None:
            user.committed = row.committed
        if row.workload is not None:
            user.workload = row.workload

    with transaction.atomic():
        User.objects.bulk_create(to_create, batch_size=200)
        User.objects.bulk_update(to_update, STUDENT_FIELDS, batch_size=200)
    saved.created, saved.updated = len(to_create), len(to_update)
    return saved


@dataclass
class MarksSaveResult:
    updated: int = 0  # students whose c-score was set from the marks
    skipped: list[SkippedRow] = field(default_factory=list)  # marks of staff accounts
    unknown: list[MarkRow] = field(default_factory=list)  # marks of people who have no account


def save_marks(marks: MarksResult) -> MarksSaveResult:
    """Set the c-score of existing students from a valid marks result, for a marks file uploaded on its own.

    Students are matched on email address, ignoring case. A mark for a staff or superuser account is skipped,
    and a mark for an email that has no account is returned in ``unknown``: no account is created from a marks
    file, because it has no gender, ethnicity or schedule to create one from. Nothing else about a student is changed.

    Raises ValueError if the result is not valid, because an invalid file must not be saved at all.
    """
    if not marks.is_valid:
        raise ValueError('Refusing to save marks that failed validation.')

    existing = {}
    for batch in _batches(list(marks.marks)):
        for user in User.objects.annotate(lower_email=Lower('email')).filter(lower_email__in=batch):
            existing[user.email.lower()] = user

    saved = MarksSaveResult()
    to_update = []
    for email, mark in marks.marks.items():
        user = existing.get(email)
        if user is None:
            saved.unknown.append(mark)
        elif not user.is_student:
            saved.skipped.append(SkippedRow(mark.row_number, email, STAFF_ACCOUNT_REASON, mark.source))
        else:
            user.c_score = mark.c_score
            to_update.append(user)
    User.objects.bulk_update(to_update, ['c_score'], batch_size=200)
    saved.updated = len(to_update)
    return saved


def add_to_project(project, emails: list[str]) -> int:
    """Add the students with these emails to a project's members, and return how many were not members yet.

    Students who are already members are left alone, so importing the same file twice changes nothing.
    Staff and superusers are never added, whatever the emails say. Call this inside the same
    ``transaction.atomic()`` as ``save_students``, so a failure cannot leave students saved but not added.
    """
    added = 0
    for batch in _batches(emails):
        students = User.objects.annotate(lower_email=Lower('email')).filter(
            lower_email__in=batch, is_staff=False, is_superuser=False
        )
        member_ids = set(project.members.filter(pk__in=students.values('pk')).values_list('pk', flat=True))
        new_members = [student for student in students if student.pk not in member_ids]
        project.members.add(*new_members)
        added += len(new_members)
    return added


def _batches(items: list[str]):
    """Split a list into slices of at most LOOKUP_BATCH_SIZE items."""
    for start in range(0, len(items), LOOKUP_BATCH_SIZE):
        yield items[start : start + LOOKUP_BATCH_SIZE]