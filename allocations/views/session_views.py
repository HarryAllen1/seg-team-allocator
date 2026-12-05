"""Views for starting and ending a session: logging in and logging out."""

from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.db.models import Avg
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from allocations.forms import LogInForm, StudentRegistrationForm
from allocations.models import Project, User
from allocations.services.project_choice import selected_project
from allocations.services.return_to import page_to_return_to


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
            return redirect(page_to_return_to(request, reverse('dashboard')))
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
    """Show staff the statistics of one project, and a student their team in each of theirs."""
    user = request.user
    if user.is_student:
        # One card for each project: the project and the student's team in it, if they have one.
        cards = []
        for project in user.member_projects.all():
            cards.append((project, user.project_teams.filter(project=project).first()))
        return render(request, 'dashboard.html', {'cards': cards})

    project = selected_project(request)
    members = project.members.all() if project else User.objects.none()
    students = members.filter(is_staff=False, is_superuser=False)

    context = {
        'project': project,
        'projects': Project.objects.all(),
        'student_count': students.count(),
        'average_c_score': students.aggregate(avg=Avg('c_score'))['avg'],
        'missing_c_score': students.filter(c_score__isnull=True).count(),
        'team_count': project.teams.count() if project else 0,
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