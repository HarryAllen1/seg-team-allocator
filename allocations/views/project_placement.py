# apply a late placement to the selected project

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_POST

from allocations.models import Project
from allocations.services.allocation import AllocationError
from allocations.services.late_allocation import allocate_late_student
from allocations.services.project_rules import options_for_rules

from .project_transactions import ProjectAllocationState, retry_project_write


@login_required
@require_POST
@retry_project_write
def place_member(request, project_id, user_id, *, notify):
    project = get_object_or_404(Project, pk=project_id)
    if request.user.is_student or request.user.pk != project.created_by_id:
        raise PermissionDenied
    destination = redirect('project_detail', project_id=project.pk)
    state = ProjectAllocationState(project)
    member = next((student for student in state.members if student.pk == user_id), None)
    if member is None:
        raise Http404
    if project.allocation_rules is None or not state.teams:
        notify(messages.ERROR, 'Save project rules and assign the initial teams before placing a late joiner.')
        return destination
    if any(member in roster for roster in state.rosters):
        notify(messages.INFO, 'This member already has a project team.')
        return destination
    try:
        options = options_for_rules(project.allocation_rules)
        result = allocate_late_student(state.rosters, member, options)
    except AllocationError as error:
        notify(messages.ERROR, str(error))
        return destination

    with state.save_if_current():
        assigned_team, moved = _save_placement(project, member, state.teams, state.rosters, result)
    notify(messages.SUCCESS, f'{member.get_full_name()} joined {assigned_team.name}. Existing students moved: {moved}.')
    return destination


def _save_placement(project, member, teams, rosters, result):
    names = {team.name for team in teams}
    next_number = 1
    for _ in result.teams[len(teams):]:
        while f'Team {next_number}' in names:
            next_number += 1
        team = project.teams.create(name=f'Team {next_number}')
        teams.append(team)
        names.add(team.name)
        rosters.append([])
    moved = 0
    for team, before, after in zip(teams, rosters, result.teams, strict=True):
        old_ids = {user.pk for user in before}
        new_ids = {user.pk for user in after}
        if not new_ids:
            team.delete()
        elif old_ids != new_ids:
            team.members.set(new_ids)
        moved += len(old_ids - new_ids)
        if member.pk in new_ids:
            assigned_team = team
    return assigned_team, moved
