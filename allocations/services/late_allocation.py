"""put one late student in an existing allocation without rebuilding the entire cohort's allocations"""

from collections.abc import Iterable
from functools import partial
from itertools import chain

from allocations.models import User
from allocations.services.allocation import (
    DEFAULT_ALLOCATION_OPTIONS,
    MAX_STUDENTS,
    AllocationError,
    AllocationOptions,
    AllocationResult,
    build_allocation_result,
    count_genders,
    normalized_email,
    team_cost,
    validate_options,
    validate_students,
)


def allocate_late_student(
    teams: Iterable[Iterable[User]],
    student: User,
    options: AllocationOptions = DEFAULT_ALLOCATION_OPTIONS,
) -> AllocationResult:
    """put a student into a valid allocation using the same options

    keep existing teams in the same order
    if a new team is needed then one student is moved at a time and each move is scored
    the original allocation is left unchanged
    allocationerror is raised if there is no allocation possible to meet the rules given
    """
    options = validate_options(options)
    try:
        rosters = [list(team) for team in teams]
    except TypeError:
        raise AllocationError('provide existing teams as collections of students') from None

    validate_students([student], require_c_score=options.use_c_score)
    if sum(map(len, rosters)) >= MAX_STUDENTS:
        raise AllocationError(f'A cohort can contain at most {MAX_STUDENTS} students.')
    email = normalized_email(student)
    for member in chain.from_iterable(rosters):
        if normalized_email(member) == email:
            raise AllocationError(f'Duplicate student email: {email}.')
        if student.pk is not None and member.pk == student.pk:
            raise AllocationError('this user appears more than once in the allocation')

    gender_counts = None
    if options.use_gender:
        gender_counts = count_genders(chain(chain.from_iterable(rosters), (student,)))
    cost = partial(team_cost, options=options, cohort_gender_counts=gender_counts)
    eligible = [
        index for index, team in enumerate(rosters)
        if options.commitment_mode != 'hard' or team[0].committed == student.committed
    ]

    vacancies = [index for index in eligible if len(rosters[index]) < options.max_team_size]
    if vacancies:
        def placement_cost(index):
            before_high, before_low = cost(rosters[index])
            after_high, after_low = cost([*rosters[index], student])
            return after_high - before_high, after_low - before_low

        rosters[min(vacancies, key=placement_cost)].append(student)
    else:
        _form_new_team(rosters, eligible, student, options, cost)
    return build_allocation_result(rosters, options, gender_counts, search_limited=False)


def _form_new_team(rosters, eligible, student, options, cost):
    needed = options.min_team_size - 1
    # every team is full, each team can give this many students and remain valid
    spare = options.max_team_size - options.min_team_size
    if needed > len(eligible) * spare:
        raise AllocationError(
            f'Cannot place this student in teams of {options.min_team_size} to {options.max_team_size} '
            'under the current policies.'
        )
    if needed == 0:
        rosters.append([student])
        return

    donor_limit = (needed + spare - 1) // spare
    used_donors = set()
    new_team = [student]
    for _ in range(needed):
        donors = eligible if len(used_donors) < donor_limit else used_donors
        moves = _score_each_move(rosters, donors, new_team, options.min_team_size, cost)
        _, (index, position) = min(moves)
        new_team.append(rosters[index].pop(position))
        used_donors.add(index)
    rosters.append(new_team)


def _score_each_move(rosters, donors, new_team, min_size, cost):
    for index in donors:
        team = rosters[index]
        if len(team) <= min_size:
            continue
        before_high, before_low = cost(team)
        for position, member in enumerate(team):
            after_high, after_low = cost(team[:position] + team[position + 1:])
            new_high, new_low = cost([*new_team, member])
            rank = (
                after_high - before_high + new_high,
                after_low - before_low + new_low,
                index,
                normalized_email(member),
            )
            yield rank, (index, position)
