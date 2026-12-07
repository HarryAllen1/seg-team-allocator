"""Joining the results of several uploaded files into one.

The registrations field and the marks field of the upload form each accept more
than one file. Every file is parsed on its own, so its problems keep their own
row numbers, and the parsed files are then joined here. An email that is used in
two files is a problem, just like a duplicate inside one file, and it is added to
the errors of the later file. No database code.
"""

from __future__ import annotations

from allocations.services.csv_import import ImportResult
from allocations.services.csv_reading import ImportIssue
from allocations.services.marks_import import EMAIL_COLUMN, MarksResult


def combine_registrations(named_results: list[tuple[str, ImportResult]]) -> ImportResult:
    """Join the results of one or more registrations files into a single cohort.

    Each file was parsed on its own, so its problems keep their own row numbers. An
    email that is used in more than one file is a problem, just like a duplicate inside
    one file: it is added to the errors of the later file, and the whole upload is
    rejected. The combined result is valid only if every file is.

    Each student is stamped with the name of their file. Warnings are prefixed with the
    file name when there is more than one file.
    """
    combined = ImportResult()
    several = len(named_results) > 1
    first_use: dict[str, tuple[str, int]] = {}
    for name, result in named_results:
        for student in result.students:
            student.source = name
            earlier = first_use.get(student.email)
            if earlier is None:
                first_use[student.email] = (name, student.row_number)
                combined.students.append(student)
            else:
                result.errors.append(
                    ImportIssue(
                        f"Duplicate email '{student.email}' (first used in '{earlier[0]}', row {earlier[1]}).",
                        row=student.row_number,
                        column='email',
                    )
                )
        combined.errors.extend(result.errors)
        combined.warnings.extend(prefixed(result.warnings, name) if several else result.warnings)
        combined.extra_columns.extend(c for c in result.extra_columns if c not in combined.extra_columns)
    return combined


def combine_marks_files(named_results: list[tuple[str, MarksResult]]) -> MarksResult:
    """Join the results of one or more marks files into a single set of marks.

    The same email in more than one file is a problem, just like a duplicate inside one
    file: it is added to the errors of the later file, and the whole upload is rejected.
    Each mark is stamped with the name of its file, and warnings are prefixed with the
    file name when there is more than one file.
    """
    combined = MarksResult()
    several = len(named_results) > 1
    for name, result in named_results:
        for email, mark in result.marks.items():
            mark.source = name
            earlier = combined.marks.get(email)
            if earlier is None:
                combined.marks[email] = mark
            else:
                result.errors.append(
                    ImportIssue(
                        f"Duplicate email '{email}' (first used in '{earlier.source}', row {earlier.row_number}).",
                        row=mark.row_number,
                        column=EMAIL_COLUMN,
                    )
                )
        combined.errors.extend(result.errors)
        combined.warnings.extend(prefixed(result.warnings, name) if several else result.warnings)
    return combined


def prefixed(issues: list[ImportIssue], file_name: str) -> list[ImportIssue]:
    return [ImportIssue(f'{file_name}: {issue.message}', issue.row, issue.column) for issue in issues]
