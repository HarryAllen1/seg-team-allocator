"""Views for importing the cohort of students to allocate."""

from allocations.views.cohort_upload import handle_upload
from allocations.views.user_management_views import staff_required


@staff_required
def upload_cohort(request):
    """Let staff upload registrations CSV files, and optionally marks files, and import the students."""
    return handle_upload(request)
