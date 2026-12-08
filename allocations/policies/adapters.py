"""Convert other parts of the system's data - i.e. the allocator - into the format the policies take."""

from allocations.services.team_names import team_names

STUDENT_FIELDS = ("first_name", "last_name", "email", "gender", "c_score", "ethnicity", "committed", "workload")


def student_to_dict(student):
    """Turn any object with the student fields into the dict the policies use."""
    return {field: getattr(student, field) for field in STUDENT_FIELDS}


def teams_to_allocation(teams):
    """Turn a sequence of teams (each a sequence of students) into a named allocation.

    Teams receive unique adjective-animal names in the order given.
    """
    return {
        name: [student_to_dict(student) for student in team]
        for name, team in zip(team_names(len(teams)), teams)
    }