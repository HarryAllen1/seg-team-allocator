"""Views for importing the cohort of students to allocate."""

from django.contrib import messages
from django.shortcuts import redirect, render

from allocations.forms import CohortUploadForm
from allocations.services.cohort_store import save_students
from allocations.services.csv_import import parse_cohort_csv
from allocations.services.marks_import import merge_marks, parse_marks_csv
from allocations.views.user_management_views import superuser_required

# Show at most this many problems on screen. The total is always shown.
MAX_ISSUES_SHOWN = 100
REPORT_SESSION_KEY = 'cohort_import_report'


@superuser_required
def upload_cohort(request):
    """Let a user upload a registrations CSV file, and optionally a marks file, and import the students."""
    file_results = []  # (title, result) for the files that were uploaded, to show their problems
    if request.method == 'POST':
        form = CohortUploadForm(request.POST, request.FILES)
        if form.is_valid():
            marks_upload = form.cleaned_data['marks_file']
            # Parsing and validating do not touch the database, so no transaction is open while they run.
            result = parse_cohort_csv(
                form.cleaned_data['file'].read(), scores_come_from_marks_file=marks_upload is not None
            )
            file_results.append(('Registrations file', result))
            marks_result = None
            if marks_upload is not None:
                marks_result = parse_marks_csv(marks_upload.read())
                file_results.append(('Marks file', marks_result))

            files_are_valid = result.is_valid and (marks_result is None or marks_result.is_valid)
            report = merge_marks(result, marks_result) if files_are_valid and marks_result is not None else None
            counts = save_students(result) if files_are_valid else None
            if counts is not None:
                _show_success(request, result, marks_result, report, counts)
                return redirect('upload_cohort')
    else:
        form = CohortUploadForm()
    context = {
        'form': form,
        'file_results': file_results,
        'has_errors': any(not res.is_valid for _, res in file_results),
        'max_shown': MAX_ISSUES_SHOWN,
        # The lists of unmatched students, kept in the session across the redirect after a successful import.
        'report': None if request.method == 'POST' else request.session.pop(REPORT_SESSION_KEY, None),
    }
    return render(request, 'upload_cohort.html', context)


def _show_success(request, result, marks_result, report, counts):
    created, updated = counts
    noun = 'student' if created + updated == 1 else 'students'
    messages.success(request, f'Imported {created + updated} {noun}: {created} new, {updated} updated.')

    warnings = list(result.warnings)
    if marks_result is not None:
        warnings += marks_result.warnings
    for warning in warnings:
        messages.warning(request, warning.message)
    if result.extra_columns:
        columns = ', '.join(result.extra_columns)
        messages.warning(request, f'The columns {columns} were accepted but are not stored yet.')

    if report is None:
        return
    if report.missing_marks:
        messages.warning(
            request,
            f'{len(report.missing_marks)} registered student(s) have no c-score because they are not in the marks '
            'file. They were imported without one. The list is below.',
        )
    if report.unused_marks:
        messages.warning(
            request,
            f'{len(report.unused_marks)} mark(s) were ignored because those students are not in the registrations '
            'file. They were not imported. The list is below.',
        )
    if report.missing_marks or report.unused_marks:
        request.session[REPORT_SESSION_KEY] = {
            'missing_total': len(report.missing_marks),
            'missing': [
                {'row': s.row_number, 'name': f'{s.first_name} {s.last_name}', 'email': s.email}
                for s in report.missing_marks[:MAX_ISSUES_SHOWN]
            ],
            'unused_total': len(report.unused_marks),
            'unused': [
                {'row': m.row_number, 'name': m.name, 'email': m.email} for m in report.unused_marks[:MAX_ISSUES_SHOWN]
            ],
        }
