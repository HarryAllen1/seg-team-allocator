"""Views for looking at the allocation: the saved teams and whether they follow the rules."""

from django.shortcuts import render

from allocations.services.team_status import team_statuses
from allocations.views.user_management_views import superuser_required


@superuser_required
def allocations(request):
    """Show every team, coloured green, amber or red by how well it follows the rules."""
    return render(request, 'allocations.html', {'statuses': team_statuses()})
