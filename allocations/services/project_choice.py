"""Work out which project staff are looking at, as picked in the project dropdown."""

from allocations.models import Project


def selected_project(request):
    """Return the project picked in the dropdown, or else the first one. None if there are none."""
    chosen = request.GET.get('project', '')
    if chosen.isdigit():
        # Kept in the session, so the choice is remembered between pages.
        request.session['project_id'] = int(chosen)
    picked = Project.objects.filter(pk=request.session.get('project_id')).first()
    return picked or Project.objects.first()
