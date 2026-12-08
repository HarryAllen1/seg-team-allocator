"""The cohort import started from a project: the imported students become members of that project."""

from django.contrib.auth.decorators import login_required

from allocations.views.cohort_upload import handle_upload
from allocations.views.project_views import _project_for_manager


@login_required
def project_import_cohort(request, project_id):
    """Let the project's creator or a superuser import students from CSV files straight into the project."""
    project = _project_for_manager(request, project_id)
    return handle_upload(request, project=project)
