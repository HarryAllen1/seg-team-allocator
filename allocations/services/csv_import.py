"""Cohort CSV parsing and validation."""

from __future__ import annotations

from dataclasses import dataclass, field

from allocations.choices import Ethnicity, Gender, Workload
from allocations.services.csv_reading import (
    C_SCORE_COLUMN,
    HEADER_ALIASES,
    ImportIssue,
    check_column_names,
    int_or_none,
    normalise_header,
    parse_c_score,
    parse_email,
    read_csv_table,
)

REQUIRED_COLUMNS = ('first_name', 'last_name', 'email')
GENDER_COLUMN = 'gender'
ETHNICITY_COLUMN = 'ethnicity'
SCHEDULE_COLUMN = 'schedule'
AMBITION_COLUMN = 'ambition'
KNOWN_COLUMNS = (
    *REQUIRED_COLUMNS,
    GENDER_COLUMN,
    ETHNICITY_COLUMN,
    C_SCORE_COLUMN,
    SCHEDULE_COLUMN,
    AMBITION_COLUMN,
)

# The codes the files may use are the model's own choices, so the two can never disagree.
GENDER_CODES = {choice.value: choice.label for choice in Gender}
ETHNICITY_CODES = {choice.value: choice.label for choice in Ethnicity}
# The codes of the schedule column ('1: Yes', '2: No') and what they mean for User.committed.
SCHEDULE_CODES = {1: True, 2: False}
# The codes of the ambition column, mapped to the model's choices by name so that the numbering
# of Workload in the model can never be mixed up with the numbering used in the file.
AMBITION_CODES = {0: Workload.NOT_PROVIDED, 1: Workload.EXCEED, 2: Workload.MEET, 3: Workload.REDUCED}
# Limits of the User model: names are 50 characters, and the email is also used as the username (150).
MAX_NAME_LENGTH = 50


@dataclass
class StudentRow:
    row_number: int
    first_name: str
    last_name: str
    email: str
    gender: int = 0
    ethnicity: int = 0
    c_score: int | None = None
    committed: bool | None = None  # from 'schedule'; None means the file does not say
    workload: int | None = None  # a Workload value, from 'ambition'; None means the file does not say
    extra: dict = field(default_factory=dict)
    source: str = ''  # the name of the file the row came from, set when several files are combined


@dataclass
class ImportResult:
    students: list[StudentRow] = field(default_factory=list)
    errors: list[ImportIssue] = field(default_factory=list)
    warnings: list[ImportIssue] = field(default_factory=list)
    extra_columns: list[str] = field(default_factory=list)

    @property
    def is_valid(self) -> bool:
        return not self.errors


def parse_cohort_csv(raw: bytes | str, scores_come_from_marks_file: bool = False) -> ImportResult:
    """Parse and validate a cohort (registrations) file. Never raises for bad content.

    Pass ``scores_come_from_marks_file=True`` when a separate marks file is
    uploaded with it, so a missing ``c-score`` column is not worth a warning.
    """
    result = ImportResult()

    table = read_csv_table(raw, result.errors, 'The file is empty.')
    if table is None:
        return result
    header, data_rows, first_row_number = table

    columns = _validate_header(header, result, scores_come_from_marks_file)
    if columns is None:
        return result

    _validate_rows(data_rows, first_row_number, columns, result)

    if not result.students and result.is_valid:
        result.errors.append(ImportIssue('The file has a header but no student rows.'))
    return result


# --------------------------------------------------------------------------
# Header handling
# --------------------------------------------------------------------------


def _validate_header(
    header: list[str], result: ImportResult, scores_come_from_marks_file: bool = False
) -> list[str] | None:
    columns = [normalise_header(h, KNOWN_COLUMNS) for h in header]
    ok = check_column_names(columns, result.errors)

    for original in header:
        if original.strip().lower() in HEADER_ALIASES:
            result.warnings.append(ImportIssue(f"Column '{original.strip()}' was read as '{C_SCORE_COLUMN}'.", row=1))

    missing = [c for c in REQUIRED_COLUMNS if c not in columns]
    if missing:
        result.errors.append(
            ImportIssue(
                'Required column(s) missing: ' + ', '.join(missing) + '. '
                'The file must contain first_name, last_name and email.'
            )
        )
        ok = False

    if not ok:
        return None

    for optional, meaning in (
        (GENDER_COLUMN, 'treated as 0 (not provided) for every student'),
        (ETHNICITY_COLUMN, 'treated as 0 (not provided) for every student'),
        (C_SCORE_COLUMN, 'c-scores are not set by this file'),
    ):
        if optional == C_SCORE_COLUMN and scores_come_from_marks_file:
            continue
        if optional not in columns:
            result.warnings.append(ImportIssue(f"No '{optional}' column: {meaning}."))

    result.extra_columns = [c for c in columns if c not in KNOWN_COLUMNS]
    return columns


# --------------------------------------------------------------------------
# Row handling
# --------------------------------------------------------------------------


def _validate_rows(data_rows: list[list[str]], first_row_number: int, columns: list[str], result: ImportResult) -> None:
    first_row_of_email: dict[str, int] = {}
    blank_lines = 0
    lowered_emails = 0
    blank_defaults = {GENDER_COLUMN: 0, ETHNICITY_COLUMN: 0, C_SCORE_COLUMN: 0}  # blank cells that were defaulted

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

        first_name = _required_text(values, 'first_name', row_number, result)
        last_name = _required_text(values, 'last_name', row_number, result)
        email = parse_email(values['email'], row_number, first_row_of_email, result.errors)
        if email and email != values['email']:
            lowered_emails += 1

        gender = _code(values, GENDER_COLUMN, GENDER_CODES, row_number, result)
        ethnicity = _code(values, ETHNICITY_COLUMN, ETHNICITY_CODES, row_number, result)
        c_score = parse_c_score(values, row_number, result.errors)
        schedule = _code(values, SCHEDULE_COLUMN, SCHEDULE_CODES, row_number, result, blank=None)
        ambition = _code(values, AMBITION_COLUMN, AMBITION_CODES, row_number, result, blank=None)

        if len(result.errors) > errors_before:
            continue  # the row is invalid, so do not build a StudentRow for it

        for col in (GENDER_COLUMN, ETHNICITY_COLUMN, C_SCORE_COLUMN):
            if col in values and values[col] == '':
                blank_defaults[col] += 1

        extra = {c: (values[c] or None) for c in result.extra_columns}
        result.students.append(
            StudentRow(
                row_number=row_number,
                first_name=first_name,
                last_name=last_name,
                email=email,
                gender=gender,
                ethnicity=ethnicity,
                c_score=c_score,
                committed=None if schedule is None else SCHEDULE_CODES[schedule],
                workload=None if ambition is None else AMBITION_CODES[ambition].value,
                extra=extra,
            )
        )

    _summary_warnings(result, blank_lines, lowered_emails, blank_defaults)


def _required_text(values: dict, column: str, row: int, result: ImportResult) -> str:
    value = values[column]
    if not value:
        result.errors.append(ImportIssue(f"'{column}' is blank.", row=row, column=column))
    elif len(value) > MAX_NAME_LENGTH:
        result.errors.append(
            ImportIssue(f"'{column}' is longer than {MAX_NAME_LENGTH} characters.", row=row, column=column)
        )
    return value


def _code(
    values: dict, column: str, allowed: dict, row: int, result: ImportResult, blank: int | None = 0
) -> int | None:
    """Read a coded column (gender, ethnicity, schedule, ambition). A missing or blank cell gives ``blank``.

    Both a plain code ('2') and the labelled form used in the supplied data
    ('2: Man', '5 : Other ethnic group (e.g. Arab)') are accepted: only the
    number before the colon is used, and the label after it is ignored.
    """
    text = values.get(column, '')
    if text == '':
        return blank
    number = int_or_none(text.split(':', 1)[0].strip())
    if number is None or number not in allowed:
        valid = ', '.join(str(k) for k in allowed)
        result.errors.append(
            ImportIssue(f"'{text}' is not a valid {column} code. Allowed values: {valid}.", row=row, column=column)
        )
        return blank
    return number


def _summary_warnings(result: ImportResult, blank_lines: int, lowered_emails: int, blank_defaults: dict) -> None:
    if blank_lines:
        result.warnings.append(ImportIssue(f'{blank_lines} blank line(s) were skipped.'))
    if lowered_emails:
        result.warnings.append(ImportIssue(f'{lowered_emails} email address(es) were converted to lower case.'))
    for column, label in (
        (GENDER_COLUMN, 'treated as 0 (not provided)'),
        (ETHNICITY_COLUMN, 'treated as 0 (not provided)'),
        (C_SCORE_COLUMN, 'not set'),
    ):
        count = blank_defaults.get(column, 0)
        if count:
            result.warnings.append(ImportIssue(f"{count} blank '{column}' value(s) were {label}."))
