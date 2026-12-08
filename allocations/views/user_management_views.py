"""Views for managing users: a user's own account, and all users (staff and superusers)."""

from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.db.models.functions import Lower
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from allocations.forms import PasswordForm, ProfileForm, UserCreateForm, UserUpdateForm
from allocations.models import Project, User
from allocations.services.allocation import AllocationError
from allocations.services.amendments import AmendmentError, amend_allocation
from allocations.services.auto_assign import (
    save_placement,
    suggest_team,
    suggestion_code,
)
from allocations.services.project_choice import selected_project
from allocations.services.project_results import project_policies, project_team_statuses
from allocations.services.project_rules import options_for_rules
from allocations.services.return_to import page_to_return_to
from allocations.services.team_status import (
    check_adding,
    current_allocation,
    new_hard_violations,
)

USERS_PER_PAGE = 10

# Sort options shown in the users list: the value in the URL, its label, and the fields to order by.
USER_SORTS = {
    'name': ('Name A to Z', [Lower('first_name'), Lower('last_name')]),
    'username': ('Username A to Z', [Lower('username')]),
}


def superuser_required(view_function):
    """Decorator for views that only superusers may use.

    Users who are not logged in are sent to the log in page. Users who are
    logged in, but are not superusers, get a "403 Forbidden" error.
    """

    @login_required
    def wrapper(request, *args, **kwargs):
        if not request.user.is_superuser:
            raise PermissionDenied
        return view_function(request, *args, **kwargs)

    return wrapper


def staff_required(view_function):
    """Decorator for views that only staff, who allocate students, and superusers may use.

    Works like superuser_required.
    """

    @login_required
    def wrapper(request, *args, **kwargs):
        if request.user.is_student:
            raise PermissionDenied
        return view_function(request, *args, **kwargs)

    return wrapper


# The logged in user's own account

@login_required
def profile(request):
    """Let the logged in user edit their own profile."""
    if request.method == 'POST':
        form = ProfileForm(request.POST, instance=request.user)
        if form.is_valid():
            form.save()
            messages.success(request, 'Your profile has been updated.')
            return redirect('dashboard')
    else:
        form = ProfileForm(instance=request.user)
    return render(request, 'profile.html', {'form': form})


@login_required
def password(request):
    """Let the logged in user change their own password."""
    if request.method == 'POST':
        form = PasswordForm(request.user, request.POST)
        if form.is_valid():
            user = form.save()
            # Changing the password would otherwise log the user out.
            update_session_auth_hash(request, user)
            messages.success(request, 'Your password has been changed.')
            return redirect('dashboard')
    else:
        form = PasswordForm(request.user)
    return render(request, 'password.html', {'form': form})


# Managing users: staff may look and place students, only superusers may change accounts

def search_users(users, query):
    """Keep the users whose username, name or email contains the query."""
    return users.filter(
        Q(username__icontains=query)
        | Q(first_name__icontains=query)
        | Q(last_name__icontains=query)
        | Q(email__icontains=query)
    )


@staff_required
def user_list(request):
    """Show all users, a page at a time, optionally searched, filtered and sorted."""
    users = User.objects.prefetch_related('member_projects')
    query = request.GET.get('q', '').strip()
    if query:
        users = search_users(users, query)

    chosen = request.GET.get('project', '')
    project = Project.objects.filter(pk=chosen).first() if chosen.isdecimal() else None
    if project:
        users = users.filter(member_projects=project)

    show = request.GET.get('team', '')
    if show == 'none':
        users = users.filter(is_staff=False, is_superuser=False)
        if project:
            users = users.exclude(project_teams__project=project)
        else:
            users = users.filter(project_teams__isnull=True)

    sort = request.GET.get('sort', 'name')
    if sort not in USER_SORTS:
        sort = 'name'
    # The id is a final tie-breaker, so users that sort equally always keep the same order.
    users = users.order_by(*USER_SORTS[sort][1], 'id')
    paginator = Paginator(users, USERS_PER_PAGE)
    page = paginator.get_page(request.GET.get('page'))
    return render(request, 'user_list.html', {
        'project': project,
        'projects': Project.objects.all(),
        'page': page,
        'query': query,
        'show': show,
        'sort': sort,
        'sort_options': [(key, label) for key, (label, _) in USER_SORTS.items()],
    })


@staff_required
def user_detail(request, user_id):
    """Show the details of a single user, and their team in each of their projects."""
    # Templates already use the name "user" for the logged in user,
    # so the user being shown is called "shown_user" instead.
    shown_user = get_object_or_404(User, id=user_id)
    memberships = []
    for project in shown_user.member_projects.select_related('created_by'):
        statuses = project_team_statuses(project.teams.order_by('pk'), project.allocation_rules)
        own = [status for status in statuses if shown_user in status.team.members.all()]
        memberships.append((project, own[0] if own else None, project.can_be_managed_by(request.user)))
    return render(request, 'user_detail.html', {
        'shown_user': shown_user,
        'memberships': memberships,
        'back_url': page_to_return_to(request, reverse('user_list')),
    })


@superuser_required
def user_create(request):
    """Create a new user."""
    if request.method == 'POST':
        form = UserCreateForm(request.POST)
        if form.is_valid():
            new_user = form.save()
            messages.success(request, f'User {new_user.username} has been created.')
            return redirect('user_detail', user_id=new_user.id)
    else:
        form = UserCreateForm()
    return render(request, 'user_form.html', {'form': form, 'title': 'Create user'})


@superuser_required
def user_update(request, user_id):
    """Update the details of an existing user."""
    shown_user = get_object_or_404(User, id=user_id)
    if request.method == 'POST':
        form = UserUpdateForm(request.POST, instance=shown_user)
        if form.is_valid():
            form.save()
            messages.success(request, f'User {shown_user.username} has been updated.')
            return redirect('user_detail', user_id=shown_user.id)
    else:
        form = UserUpdateForm(instance=shown_user)
    return render(request, 'user_form.html', {'form': form, 'title': 'Update user', 'shown_user': shown_user})


@superuser_required
def user_delete(request, user_id):
    """Ask for confirmation, then delete a user."""
    shown_user = get_object_or_404(User, id=user_id)
    if shown_user == request.user:
        messages.error(request, 'You cannot delete your own account.')
        return redirect('user_detail', user_id=shown_user.id)
    if request.method == 'POST':
        shown_user.delete()
        messages.success(request, f'User {shown_user.username} has been deleted.')
        return redirect('user_list')
    return render(request, 'user_confirm_delete.html', {'shown_user': shown_user})


@staff_required
def user_move(request, user_id):
    """Show the project's teams, and move the student to the one chosen (or add them, if they have no team)."""
    shown_user = get_object_or_404(User, id=user_id)
    project = selected_project(request)
    back_url = page_to_return_to(request, reverse('user_detail', args=[shown_user.id]))
    current_team = shown_user.project_teams.filter(project=project).first()
    if current_team is None and not shown_user.is_student:
        messages.error(request, 'Staff accounts cannot be placed in a team.')
        return redirect(back_url)
    if project is None or not project.members.filter(pk=shown_user.pk).exists():
        messages.error(request, 'Add this user to the project before placing them in a team.')
        return redirect(back_url)
    teams = project.teams.order_by('pk')
    policies = project_policies(project.allocation_rules)

    adding = current_team is None
    action, past = ('Add', 'added') if adding else ('Move', 'moved')
    context = {
        'shown_user': shown_user,
        'project': project,
        'statuses': project_team_statuses(teams, project.allocation_rules),
        'current_team': current_team,
        'action': action,
        'past': past,
        'back_url': back_url,
    }
    if request.method == 'POST':
        chosen = request.POST.get('team', '')
        if not chosen.isdecimal():
            raise Http404
        target = get_object_or_404(teams, id=chosen)
        try:
            if adding:
                outcome = check_adding(shown_user, target.name, teams, policies)
            else:
                outcome = amend_allocation(current_allocation(teams), shown_user.email, target.name, policies)
        except AmendmentError as error:
            messages.error(request, str(error))
            return redirect(back_url)

        # A change that breaks a new hard rule is blocked, unless "anyway" was pressed.
        hard_problems = new_hard_violations(outcome)
        if hard_problems and request.POST.get('force') != '1':
            context.update(blocked_team=target, problems=hard_problems)
            return render(request, 'user_move.html', context)

        with transaction.atomic():
            if current_team is not None:
                current_team.members.remove(shown_user)
            target.members.add(shown_user)
        for violation in outcome.new_violations:
            messages.warning(request, violation.message)
        done = f'{past.capitalize()} {shown_user.get_full_name()} to {target.name}'
        if hard_problems:
            messages.warning(request, f'{done} anyway. The allocation is no longer valid.')
        else:
            messages.success(request, f'{done}.')
        return redirect(back_url)

    return render(request, 'user_move.html', context)


@staff_required
def user_auto_assign(request, user_id):
    """Suggest a team for a student who has none, and save it when confirmed."""
    shown_user = get_object_or_404(User, id=user_id)
    project = selected_project(request)
    back_url = page_to_return_to(request, reverse('user_detail', args=[shown_user.id]))
    if project is None or not project.members.filter(pk=shown_user.pk).exists():
        messages.error(request, 'Add this user to the project before placing them in a team.')
        return redirect(back_url)
    if shown_user.project_teams.filter(project=project).exists() or not shown_user.is_student:
        messages.error(request, 'Only a student without a team can be assigned.')
        return redirect(back_url)
    try:
        team, movers = suggest_team(shown_user, project)
    except AllocationError as error:
        messages.error(request, str(error))
        return redirect(back_url)

    # The suggestion is only saved if it is still the one that was shown.
    plan = suggestion_code(team, movers)
    if request.method == 'POST':
        if request.POST.get('plan') == plan:
            team = save_placement(shown_user, project, team, movers)
            messages.success(request, f'Added {shown_user.get_full_name()} to {team.name}.')
            if team.members.count() < options_for_rules(project.allocation_rules).min_team_size:
                messages.warning(request, f'{team.name} still has too few students.')
            return redirect(back_url)
        messages.warning(request, 'The teams have changed. Check the new suggestion.')

    moving = [(member, member.project_teams.filter(project=project).first()) for member in movers]
    context = {'shown_user': shown_user, 'project': project, 'team': team, 'moving': moving, 'plan': plan, 'back_url': back_url}
    return render(request, 'user_auto_assign.html', context)
