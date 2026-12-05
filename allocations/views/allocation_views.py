"""Views for looking at the allocation: a project's teams and whether they follow the rules."""

from django.core.paginator import Paginator
from django.shortcuts import render

from allocations.models import Project, ProjectTeam
from allocations.services.project_choice import selected_project
from allocations.services.team_status import TEAMS_PER_PAGE, team_statuses
from allocations.views.user_management_views import staff_required


@staff_required
def allocations(request):
    """Show every team of the chosen project, coloured green, amber or red by the rules it follows."""
    project = selected_project(request)
    # In the order they were made, so Team 2 comes before Team 10.
    teams = project.teams.order_by('pk') if project else ProjectTeam.objects.none()
    page = Paginator(team_statuses(teams), TEAMS_PER_PAGE).get_page(request.GET.get('page'))
    return render(request, 'allocations.html', {
        'project': project,
        # The team cards show a Remove button to the project's creator.
        'is_creator': project is not None and project.created_by == request.user,
        'projects': Project.objects.all(),
        'statuses': page,
    })
