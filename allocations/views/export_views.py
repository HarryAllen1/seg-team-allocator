"""Views for exporting the csv."""

from django.http import HttpResponse

from allocations.csv_processing import write_csv
from allocations.models import User
from allocations.views.user_management_views import staff_required


def allocation_rows():
    """Return one (first_name, last_name, email, team) row per imported student."""
    students = User.objects.filter(is_staff=False, is_superuser=False).values_list('first_name', 'last_name', 'email')
    return [(first_name, last_name, email, '') for first_name, last_name, email in students]


@staff_required
def export_allocation(request):
    """Download the exported csv."""
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = 'attachment; filename="output.csv"'
    write_csv(response, allocation_rows())
    return response