"""Marks CSV parsing, and joining marks to the students of a registrations file.

Like csv_import.py this module has no Django or database code. The input is the
raw bytes of the uploaded marks file; the output is a ``MarksResult``. Joining
the marks to a registrations import is a second, equally database-free step
(``merge_marks``).

Design decisions (copy these into your README / report):

1. The marks file needs an ``email`` and a ``c-score`` column. ``name`` is
   accepted but never used: a student's name always comes from the
   registrations file, so there is one source of truth and no file can rename
   a student.
2. Students are matched on email address only, ignoring case and surrounding
   spaces, because email is the one value that identifies a student.
3. Problems in the marks file reject the whole upload, exactly like problems
   in the registrations file: blank or invalid email, duplicate email, a blank
   or non-integer or out-of-range c-score, a wrong number of fields. Every
   problem is reported with its row number.
4. A student who is in the registrations file but not in the marks file is
   still imported (and allocated), with no c-score. They are listed after the
   import so the user can add them to the marks file and upload again.
5. A student who is in the marks file but not in the registrations file is
   ignored. They are not created and not allocated. They are listed after the
   import, so the user can see that those marks were not used.
6. If the registrations file also has a c-score for a student, the marks file
   wins when it has a mark for that student, and a warning says so.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field

from allocations.services.csv_import import (
    C_SCORE_COLUMN,
    HEADER_ALIASES,
    ImportIssue,
    ImportResult,
    _c_score,
    _decode,
    _detect_dialect,
    _email,
)

NAME_COLUMN = 'name'
EMAIL_COLUMN = 'email'
MARKS_REQUIRED_COLUMNS = (EMAIL_COLUMN, C_SCORE_COLUMN)
MARKS_KNOWN_COLUMNS = (NAME_COLUMN, EMAIL_COLUMN, C_SCORE_COLUMN)


@dataclass
class MarkRow:
    row_number: int
    name: str
    email: str
    c_score: int


@dataclass
class MarksResult:
    marks: dict[str, MarkRow] = field(default_factory=dict)  # keyed by lower-case email
    errors: list[ImportIssue] = field(default_factory=list)
    warnings: list[ImportIssue] = field(default_factory=list)

    @property
    def is_valid(self) -> bool:
        return not self.errors


@dataclass
class MergeReport:
    """What happened when the marks were joined to the registered students."""

    matched: int = 0
    missing_marks: list = field(default_factory=list)  # StudentRow: registered, but no c-score
    unused_marks: list[MarkRow] = field(default_factory=list)  # marked, but not registered


def parse_marks_csv(raw: bytes | str) -> MarksResult:
    """Parse and validate a marks file. Never raises for bad content."""
    result = MarksResult()

    text = _decode(raw, result)
    if text is None:
        return result
    if not text.strip():
        result.errors.append(ImportIssue('The marks file is empty.'))
        return result

    rows = list(csv.reader(io.StringIO(text, newline=''), _detect_dialect(text)))
    header_index = next((i for i, r in enumerate(rows) if any(c.strip() for c in r)), None)
    if header_index is None:
        result.errors.append(ImportIssue('The marks file is empty.'))
        return result

    columns = _validate_marks_header(rows[header_index], result)
    if columns is None:
        return result

    _validate_marks_rows(rows[header_index + 1 :], header_index + 2, columns, result)

    if not result.marks and result.is_valid:
        result.errors.append(ImportIssue('The marks file has a header but no rows.'))
    return result


def merge_marks(registrations: ImportResult, marks: MarksResult) -> MergeReport:
    """Give every registered student the c-score from the marks file.

    This changes ``registrations.students`` in place (it sets ``c_score``) and
    may add a warning to ``registrations.warnings``. Both inputs must be valid.
    """
    report = MergeReport()
    registered_emails = set()
    overridden = 0

    for student in registrations.students:
        registered_emails.add(student.email)
        mark = marks.marks.get(student.email)
        if mark is not None:
            if student.c_score is not None and student.c_score != mark.c_score:
                overridden += 1
            student.c_score = mark.c_score
        if student.c_score is None:
            report.missing_marks.append(student)
        else:
            report.matched += 1

    report.unused_marks = [mark for email, mark in marks.marks.items() if email not in registered_emails]

    if overridden:
        registrations.warnings.append(
            ImportIssue(
                f'{overridden} student(s) had a different c-score in the registrations file. '
                'The marks file was used.'
            )
        )
    return report


# --------------------------------------------------------------------------
# Header and row handling
# --------------------------------------------------------------------------


def _normalise_marks_header(name: str) -> str:
    cleaned = name.strip().lstrip('﻿')
    lowered = cleaned.lower()
    if lowered in MARKS_KNOWN_COLUMNS:
        return lowered
    return HEADER_ALIASES.get(lowered, cleaned)


def _validate_marks_header(header: list[str], result: MarksResult) -> list[str] | None:
    columns = [_normalise_marks_header(h) for h in header]
    ok = True

    seen: set[str] = set()
    for col in columns:
        if not col:
            result.errors.append(ImportIssue('A column has no name in the header row.', row=1))
            ok = False
        elif col.lower() in seen:
            result.errors.append(ImportIssue(f"Column '{col}' appears more than once.", row=1, column=col))
            ok = False
        seen.add(col.lower())

    missing = [c for c in MARKS_REQUIRED_COLUMNS if c not in columns]
    if missing:
        result.errors.append(
            ImportIssue(
                'Required column(s) missing: ' + ', '.join(missing) + '. '
                'The marks file must contain email and c-score (and normally name).'
            )
        )
        ok = False

    if not ok:
        return None

    ignored = [c for c in columns if c not in MARKS_KNOWN_COLUMNS]
    if ignored:
        result.warnings.append(ImportIssue('These marks file columns were ignored: ' + ', '.join(ignored) + '.'))
    return columns


def _validate_marks_rows(data_rows: list[list[str]], first_row_number: int, columns: list[str], result: MarksResult) -> None:
    first_row_of_email: dict[str, int] = {}
    blank_lines = 0

    for offset, cells in enumerate(data_rows):
        row_number = first_row_number + offset
        if not any(c.strip() for c in cells):
            blank_lines += 1
            continue

        if len(cells) != len(columns):
            result.errors.append(
                ImportIssue(
                    f'Row has {len(cells)} value(s) but the header has {len(columns)} column(s). '
                    'Check for a stray comma or an unquoted comma inside a value.',
                    row=row_number,
                )
            )
            continue

        values = dict(zip(columns, (c.strip() for c in cells)))
        errors_before = len(result.errors)

        email = _email(values[EMAIL_COLUMN], row_number, first_row_of_email, result)
        if values[C_SCORE_COLUMN] == '':
            result.errors.append(
                ImportIssue("'c-score' is blank. Remove the row, or add the mark.", row=row_number, column=C_SCORE_COLUMN)
            )
            c_score = None
        else:
            c_score = _c_score(values, row_number, result)

        if len(result.errors) > errors_before:
            continue

        result.marks[email] = MarkRow(row_number, values.get(NAME_COLUMN, ''), email, c_score)

    if blank_lines:
        result.warnings.append(ImportIssue(f'{blank_lines} blank line(s) were skipped in the marks file.'))
