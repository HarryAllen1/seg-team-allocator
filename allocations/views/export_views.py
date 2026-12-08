"""Views for exporting the csv."""

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils.text import slugify

from allocations.csv_processing import write_csv
from allocations.models import Project


def project_allocation_rows(project):
    """Return one export row for each member assigned to a team in this project."""
    for team in project.teams.order_by('pk').prefetch_related('members'):
        for member in team.members.all():
            yield member.first_name, member.last_name, member.email, team.name


@login_required
def export_project_allocation(request, project_id):
    """Download a project's team allocation; only its creator or a superuser may export it."""
    project = get_object_or_404(Project, pk=project_id)
    if not project.can_be_managed_by(request.user):
        raise PermissionDenied

    response = HttpResponse(content_type='text/csv')
    project_slug = slugify(project.name) or f'project-{project.pk}'
    response['Content-Disposition'] = f'attachment; filename="{project_slug}-allocation.csv"'
    write_csv(response, project_allocation_rows(project))
    return response
