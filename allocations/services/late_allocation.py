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
MAX_CONFIGURED_MOVE_CHECKS = 30000


def allocate_late_student(
    teams: Iterable[Iterable[User]],
    student: User,
    options: AllocationOptions = DEFAULT_ALLOCATION_OPTIONS,
) -> AllocationResult:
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

    if options.rule_config is not None:
        gender_counts = count_genders(chain(chain.from_iterable(rosters), (student,)))
        rosters = _place_with_minimum_moves(rosters, student, options, gender_counts)
        return build_allocation_result(rosters, options, gender_counts, False)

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


def _place_with_minimum_moves(rosters, student, options, gender_counts):
    # keep existing team indices and represent closed teams as empty rosters
    satisfies = partial(
        team_satisfies_hard_rules, options=options, cohort_gender_counts=gender_counts,
    )
    existing_count = len(rosters)
    invalid = {index for index, team in enumerate(rosters) if team and not satisfies(team)}
    for index, team in enumerate(rosters):
        if (not invalid or invalid == {index}) and satisfies([*team, student]):
            team.append(student)
            return rosters

    minimum = options.min_team_size
    maximum = options.max_team_size
    cohort_size = sum(map(len, rosters)) + 1
    min_team_count = (cohort_size + maximum - 1) // maximum
    max_team_count = cohort_size // minimum
    min_new_teams = max(0, min_team_count - existing_count)
    checks = 0

    def check_budget():
        nonlocal checks
        if checks >= MAX_CONFIGURED_MOVE_CHECKS:
            raise AllocationError('The late allocation search limit was reached before finding a valid placement.')
        checks += 1

    def seats_needed(team):
        # use a lower bound when a hard rule may need more than one additional student
        return max(minimum - len(team), int(not satisfies(team)))

    def assign(teams, gaps, pending, seats_required):
        if not pending:
            return seats_required == 0

        origin, member = pending[0]
        for index, team in enumerate(teams):
            gap = gaps[index]
            if index == origin or len(team) == maximum or (gap == 0 and seats_required == len(pending)):
                continue
            first_empty_new_team = index >= existing_count and not team
            check_budget()
            team.append(member)
            if satisfies(team, complete=False):
                updated_gap = seats_needed(team)
                updated_total = seats_required - gap + updated_gap
                if len(team) + updated_gap <= maximum and updated_total < len(pending):
                    gaps[index] = updated_gap
                    if assign(teams, gaps, pending[1:], updated_total):
                        return True
                    gaps[index] = gap
            team.pop()
            if first_empty_new_team:
                # unused new teams are interchangeable
                break

        return False

    if min_team_count <= max_team_count:
        standing_sizes = [len(team) for team in rosters if team]
        required_closures = max(0, len(standing_sizes) - max_team_count)
        overflow = sum(max(0, size - maximum) for size in standing_sizes)
        closure_moves = sum(sorted(min(size, maximum) for size in standing_sizes)[:required_closures])
        min_moves = max(overflow + closure_moves, minimum * min_new_teams - 1, 0)
        positions = [
            sorted(range(len(team)), key=lambda position: normalized_email(team[position]))
            for team in rosters
        ]
        if required_closures:
            # try emptying smaller teams first when there are too many existing teams
            movable = [
                (index, position)
                for index in sorted(range(existing_count), key=lambda index: len(rosters[index]))
                for position in positions[index]
            ]
        else:
            # try members from different teams early when filling a new team
            movable = [
                (index, ordered[rank])
                for rank in range(max(map(len, rosters), default=0))
                for index, ordered in enumerate(positions) if rank < len(ordered)
            ]
        compatible_donors = []
        if min_new_teams:
            other_donors = []
            for index, position in movable:
                member = rosters[index][position]
                pool = compatible_donors if satisfies([student, member], complete=False) else other_donors
                pool.append((index, position))
            movable = compatible_donors + other_donors

        original_gaps = [seats_needed(team) if index in invalid else 0 for index, team in enumerate(rosters)]
        # every assignment of a fixed move count keeps all other members in their original teams
        for move_count in range(min_moves, cohort_size):
            donors = movable
            if min_new_teams == 1 and move_count + 1 == minimum:
                # every pending student must join the same new team at this move count
                donors = compatible_donors
            for moved in combinations(donors, move_count):
                check_budget()
                moved_set = set(moved)
                touched = {index for index, _ in moved}
                teams = [
                    [member for position, member in enumerate(team) if (index, position) not in moved_set]
                    if index in touched else team.copy()
                    for index, team in enumerate(rosters)
                ]
                active_count = sum(map(bool, teams))
                changed_or_invalid = invalid | touched
                if active_count > max_team_count or any(
                    not satisfies(teams[index], complete=False) for index in changed_or_invalid
                ):
                    continue
                gaps = original_gaps.copy()
                for index in touched:
                    gaps[index] = seats_needed(teams[index]) if teams[index] else 0
                if any(len(teams[index]) + gaps[index] > maximum for index in changed_or_invalid):
                    continue
                required = sum(gaps)
                pending = [(None, student), *((index, rosters[index][position]) for index, position in moved)]
                possible_new_teams = min(
                    max_team_count - active_count, (len(pending) - required) // minimum,
                )
                for count in range(min_new_teams, possible_new_teams + 1):
                    candidate = [*teams, *([] for _ in range(count))]
                    candidate_gaps = [*gaps, *([minimum] * count)]
                    if assign(candidate, candidate_gaps, pending, required + minimum * count):
                        return candidate

    raise AllocationError(
        f'Cannot place this student in teams of {minimum} to {maximum} under the current policies.'
    )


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
