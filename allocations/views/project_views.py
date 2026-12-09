"""Views for creating, listing and changing projects."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_POST

from allocations.forms import ProjectForm
from allocations.models import Project, ProjectTeam
from allocations.project_allocation_form import ProjectAllocationSettingsForm
from allocations.services.project_choice import selected_project
from allocations.services.project_results import (
    project_team_statuses,
    run_project_allocation,
)
from allocations.services.return_to import page_to_return_to
from allocations.services.team_status import TEAMS_PER_PAGE
from allocations.services.team_warnings import warning_groups, warning_total
from allocations.views.project_transactions import (
    ProjectAllocationState,
    project_write,
    retry_project_write,
)
from allocations.views.user_management_views import staff_required


@login_required
def project_list(request):
    """List projects, with the one staff are working in first. Students only see projects they belong to."""
    user = request.user
    current = None if user.is_student else selected_project(request)
    projects = user.member_projects.all() if user.is_student else Project.objects.all()
    projects = projects.select_related('created_by').prefetch_related('members', 'teams')
    projects = projects.order_by('-created_at', 'name')
    return render(request, 'projects/project_list.html', {
        'current': current,
        'can_manage': current is not None and current.can_be_managed_by(user),
        'has_teams': current is not None and current.teams.exists(),
        'projects': [project for project in projects if project != current],
    })


@staff_required
def project_create(request):
    """Ask for a new project's name and rules, then go on to adding its students."""
    data = request.POST if request.method == 'POST' else None
    project_form = ProjectForm(data)
    rules_form = ProjectAllocationSettingsForm(data, settings=None)
    if request.method == 'POST' and project_form.is_valid() and rules_form.is_valid():
        project = project_form.save(commit=False)
        project.created_by = request.user
        project.allocation_rules = rules_form.settings
        project.save()
        request.session['project_id'] = project.pk
        messages.success(request, f'{project.name} has been created. Now add its students.')
        return redirect('project_add_users', project_id=project.pk)
    return render(request, 'projects/project_create.html', {'project_form': project_form, 'rules_form': rules_form})


@login_required
def project_detail(request, project_id):
    """Show the creator or a superuser all project teams, or a member only their own team."""
    project = get_object_or_404(
        Project.objects.select_related('created_by').prefetch_related('members'),
        pk=project_id,
    )
    context = _project_detail_context(project, request.user, pages=request.GET)
    if not context['can_manage'] and not context['is_member'] and context['own_team'] is None:
        raise PermissionDenied
    request.session['project_id'] = project.pk

    return render(
        request,
        'projects/project_detail.html',
        context,
    )


def _project_detail_context(project, user, *, project_form=None, pages=None):
    pages = pages or {}
    can_manage = project.can_be_managed_by(user)
    if can_manage:
        project_form = ProjectForm(instance=project) if project_form is None else project_form

    own_team = None
    statuses = ()
    unassigned_members = ()
    groups = ()
    if can_manage:
        # Keep team creation order across pages.
        checked = project_team_statuses(project.teams.order_by('pk'), project.allocation_rules)
        statuses = Paginator(checked, TEAMS_PER_PAGE).get_page(pages.get('page'))
        groups = warning_groups(project.teams.order_by('pk'), project.allocation_rules)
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
        'can_manage': can_manage,
        'can_assign_teams': can_manage and (not user.is_student or project.allocation_rules is None),
        'is_member': is_member,
        'project_form': project_form,
        'has_teams': project.teams.exists(),
        'member_count': project.members.count(),
        'team_count': project.teams.count(),
        'statuses': statuses,
        'warning_groups': groups,
        'warning_total': warning_total(groups),
        'own_team': own_team,
        'unassigned_members': unassigned_members,
    }


def _project_for_manager(request, project_id, *, for_update=False):
    projects = Project.objects.select_for_update() if for_update else Project.objects.all()
    project = get_object_or_404(projects, pk=project_id)
    if not project.can_be_managed_by(request.user):
        raise PermissionDenied
    return project


@login_required
@require_POST
@project_write
def project_update(request, project_id, *, notify):
    """Update a project's name; only its creator or a superuser may do so."""
    project = _project_for_manager(request, project_id, for_update=True)
    form = ProjectForm(request.POST, instance=project)
    if form.is_valid():
        form.save(commit=False).save(update_fields=['name'])
        notify(messages.SUCCESS, 'The project has been updated.')
        return redirect('project_detail', project_id=project.pk)
    return render(
        request,
        'projects/project_detail.html',
        _project_detail_context(project, request.user, project_form=form),
    )


@login_required
@require_http_methods(['GET', 'HEAD', 'POST'])
@project_write
def project_allocation_settings(request, project_id, *, notify):
    # let the staff creator or a superuser configure allocation rules
    if request.user.is_student:
        raise PermissionDenied
    project = _project_for_manager(request, project_id, for_update=request.method == 'POST')
    form = ProjectAllocationSettingsForm(
        request.POST if request.method == 'POST' else None,
        settings=project.allocation_rules,
    )
    if request.method == 'POST' and form.is_valid():
        project.allocation_rules = form.settings
        project.save(update_fields=['allocation_rules'])
        notify(messages.SUCCESS, 'Allocation settings saved. Regenerate the teams to apply them.')
        return redirect('project_detail', project_id=project.pk)
    return render(request, 'projects/project_allocation_settings.html', {'project': project, 'form': form})


@login_required
@require_POST
@retry_project_write
def project_assign_teams(request, project_id, *, notify):
    """Assign or regenerate a project's teams, and report how well they follow the policies."""
    project = _project_for_manager(request, project_id)
    if project.allocation_rules is not None and request.user.is_student:
        raise PermissionDenied
    state = ProjectAllocationState(project)
    run = run_project_allocation(state.members, project.allocation_rules)
    if not run.succeeded:
        notify(messages.ERROR, f'Teams were not assigned: {run.error}')
        return redirect('project_detail', project_id=project.pk)

    # The allocation holds student dicts, so look each one up by email to get the User back.
    users_by_email = {member.email: member for member in state.members}
    with state.save_if_current():
        project.teams.all().delete()
        for team_name, students in run.allocation.items():
            team = ProjectTeam.objects.create(project=project, name=team_name)
            team.members.add(*(users_by_email[student['email']] for student in students))

    action = 'regenerated' if state.teams else 'assigned'
    notify(messages.SUCCESS, f'Teams have been {action} for this project.')
    if run.evaluation is not None and not run.evaluation.is_valid:
        notify(messages.ERROR, 'The allocation breaks a hard condition. Review the teams before using them.')
    groups = warning_groups(project.teams.order_by('pk'), project.allocation_rules)
    if groups:
        notify(
            messages.WARNING,
            f'The teams have {warning_total(groups)} warning(s) across {len(groups)} rule(s). '
            'Open Warnings on this page to see them.',
        )
    if run.warnings:
        notify(messages.WARNING, f'The allocation has {len(run.warnings)} warning(s): {" ".join(run.warnings)}')
    if run.search_limited:
        notify(messages.WARNING, 'The allocator reached its search limit.')
    return redirect('project_detail', project_id=project.pk)


@login_required
@require_POST
@project_write
def project_remove_member(request, project_id, user_id, *, notify):
    """Remove a user from a project; only its creator or a superuser may do so."""
    project = _project_for_manager(request, project_id, for_update=True)
    member = get_object_or_404(project.members, pk=user_id)
    project.members.remove(member)
    for team in project.teams.filter(members=member):
        team.members.remove(member)
    notify(messages.SUCCESS, f'{member.username} has been removed from the project.')
    return redirect(page_to_return_to(request, reverse('project_detail', args=[project.pk])))


@login_required
@require_POST
@project_write
def project_delete(request, project_id, *, notify):
    """Delete a project; only its creator or a superuser may do so."""
    project = _project_for_manager(request, project_id, for_update=True)
    project.delete()
    notify(messages.SUCCESS, 'The project has been deleted.')
    return redirect('project_list')