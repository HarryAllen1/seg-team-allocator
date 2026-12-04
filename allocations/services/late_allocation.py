"""put one late student in an existing allocation without rebuilding the entire cohort's allocations"""

from collections.abc import Iterable
from functools import partial
from itertools import chain, combinations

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
    team_satisfies_hard_rules,
    validate_options,
    validate_students,
)

MAX_DONOR_CHECKS = 30000


def allocate_late_student(
    teams: Iterable[Iterable[User]],
    student: User,
    options: AllocationOptions = DEFAULT_ALLOCATION_OPTIONS,
) -> AllocationResult:
    # place a student into teams already allocated under the same options
    # fill a valid vacancy first
    # otherwise try moving existing students to one new team
    # leave the original allocation unchanged
    options = validate_options(options)
    try:
        rosters = [list(team) for team in teams]
    except TypeError:
        raise AllocationError('provide existing teams as collections of students') from None

    validate_students([student])
    if sum(map(len, rosters)) >= MAX_STUDENTS:
        raise AllocationError(f'A cohort can contain at most {MAX_STUDENTS} students.')
    email = normalized_email(student)
    for member in chain.from_iterable(rosters):
        if normalized_email(member) == email:
            raise AllocationError(f'Duplicate student email: {email}.')
        if student.pk is not None and member.pk == student.pk:
            raise AllocationError('this user appears more than once in the allocation')

    gender_counts = None
    if options.gender_mode != 'ignore':
        gender_counts = count_genders(chain(chain.from_iterable(rosters), (student,)))
    cost = partial(team_cost, options=options, cohort_gender_counts=gender_counts)
    satisfies_hard_rules = partial(
        team_satisfies_hard_rules, options=options, cohort_gender_counts=gender_counts,
    )

    # a second student of the same gender removes the pairing exception for the first
    affected_team = None
    if options.gender_mode == 'hard' and gender_counts[student.gender] == 2:
        affected_team = next(
            index for index, team in enumerate(rosters) if any(member.gender == student.gender for member in team)
        )

    vacancies = [
        index for index, team in enumerate(rosters)
        if (affected_team is None or index == affected_team)
        and len(team) < options.max_team_size
        and satisfies_hard_rules([*team, student])
    ]
    if vacancies:
        def placement_cost(index):
            before_high, before_low = cost(rosters[index])
            after_high, after_low = cost([*rosters[index], student])
            return after_high - before_high, after_low - before_low

        rosters[min(vacancies, key=placement_cost)].append(student)
        search_limited = False
    else:
        search_limited = _form_new_team(rosters, student, options, cost, satisfies_hard_rules, affected_team)
    return build_allocation_result(rosters, options, gender_counts, search_limited)


def _form_new_team(rosters, student, options, cost, satisfies_hard_rules, affected_team):
    donors = [
        (index, len(team) - options.min_team_size)
        for index, team in enumerate(rosters)
        if len(team) > options.min_team_size
        and (options.commitment_mode != 'hard' or team[0].committed == student.committed)
    ]
    capacity_from = [0] * (len(donors) + 1)
    donor_costs = {}
    for offset in range(len(donors) - 1, -1, -1):
        index, capacity = donors[offset]
        capacity_from[offset] = capacity + capacity_from[offset + 1]
        donor_costs[index] = cost(rosters[index])

    checks = 0
    search_limited = False
    changes = {}
    best_rank = None
    best = None

    def search(start, remaining, new_team, high_delta, low_delta):
        nonlocal checks, search_limited, best_rank, best
        if remaining == 0:
            if affected_team is not None and affected_team not in changes:
                return
            if satisfies_hard_rules(new_team):
                high, low = cost(new_team)
                rank = (len(changes), high_delta + high, low_delta + low)
                if best_rank is None or rank < best_rank:
                    best_rank = rank
                    best = (changes.copy(), new_team)
            return
        if best_rank is not None and len(changes) >= best_rank[0]:
            return

        for offset in range(start, len(donors)):
            if remaining > capacity_from[offset]:
                break
            index, capacity = donors[offset]
            if affected_team is not None and index > affected_team and affected_team not in changes:
                break
            team = rosters[index]
            before_high, before_low = donor_costs[index]
            member_order = sorted(range(len(team)), key=lambda position: normalized_email(team[position]))
            min_moves = max(1, remaining - capacity_from[offset + 1])
            for count in range(min(capacity, remaining), min_moves - 1, -1):
                for positions in combinations(member_order, count):
                    if checks >= MAX_DONOR_CHECKS:
                        search_limited = True
                        return
                    checks += 1
                    updated_team = [*new_team, *(team[position] for position in positions)]
                    if not satisfies_hard_rules(updated_team, complete=False):
                        continue
                    remainder = [member for position, member in enumerate(team) if position not in positions]
                    if not satisfies_hard_rules(remainder):
                        continue
                    after_high, after_low = cost(remainder)
                    changes[index] = remainder
                    search(
                        offset + 1, remaining - count, updated_team,
                        high_delta + after_high - before_high, low_delta + after_low - before_low,
                    )
                    del changes[index]
                    if search_limited:
                        return

    if affected_team is None or affected_team in donor_costs:
        max_moves = min(options.max_team_size - 1, capacity_from[0])
        for moves in range(options.min_team_size - 1, max_moves + 1):
            search(0, moves, [student], 0, 0)
            if best is not None or search_limited:
                break

    if best is not None:
        replacements, new_team = best
        for index, remainder in replacements.items():
            rosters[index] = remainder
        rosters.append(new_team)
        return search_limited
    if search_limited:
        raise AllocationError('The late allocation search limit was reached before finding a valid placement.')
    raise AllocationError(
        f'Cannot place this student in teams of {options.min_team_size} to {options.max_team_size} '
        'under the current policies.'
    )
