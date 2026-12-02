"""Views for managing users: a user's own account, and all users (superusers only)."""

from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render

from allocations.forms import PasswordForm, ProfileForm, UserCreateForm, UserUpdateForm
from allocations.models import Team, User
from allocations.services.amendments import AmendmentError, amend_allocation
from allocations.services.team_status import (
    POLICIES,
    check_adding,
    current_allocation,
    team_statuses,
)

USERS_PER_PAGE = 10

# Sort options shown in the users list: the value in the URL, its label, and the fields to order by.
USER_SORTS = {
    'username': ('Username A to Z', ['username']),
    '-username': ('Username Z to A', ['-username']),
    'name': ('Name A to Z', ['last_name', 'first_name']),
    '-name': ('Name Z to A', ['-last_name', '-first_name']),
    'email': ('Email A to Z', ['email']),
    '-email': ('Email Z to A', ['-email']),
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


# Managing users (superusers only)

@superuser_required
def user_list(request):
    """Show a list of users, a page at a time, optionally searched and sorted."""
    users = User.objects.all()
    query = request.GET.get('q', '').strip()
    if query:
        users = users.filter(
            Q(username__icontains=query)
            | Q(first_name__icontains=query)
            | Q(last_name__icontains=query)
            | Q(email__icontains=query)
        )
    sort = request.GET.get('sort', 'name')
    if sort not in USER_SORTS:
        sort = 'name'
    # The id is a final tie-breaker, so users that sort equally always keep the same order.
    users = users.order_by(*USER_SORTS[sort][1], 'id')
    paginator = Paginator(users, USERS_PER_PAGE)
    page = paginator.get_page(request.GET.get('page'))
    return render(request, 'user_list.html', {
        'page': page,
        'query': query,
        'sort': sort,
        'sort_options': [(key, label) for key, (label, _) in USER_SORTS.items()],
    })


@superuser_required
def user_detail(request, user_id):
    """Show the details of a single user."""
    # Templates already use the name "user" for the logged in user,
    # so the user being shown is called "shown_user" instead.
    shown_user = get_object_or_404(User, id=user_id)
    return render(request, 'user_detail.html', {'shown_user': shown_user})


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
    return render(request, 'user_form.html', {'form': form, 'title': 'Update user'})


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


@superuser_required
def user_move(request, user_id):
    """Show the teams, and move the student to the one chosen (or add them, if they have no team)."""
    shown_user = get_object_or_404(User, id=user_id)
    current_team = shown_user.teams.first()
    if current_team is None and (shown_user.is_staff or shown_user.is_superuser):
        messages.error(request, 'Staff accounts cannot be placed in a team.')
        return redirect('user_detail', user_id=shown_user.id)

    adding = current_team is None
    action, past = ('Add', 'added') if adding else ('Move', 'moved')
    context = {
        'shown_user': shown_user,
        'statuses': team_statuses(),
        'current_team': current_team,
        'action': action,
        'past': past,
    }
    if request.method == 'POST':
        target = get_object_or_404(Team, id=request.POST.get('team'))
        try:
            if adding:
                outcome = check_adding(shown_user, target.name)
            else:
                outcome = amend_allocation(current_allocation(), shown_user.email, target.name, POLICIES)
        except AmendmentError as error:
            messages.error(request, str(error))
            return redirect('user_detail', user_id=shown_user.id)

        # A change that makes the allocation invalid is blocked, unless "anyway" was pressed.
        breaks_hard_rule = bool(outcome.warning and outcome.new_violations)
        if breaks_hard_rule and request.POST.get('force') != '1':
            context.update(blocked_team=target, problems=outcome.new_violations)
            return render(request, 'user_move.html', context)

        with transaction.atomic():
            if current_team is not None:
                current_team.members.remove(shown_user)
            target.members.add(shown_user)
        for violation in outcome.new_violations:
            messages.warning(request, violation.message)
        done = f'{past.capitalize()} {shown_user.get_full_name()} to {target.name}'
        if breaks_hard_rule:
            messages.warning(request, f'{done} anyway. The allocation is no longer valid.')
        else:
            messages.success(request, f'{done}.')
        return redirect('user_detail', user_id=shown_user.id)

    return render(request, 'user_move.html', context)
