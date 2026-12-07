"""Views for creating and listing projects."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from allocations.forms import ProjectForm, ProjectMembersForm
from allocations.models import Project, ProjectTeam
from allocations.services.allocation_runner import run_allocation
from allocations.services.allocation_settings import AllocationSettings
from allocations.services.return_to import page_to_return_to
from allocations.services.team_status import TEAMS_PER_PAGE, team_statuses
from allocations.services.team_warnings import warning_groups, warning_total


@login_required
def project_list(request):
    """List projects. Staff can create them while students only see projects they belong to."""

    user = request.user
    if request.method == 'POST':
        if user.is_student:
            raise PermissionDenied
        form = ProjectForm(request.POST)
        if form.is_valid():
            project = form.save(commit=False)
            project.created_by = request.user
            project.save()
            messages.success(request, 'The project has been created.')
            return redirect('project_detail', project_id=project.pk)
    else:
        form = None if user.is_student else ProjectForm()

    projects = user.member_projects.all() if user.is_student else Project.objects.all()
    projects = projects.select_related('created_by').prefetch_related('members', 'teams')
    projects = projects.order_by('-created_at', 'name')
    return render(request, 'projects/project_list.html', {
        'form': form,
        'projects': projects,
    })


@login_required
def project_detail(request, project_id):
    """Show a creator all project teams, or a member only their own team."""
    project = get_object_or_404(
        Project.objects.select_related('created_by').prefetch_related('members'),
        pk=project_id,
    )
    context = _project_detail_context(project, request.user, pages=request.GET)
    if not context['is_creator'] and not context['is_member'] and context['own_team'] is None:
        raise PermissionDenied

    return render(
        request,
        'projects/project_detail.html',
        context,
    )


def _project_detail_context(project, user, *, project_form=None, members_form=None, pages=None):
    pages = pages or {}
    is_creator = project.created_by == user
    if is_creator:
        project_form = ProjectForm(instance=project) if project_form is None else project_form
        members_form = ProjectMembersForm(project=project) if members_form is None else members_form

    own_team = None
    statuses = ()
    unassigned_members = ()
    groups = ()
    if is_creator:
        # In the order the teams were made, so Team 2 comes before Team 10.
        checked = team_statuses(project.teams.order_by('pk'))
        groups = warning_groups(project.teams.order_by('pk'), AllocationSettings())
        statuses = Paginator(checked, TEAMS_PER_PAGE).get_page(pages.get('page'))
        without_team = project.members.exclude(
            pk__in=project.teams.values('members__pk'),
        ).order_by('first_name', 'last_name', 'id')
        unassigned_members = Paginator(without_team, 10).get_page(pages.get('unassigned'))
    else:
        own_team = ProjectTeam.objects.filter(
            project=project,
            members__pk=user.pk,
        ).distinct().prefetch_related('members').first()

    is_member = project.members.filter(pk=user.pk).exists() or own_team is not None
    return {
        'project': project,
        'is_creator': is_creator,
        'is_member': is_member,
        'project_form': project_form,
        'members_form': members_form,
        'has_teams': project.teams.exists(),
        'member_count': project.members.count(),
        'team_count': project.teams.count(),
        'statuses': statuses,
        'warning_groups': groups,
        'warning_total': warning_total(groups),
        'own_team': own_team,
        'unassigned_members': unassigned_members,
    }


def _project_for_creator(request, project_id):
    project = get_object_or_404(Project, pk=project_id)
    if project.created_by != request.user:
        raise PermissionDenied
    return project


@login_required
@require_POST
def project_update(request, project_id):
    """Update a project's name; only its creator may do so."""
    project = _project_for_creator(request, project_id)
    form = ProjectForm(request.POST, instance=project)
    if form.is_valid():
        form.save()
        messages.success(request, 'The project has been updated.')
        return redirect('project_detail', project_id=project.pk)
    return render(
        request,
        'projects/project_detail.html',
        _project_detail_context(project, request.user, project_form=form),
    )


@login_required
@require_POST
def project_update_members(request, project_id):
    """Update project assignments; only its creator may do so."""
    project = _project_for_creator(request, project_id)
    form = ProjectMembersForm(request.POST, project=project)
    if form.is_valid():
        form.save()
        messages.success(request, 'Users have been added to the project.')
        return redirect('project_detail', project_id=project.pk)
    return render(
        request,
        'projects/project_detail.html',
        _project_detail_context(project, request.user, members_form=form),
    )


@login_required
@require_POST
def project_assign_teams(request, project_id):
    """Assign or regenerate a project's teams, and report how well they follow the policies."""
    project = _project_for_creator(request, project_id)
    existing_teams = project.teams.exists()
    members = list(project.members.all())

    settings = AllocationSettings()
    run = run_allocation(members, settings)
    if not run.succeeded:
        messages.error(request, f'Teams were not assigned: {run.error}')
        return redirect('project_detail', project_id=project.pk)

    # The allocation holds student dicts, so look each one up by email to get the User back.
    users_by_email = {member.email: member for member in members}
    with transaction.atomic():
        project.teams.all().delete()
        for team_name, students in run.allocation.items():
            team = ProjectTeam.objects.create(project=project, name=team_name)
            team.members.add(*(users_by_email[student['email']] for student in students))

    action = 'regenerated' if existing_teams else 'assigned'
    messages.success(request, f'Teams have been {action} for this project.')
    if not run.evaluation.is_valid:
        messages.error(request, 'The allocation breaks a hard condition. Review the teams before using them.')
    groups = warning_groups(project.teams.order_by('pk'), settings)
    if groups:
        messages.warning(
            request,
            f'The teams have {warning_total(groups)} warning(s) across {len(groups)} rule(s). '
            'Open Warnings on this page to see them.',
        )
    if run.search_limited:
        messages.warning(request, 'The allocator reached its search limit.')
    return redirect('project_detail', project_id=project.pk)


@login_required
@require_POST
def project_remove_member(request, project_id, user_id):
    """Remove a user from a project; only its creator may do so."""
    project = _project_for_creator(request, project_id)
    member = get_object_or_404(project.members, pk=user_id)
    project.members.remove(member)
    for team in project.teams.filter(members=member):
        team.members.remove(member)
    messages.success(request, f'{member.username} has been removed from the project.')
    return redirect(page_to_return_to(request, reverse('project_detail', args=[project.pk])))


@login_required
@require_POST
def project_delete(request, project_id):
    """Delete a project; only its creator may do so."""
    project = _project_for_creator(request, project_id)
    project.delete()
    messages.success(request, 'The project has been deleted.')
    return redirect('project_list')
