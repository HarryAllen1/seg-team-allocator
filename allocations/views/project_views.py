"""Views for creating and listing projects."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render

from allocations.forms import ProjectForm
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
            return redirect('project_list')
    else:
        form = ProjectForm()

    projects = Project.objects.select_related('created_by').order_by('-created_at', 'name')
    return render(request, 'projects/project_list.html', {
        'form': form,
        'projects': projects,
    })
