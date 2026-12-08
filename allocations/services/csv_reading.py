"""Reading helpers shared by the registrations file and the marks file.

Like the files that use them, this module has no Django or database code. It
decodes and splits a CSV file, and checks the cells that both kinds of file
have in common: the email address and the c-score.
"""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass

C_SCORE_COLUMN = 'c-score'
C_SCORE_MIN, C_SCORE_MAX = 0, 100
# The email is also used as the username, and a username is at most 150 characters.
MAX_EMAIL_LENGTH = 150

HEADER_ALIASES = {'c_score': C_SCORE_COLUMN, 'c score': C_SCORE_COLUMN, 'cscore': C_SCORE_COLUMN}

# Deliberately simple: something@something.tld, no spaces.
_EMAIL_RE = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')
_INTEGER_RE = re.compile(r'[+-]?[0-9]+')


@dataclass(frozen=True)
class ImportIssue:
    """A problem or note about the file. ``row`` is the spreadsheet row
    number (the header is row 1), or None for file-level issues."""

    message: str
    row: int | None = None
    column: str | None = None


def read_csv_table(
    raw: bytes | str, errors: list[ImportIssue], empty_message: str
) -> tuple[list[str], list[list[str]], int] | None:
    """Decode and split a CSV file into its header, its data rows and the number of the first data row.

    Returns None, after adding the reason to ``errors``, if the file cannot be
    decoded or has no header. Blank lines above the header are ignored.
    """
    text = decode_csv(raw, errors)
    if text is None:
        return None
    if '\x00' in text:
        errors.append(ImportIssue('The file contains NUL characters, so it is not a text CSV file.'))
        return None
    if not text.strip():
        errors.append(ImportIssue(empty_message))
        return None

    try:
        rows = list(csv.reader(io.StringIO(text, newline=''), detect_dialect(text)))
    except csv.Error as error:  # for example, a single value of more than 131,072 characters
        errors.append(ImportIssue(f'The file could not be read as a CSV file ({error}).'))
        return None
    header_index = next((i for i, row in enumerate(rows) if any(cell.strip() for cell in row)), None)
    if header_index is None:
        errors.append(ImportIssue(empty_message))
        return None
    return rows[header_index], rows[header_index + 1 :], header_index + 2


def decode_csv(raw: bytes | str, errors: list[ImportIssue]) -> str | None:
    if isinstance(raw, str):
        return raw.lstrip('﻿')
    try:
        return raw.decode('utf-8-sig')  # also strips an Excel BOM
    except UnicodeDecodeError:
        errors.append(
            ImportIssue(
                'The file is not valid UTF-8 text. In Excel, use '
                "'Save As > CSV UTF-8 (Comma delimited)' and upload again."
            )
        )
        return None


def detect_dialect(text: str):
    """Comma by default; also accept semicolons or tabs (common from European Excel)."""
    first_line = next((ln for ln in text.splitlines() if ln.strip()), '')
    counts = {d: first_line.count(d) for d in (',', ';', '\t')}
    best = max(counts, key=counts.get)

    class _Dialect(csv.excel):
        delimiter = best if counts[best] > 0 else ','

    return _Dialect


def normalise_header(name: str, known_columns: tuple[str, ...]) -> str:
    """Trim a header, ignore its case, and map known aliases (such as c_score) to the standard name."""
    cleaned = name.strip().lstrip('﻿')
    lowered = cleaned.lower()
    if lowered in known_columns:
        return lowered
    return HEADER_ALIASES.get(lowered, cleaned)


def check_column_names(columns: list[str], errors: list[ImportIssue]) -> bool:
    """Report columns with no name and columns that appear twice. Returns True if there are none."""
    ok = True
    seen: set[str] = set()
    for col in columns:
        if not col:
            errors.append(ImportIssue('A column has no name in the header row.', row=1))
            ok = False
        elif col.lower() in seen:
            errors.append(ImportIssue(f"Column '{col}' appears more than once.", row=1, column=col))
            ok = False
        seen.add(col.lower())
    return ok


def parse_email(raw: str, row: int, seen: dict[str, int], errors: list[ImportIssue]) -> str:
    """Validate an email and return it in lower case, or '' (after reporting why) if it is not usable.

    ``seen`` maps the emails already read to their row numbers, to catch duplicates.
    """
    if not raw:
        errors.append(ImportIssue("'email' is blank. Every student needs a unique email.", row=row, column='email'))
        return ''
    if not _EMAIL_RE.match(raw):
        errors.append(ImportIssue(f"'{raw}' is not a valid email address.", row=row, column='email'))
        return ''
    email = raw.lower()
    if len(email) > MAX_EMAIL_LENGTH:
        errors.append(ImportIssue(f'Email is longer than {MAX_EMAIL_LENGTH} characters.', row=row, column='email'))
        return ''
    if email in seen:
        errors.append(
            ImportIssue(f"Duplicate email '{email}' (first used on row {seen[email]}).", row=row, column='email')
        )
        return ''
    seen[email] = row
    return email


def parse_c_score(values: dict, row: int, errors: list[ImportIssue]) -> int | None:
    """Read the c-score cell: a whole number from 0 to 100, or None if it is missing or blank."""
    text = values.get(C_SCORE_COLUMN, '')
    if text == '':
        return None
    number = int_or_none(text)
    if number is None:
        errors.append(ImportIssue(f"'{text}' is not a whole number.", row=row, column=C_SCORE_COLUMN))
        return None
    if not C_SCORE_MIN <= number <= C_SCORE_MAX:
        errors.append(
            ImportIssue(
                f'c-score {number} is outside the allowed range {C_SCORE_MIN}-{C_SCORE_MAX}.',
                row=row,
                column=C_SCORE_COLUMN,
            )
        )
        return None
    return number


def int_or_none(text: str) -> int | None:
    """Read a whole number written with ASCII digits only, so '٣' and '1_0' (which int() accepts) are rejected."""
    if not _INTEGER_RE.fullmatch(text):
        return None
    try:
        return int(text)
    except ValueError:  # more digits than Python will convert
        return None
