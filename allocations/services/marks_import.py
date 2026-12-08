"""Marks CSV parsing, and joining marks to the students of a registrations file."""

from __future__ import annotations

from dataclasses import dataclass, field

from allocations.services.csv_import import ImportResult, StudentRow
from allocations.services.csv_reading import (
    C_SCORE_COLUMN,
    ImportIssue,
    check_column_names,
    normalise_header,
    parse_c_score,
    parse_email,
    read_csv_table,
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
    source: str = ''  # the name of the file the mark came from, set when several files are combined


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
    missing_marks: list[StudentRow] = field(default_factory=list)  # registered, but no c-score
    unused_marks: list[MarkRow] = field(default_factory=list)  # marked, but not registered


def parse_marks_csv(raw: bytes | str) -> MarksResult:
    """Parse and validate a marks file. Never raises for bad content."""
    result = MarksResult()

    table = read_csv_table(raw, result.errors, 'The marks file is empty.')
    if table is None:
        return result
    header, data_rows, first_row_number = table

    columns = _validate_marks_header(header, result)
    if columns is None:
        return result

    _validate_marks_rows(data_rows, first_row_number, columns, result)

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


def _validate_marks_header(header: list[str], result: MarksResult) -> list[str] | None:
    columns = [normalise_header(h, MARKS_KNOWN_COLUMNS) for h in header]
    ok = check_column_names(columns, result.errors)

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


def _validate_marks_rows(
    data_rows: list[list[str]], first_row_number: int, columns: list[str], result: MarksResult
) -> None:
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

        values = dict(zip(columns, (c.strip() for c in cells), strict=True))
        errors_before = len(result.errors)

        email = parse_email(values[EMAIL_COLUMN], row_number, first_row_of_email, result.errors)
        if values[C_SCORE_COLUMN] == '':
            result.errors.append(
                ImportIssue(
                    "'c-score' is blank. Remove the row, or add the mark.", row=row_number, column=C_SCORE_COLUMN
                )
            )
            c_score = None
        else:
            c_score = parse_c_score(values, row_number, result.errors)

        if len(result.errors) > errors_before:
            continue

        result.marks[email] = MarkRow(row_number, values.get(NAME_COLUMN, ''), email, c_score)

    if blank_lines:
        result.warnings.append(ImportIssue(f'{blank_lines} blank line(s) were skipped in the marks file.'))
