from django.urls import reverse

from allocations.models import User

PASSWORD = 'Allocation123'

STUDENT_NAMES = (
    ('Vivash', 'Pitroda'),
    ('Harry', 'Allen'),
    ('Acelya', 'Oksuz'),
    ('Maylin', 'Kottarathil'),
    ('Ssuhaan', 'Jaiin'),
    ('John', 'Doe'),
    ('Jane', 'Doe'),
    ('Alex', 'Smith'),
)


def create_user(username='johndoe', first_name='John', last_name='Doe', is_superuser=False):
    """Create a user with the given details and the password PASSWORD."""
    return User.objects.create_user(
        username=username,
        first_name=first_name,
        last_name=last_name,
        email=f'{username}@example.org',
        password=PASSWORD,
        is_superuser=is_superuser,
    )


def create_superuser():
    """Create the superuser Jane Doe, as in the seed command."""
    return create_user('janedoe', 'Jane', 'Doe', is_superuser=True)


def rules_form_data(**changes):
    """Return the data of a valid allocation rules form, teams of 4 to 5, with the given fields changed."""
    return {
        'min_team_size': 4,
        'max_team_size': 5,
        'gender_mode': 'soft',
        'gender_aim': 'pairing',
        'gender_priority': 2,
        'ethnicity_mode': 'soft',
        'ethnicity_aim': 'diversity',
        'ethnicity_min_categories': 2,
        'ethnicity_priority': 3,
        'workload_mode': 'soft',
        'workload_aim': 'similarity',
        'workload_max_categories': 1,
        'workload_priority': 4,
        'commitment_mode': 'hard',
        'commitment_aim': 'similarity',
        'commitment_max_categories': 1,
        'c_score_mode': 'ignore',
        **changes,
    }


def create_staff():
    """Create a member of staff who is not a superuser."""
    user = create_user('staff', 'Sam', 'Staff')
    user.is_staff = True
    user.save()
    return user


def logged_in_user_id(client):
    """Return the id of the user logged in on a test client, or None."""
    user_id = client.session.get('_auth_user_id')
    if user_id is None:
        return None
    return int(user_id)


def log_in_url_for(url):
    """Return the log in URL that @login_required redirects to from url."""
    return f"{reverse('log_in')}?next={url}"


def messages_in(response):
    """Return the texts of the messages shown in a response."""
    return [str(message) for message in response.context['messages']]
