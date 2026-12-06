"""Views for exporting the csv."""

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils.text import slugify

from allocations.csv_processing import write_csv
from allocations.models import Project, User
from allocations.views.user_management_views import staff_required


def allocation_rows():
    """Return one (first_name, last_name, email, team) row per imported student."""
    students = User.objects.filter(is_staff=False, is_superuser=False).values_list('first_name', 'last_name', 'email')
    return [(first_name, last_name, email, '') for first_name, last_name, email in students]


@staff_required
def export_allocation(request):
    """Download the exported csv."""
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = 'attachment; filename="output.csv"'
    write_csv(response, allocation_rows())
    return response


def project_allocation_rows(project):
    """Return one export row for each member assigned to a team in this project."""
    for team in project.teams.order_by('pk').prefetch_related('members'):
        for member in team.members.all():
            yield member.first_name, member.last_name, member.email, team.name


@login_required
def export_project_allocation(request, project_id):
    """Download a project's team allocation; only its creator may export it."""
    project = get_object_or_404(Project, pk=project_id)
    if project.created_by != request.user:
        raise PermissionDenied

    response = HttpResponse(content_type='text/csv')
    project_slug = slugify(project.name) or f'project-{project.pk}'
    response['Content-Disposition'] = f'attachment; filename="{project_slug}-allocation.csv"'
    write_csv(response, project_allocation_rows(project))
    return response
