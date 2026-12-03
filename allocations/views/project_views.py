"""Views for creating and listing projects."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from allocations.forms import ProjectForm, ProjectMembersForm
from allocations.models import Project


@login_required
def project_list(request):
    """List projects and allow signed-in users to create one."""
    if request.method == 'POST':
        form = ProjectForm(request.POST)
        if form.is_valid():
            project = form.save(commit=False)
            project.created_by = request.user
            project.save()
            messages.success(request, 'The project has been created.')
            return redirect('project_detail', project_id=project.pk)
    else:
        form = ProjectForm()

    projects = Project.objects.select_related('created_by').order_by('-created_at', 'name')
    return render(request, 'projects/project_list.html', {
        'form': form,
        'projects': projects,
    })


@login_required
def project_detail(request, project_id):
    """Show project details and its assigned users."""
    project = get_object_or_404(
        Project.objects.select_related('created_by').prefetch_related('members'),
        pk=project_id,
    )
    is_creator = project.created_by == request.user
    return render(request, 'projects/project_detail.html', {
        'project': project,
        'is_creator': is_creator,
        'is_member': project.members.filter(pk=request.user.pk).exists(),
        'project_form': ProjectForm(instance=project) if is_creator else None,
        'members_form': ProjectMembersForm(project=project) if is_creator else None,
    })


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
    return render(request, 'projects/project_detail.html', {
        'project': project,
        'is_creator': True,
        'is_member': project.members.filter(pk=request.user.pk).exists(),
        'project_form': form,
        'members_form': ProjectMembersForm(project=project),
    })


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
    return render(request, 'projects/project_detail.html', {
        'project': project,
        'is_creator': True,
        'is_member': project.members.filter(pk=request.user.pk).exists(),
        'project_form': ProjectForm(instance=project),
        'members_form': form,
    })


@login_required
@require_POST
def project_remove_member(request, project_id, user_id):
    """Remove a user from a project; only its creator may do so."""
    project = _project_for_creator(request, project_id)
    member = get_object_or_404(project.members, pk=user_id)
    project.members.remove(member)
    messages.success(request, f'{member.username} has been removed from the project.')
    return redirect('project_detail', project_id=project.pk)


@login_required
@require_POST
def project_delete(request, project_id):
    """Delete a project; only its creator may do so."""
    project = _project_for_creator(request, project_id)
    project.delete()
    messages.success(request, 'The project has been deleted.')
    return redirect('project_list')
