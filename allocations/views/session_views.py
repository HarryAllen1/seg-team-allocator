"""Views for starting and ending a session: logging in and logging out."""

from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.db.models import Avg
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from allocations.forms import LogInForm, StudentRegistrationForm
from allocations.models import Team, User


def home(request):
    """Show the home page, or the dashboard if the user is logged in."""
    if request.user.is_authenticated:
        return redirect('dashboard')
    return render(request, 'home.html')


def log_in(request):
    """Show the log in form and log the user in."""
    if request.user.is_authenticated:
        return redirect('dashboard')
    if request.method == 'POST':
        form = LogInForm(request, data=request.POST)
        if form.is_valid():
            login(request, form.get_user())
            return redirect('dashboard')
    else:
        form = LogInForm(request)
    return render(request, 'log_in.html', {'form': form})


def register(request):
    """Create a student account and sign the student in."""
    if request.user.is_authenticated:
        return redirect('dashboard')
    if request.method == 'POST':
        form = StudentRegistrationForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            return redirect('dashboard')
    else:
        form = StudentRegistrationForm()
    return render(request, 'register.html', {'form': form})


@require_POST
def log_out(request):
    """Log the user out. Only POST requests are allowed (see base.html)."""
    logout(request)
    return redirect('home')


@login_required
def dashboard(request):
    """Show staff the cohort statistics, and a student their own team."""
    user = request.user
    if not (user.is_staff or user.is_superuser):
        team = user.teams.first()
        return render(request, 'dashboard.html', {
            'is_student': True,
            'team': team,
            'members': team.members.all() if team else [],
        })

    students = User.objects.filter(is_staff=False, is_superuser=False)

    context = {
        'student_count': students.count(),
        'average_c_score': students.aggregate(avg=Avg('c_score'))['avg'],
        'missing_c_score': students.filter(c_score__isnull=True).count(),
        'team_count': Team.objects.count(),
        'gender_counts': [
            (label, students.filter(gender=value).count())
            for value, label in User.Gender.choices
        ],
        'ethnicity_counts': [
            (label, students.filter(ethnicity=value).count())
            for value, label in User.Ethnicity.choices
        ],
    }
    return render(request, 'dashboard.html', context)