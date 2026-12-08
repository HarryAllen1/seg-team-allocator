"""The upload page shared by the cohort import and the import into a project.

Both views show the same form, read the files the same way and report the same
problems. The only difference is that the project import also adds the students
that were saved to the members of one project.
"""

from django.contrib import messages
from django.db import transaction
from django.shortcuts import redirect, render

from allocations.forms import CohortUploadForm
from allocations.services.cohort_combine import (
    combine_marks_files,
    combine_registrations,
)
from allocations.services.cohort_store import add_to_project, save_marks, save_students
from allocations.services.csv_import import parse_cohort_csv
from allocations.services.marks_import import merge_marks, parse_marks_csv

# Show at most this many problems on screen. The total is always shown.
MAX_ISSUES_SHOWN = 100
REPORT_SESSION_KEY = 'cohort_import_report'


def handle_upload(request, *, project=None):
    """Show the upload form, and on a valid upload import the students (into ``project``, if one is given)."""
    page = 'project_import_cohort' if project else 'upload_cohort'
    page_args = [project.pk] if project else []
    file_results = []  # (title, result) for every file that was uploaded, to show its problems
    if request.method == 'POST':
        form = CohortUploadForm(request.POST, request.FILES)
        if form.is_valid():
            # Parsing and validating do not touch the database, so no transaction is open while they run.
            registrations, marks, file_results = _read_uploads(form)

            # Any problem in any file rejects them all. Rows that cannot be saved are handled later, by the save step.
            if (registrations is None or registrations.is_valid) and (marks is None or marks.is_valid):
                if registrations is None:
                    # Only marks were uploaded: they set the c-score of students who are already in the system.
                    with transaction.atomic():
                        saved_marks = save_marks(marks)
                    _show_marks_outcome(request, marks, saved_marks)
                    return redirect(page, *page_args)
                merge = merge_marks(registrations, marks) if marks is not None else None
                # Saving the students and adding them to the project succeed or fail together.
                with transaction.atomic():
                    saved = save_students(registrations)
                    added = add_to_project(project, saved.emails) if project else None
                _show_outcome(request, registrations, marks, merge, saved)
                if project and saved.emails:
                    _show_added(request, project, saved, added)
                return redirect(page, *page_args)
    else:
        form = CohortUploadForm()
    context = {
        'form': form,
        'project': project,
        'has_teams': bool(project) and project.teams.exists(),
        'file_results': file_results,
        'has_errors': any(not res.is_valid for _, res in file_results),
        'max_shown': MAX_ISSUES_SHOWN,
        # The lists of students that need attention, kept in the session across the redirect after an import.
        'report': None if request.method == 'POST' else request.session.pop(REPORT_SESSION_KEY, None),
    }
    return render(request, 'upload_cohort.html', context)


def _show_added(request, project, saved, added):
    """Say how many of the imported students were added to the project."""
    already = len(saved.emails) - added
    noun = 'student' if added == 1 else 'students'
    text = f'Added {added} {noun} to {project.name}.'
    if already:
        text += f' {already} {"was" if already == 1 else "were"} already in the project.'
    messages.success(request, text)


def _read_uploads(form):
    """Parse every uploaded file, and combine them into one cohort and one set of marks.

    Either can be None, when no file of that kind was uploaded. Returns the combined registrations, the
    combined marks, and the (title, result) of each file.
    """
    marks_uploads = form.cleaned_data['marks_file']
    registration_results = [
        (upload.name, parse_cohort_csv(upload.read(), scores_come_from_marks_file=bool(marks_uploads)))
        for upload in form.cleaned_data['file']
    ]
    marks_results = [(upload.name, parse_marks_csv(upload.read())) for upload in marks_uploads]

    registrations = combine_registrations(registration_results) if registration_results else None
    marks = combine_marks_files(marks_results) if marks_results else None
    file_results = _titled('Registrations file', registration_results) + _titled('Marks file', marks_results)
    return registrations, marks, file_results


def _titled(title, named_results):
    """Title each file's result, adding the file name when there is more than one file of this kind."""
    if len(named_results) == 1:
        return [(title, named_results[0][1])]
    return [(f'{title} ({name})', result) for name, result in named_results]


def _show_marks_outcome(request, marks, saved):
    """Tell the user what a marks-only upload did, and keep the list of marks that were not used."""
    if saved.updated:
        noun = 'student' if saved.updated == 1 else 'students'
        messages.success(request, f'Updated the c-score of {saved.updated} {noun}.')
    else:
        messages.warning(request, 'No c-scores were updated, because no mark belongs to a student in the system.')
    for warning in marks.warnings:
        messages.warning(request, warning.message)
    if saved.skipped:
        messages.warning(
            request,
            f'{len(saved.skipped)} mark(s) were skipped because they belong to a staff account. '
            'Nothing was changed for them. The list is below.',
        )
    if saved.unknown:
        messages.warning(
            request,
            f'{len(saved.unknown)} mark(s) were ignored because those students are not in the system yet. '
            'Upload their registrations file first. The list is below.',
        )
    if saved.skipped or saved.unknown:
        request.session[REPORT_SESSION_KEY] = {
            'skipped_total': len(saved.skipped),
            'skipped': [
                {'row': s.row_number, 'file': s.source, 'email': s.email, 'reason': s.reason}
                for s in saved.skipped[:MAX_ISSUES_SHOWN]
            ],
            'unused_total': len(saved.unknown),
            'unused': [
                {'row': m.row_number, 'file': m.source, 'name': m.name, 'email': m.email}
                for m in saved.unknown[:MAX_ISSUES_SHOWN]
            ],
        }


def _show_outcome(request, registrations, marks, merge, saved):
    """Tell the user what the import did, and keep the lists of students that need attention for the next page."""
    imported = saved.created + saved.updated
    if imported:
        noun = 'student' if imported == 1 else 'students'
        messages.success(request, f'Imported {imported} {noun}: {saved.created} new, {saved.updated} updated.')
    else:
        messages.warning(request, 'No students were imported, because every row was skipped.')

    warnings = list(registrations.warnings)
    if marks is not None:
        warnings += marks.warnings
    for warning in warnings:
        messages.warning(request, warning.message)
    if registrations.extra_columns:
        columns = ', '.join(registrations.extra_columns)
        messages.warning(request, f'The columns {columns} were accepted but are not stored.')

    if saved.skipped:
        messages.warning(
            request,
            f'{len(saved.skipped)} row(s) were skipped because they belong to a staff account or clash with '
            'another account. Nothing was changed for them. The list is below.',
        )

    # A student whose row was skipped was not imported, so they are not "registered without a mark".
    missing = [student for student in merge.missing_marks if student.email not in saved.skipped_emails] if merge else []
    unused = merge.unused_marks if merge else []
    if missing:
        messages.warning(
            request,
            f'{len(missing)} registered student(s) have no c-score because they are not in the marks '
            'file. They were imported without one. The list is below.',
        )
    if unused:
        messages.warning(
            request,
            f'{len(unused)} mark(s) were ignored because those students are not in the registrations '
            'file. They were not imported. The list is below.',
        )

    if saved.skipped or missing or unused:
        request.session[REPORT_SESSION_KEY] = {
            'skipped_total': len(saved.skipped),
            'skipped': [
                {'row': s.row_number, 'file': s.source, 'email': s.email, 'reason': s.reason}
                for s in saved.skipped[:MAX_ISSUES_SHOWN]
            ],
            'missing_total': len(missing),
            'missing': [
                {'row': s.row_number, 'file': s.source, 'name': f'{s.first_name} {s.last_name}', 'email': s.email}
                for s in missing[:MAX_ISSUES_SHOWN]
            ],
            'unused_total': len(unused),
            'unused': [
                {'row': m.row_number, 'file': m.source, 'name': m.name, 'email': m.email}
                for m in unused[:MAX_ISSUES_SHOWN]
            ],
        }