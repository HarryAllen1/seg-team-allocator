"""Adding students to a project, and removing everyone from it."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models.functions import Lower
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import urlencode
from django.views.decorators.http import require_POST

from allocations.models import User
from allocations.views.project_views import _project_for_creator
from allocations.views.user_management_views import search_users

STUDENTS_PER_PAGE = 10


def numbers(values):
    """Turn the ids sent by a form into a set of numbers."""
    return {int(value) for value in values if value.isdigit()}


@login_required
def project_add_users(request, project_id):
    """Tick students, a page at a time or all at once, then add them to the project.

    The ticks are kept in the session, so they are not lost when changing page or searching.
    """
    project = _project_for_creator(request, project_id)
    url = reverse('project_add_users', args=[project.pk])
    key = f'ticked_for_project_{project.pk}'

    # The accounts that are not in the project yet.
    others = User.objects.exclude(pk__in=project.members.values('pk')).order_by(
        Lower('first_name'), Lower('last_name'), 'id'
    )
    students = others.filter(is_staff=False, is_superuser=False)

    if request.method == 'POST':
        # Update the remembered ticks with the boxes on the page that was sent.
        ticked = set(request.session.get(key, []))
        ticked -= numbers(request.POST.getlist('shown'))
        ticked |= numbers(request.POST.getlist('members'))

        action = request.POST.get('action')
        if action == 'select_all':
            ticked = set(students.values_list('pk', flat=True))
        elif action == 'clear':
            ticked = set()
        elif action == 'add':
            chosen = list(students.filter(pk__in=ticked))
            if chosen:
                project.members.add(*chosen)
                request.session.pop(key, None)
                messages.success(request, f'Added {len(chosen)} to {project.name}.')
                return redirect(url)
            messages.error(request, 'No users were added. Tick at least one student.')

        request.session[key] = list(ticked)
        page_number = request.POST.get('page') or request.POST.get('current_page', 1)
        return redirect(f'{url}?{urlencode({"q": request.POST.get("q", ""), "page": page_number})}')

    if not request.GET:
        # A fresh visit starts with nothing ticked.
        request.session.pop(key, None)

    query = request.GET.get('q', '').strip()
    found = search_users(students, query) if query else students
    ticked = set(request.session.get(key, []))
    return render(request, 'projects/add_users.html', {
        'project': project,
        'page': Paginator(found, STUDENTS_PER_PAGE).get_page(request.GET.get('page')),
        'query': query,
        'ticked': ticked,
        'student_count': students.count(),
        # Listed for information only, without tick boxes.
        'staff_accounts': others.exclude(is_staff=False, is_superuser=False),
    })


@login_required
@require_POST
def project_remove_all_members(request, project_id):
    """Remove every member from a project, together with its teams."""
    project = _project_for_creator(request, project_id)
    with transaction.atomic():
        project.teams.all().delete()
        project.members.clear()
    messages.success(request, f'Everyone has been removed from {project.name}.')
    return redirect('project_detail', project_id=project.pk)
