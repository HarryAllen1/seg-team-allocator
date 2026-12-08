"""Views for looking at the allocation: a project's teams and whether they follow the rules."""

from django.core.paginator import Paginator
from django.shortcuts import render

from allocations.models import Project
from allocations.services.project_choice import selected_project
from allocations.services.project_results import project_team_statuses
from allocations.services.team_status import TEAMS_PER_PAGE
from allocations.services.team_warnings import warning_groups, warning_total
from allocations.views.user_management_views import staff_required


@staff_required
def allocations(request):
    """Show every team of the chosen project, coloured green, amber or red by the rules it follows."""
    project = selected_project(request)
    # In the order they were made, so Team 2 comes before Team 10.
    statuses = project_team_statuses(project.teams.order_by('pk'), project.allocation_rules) if project else []
    page = Paginator(statuses, TEAMS_PER_PAGE).get_page(request.GET.get('page'))
    # The warnings cover every team, not only the ones on this page.
    groups = warning_groups(project.teams.order_by('pk'), project.allocation_rules) if project else []
    return render(request, 'allocations.html', {
        'project': project,
        'can_manage': project is not None and project.can_be_managed_by(request.user),
        'projects': Project.objects.all(),
        'statuses': page,
        'warning_groups': groups,
        'warning_total': warning_total(groups),
    })
