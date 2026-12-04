import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, replace
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from functools import partial
from itertools import combinations

from allocations.choices import Ethnicity, Gender, Workload
from allocations.models import User
from allocations.services.configured_scoring import (
    configured_hard_rules_pass,
    configured_team_cost,
    pairing_issues,
    rule_observations,
)

MAX_STUDENTS = 1000
MAX_CONSTRUCTION_CHECKS = 50000
MAX_SWAP_CHECKS = 30000
MAX_SWAP_PASSES = 4
ALGORITHM_VERSION = '1'
WORKLOAD_LEVELS = {Workload.REDUCED: 0, Workload.MEET: 1, Workload.EXCEED: 2}


class AllocationError(ValueError):
    pass


@dataclass(frozen=True)
class AllocationOptions:
    # configure each constraint as hard, soft, or ignored

    c_score_target: Decimal = Decimal(10)
    commitment_mode: str = 'hard'
    min_team_size: int = 4
    max_team_size: int = 5
    gender_mode: str = 'soft'
    workload_mode: str = 'soft'
    ethnicity_mode: str = 'soft'
    c_score_mode: str = 'soft'
    rule_config: dict | None = None


DEFAULT_ALLOCATION_OPTIONS = AllocationOptions()


@dataclass(frozen=True)
class AllocationResult:
    teams: tuple[tuple[User, ...], ...]
    metrics: tuple[dict, ...]
    warnings: tuple[str, ...]
    search_limited: bool


def percentage(value, label):
    if isinstance(value, bool) or not isinstance(value, (str, int, float, Decimal)):
        raise AllocationError(f'{label} must be a number between 0 and 100.')
    try:
        number = Decimal(str(value)) if isinstance(value, float) else Decimal(value)
    except InvalidOperation:
        raise AllocationError(f'{label} must be a number between 0 and 100.') from None
    if not number.is_finite() or not 0 <= number <= 100:
        raise AllocationError(f'{label} must be a number between 0 and 100.')
    if number != number.quantize(Decimal('0.01')):
        raise AllocationError(f'{label} must have at most two decimal places.')
    return number


def validate_options(options):
    if not isinstance(options, AllocationOptions):
        raise AllocationError('Allocation options are invalid.')
    if options.rule_config is not None:
        from allocations.services.project_rules import options_for_rules

        return options_for_rules(options.rule_config)
    for field in ('commitment_mode', 'gender_mode', 'workload_mode', 'ethnicity_mode', 'c_score_mode'):
        if getattr(options, field) not in ('hard', 'soft', 'ignore'):
            raise AllocationError(f'{field} must be hard, soft or ignore.')
    for size in (options.min_team_size, options.max_team_size):
        if type(size) is not int or not 1 <= size <= 10:
            raise AllocationError('Team size limits must be whole numbers from 1 to 10.')
    if options.min_team_size > options.max_team_size:
        raise AllocationError('Minimum team size cannot exceed maximum team size.')
    return replace(options, c_score_target=percentage(options.c_score_target, 'C-score target'))


def normalized_email(user: User) -> str:
    return user.email.strip().casefold()


def c_score(user: User) -> Decimal | None:
    mark = user.c_score
    return mark if mark is None or isinstance(mark, Decimal) else Decimal(str(mark))


def validate_students(students: Iterable[User], *, require_c_score: bool = False) -> list[User]:
    try:
        students = iter(students)
    except TypeError:
        raise AllocationError('The cohort must be a collection of students.') from None
    validated = []
    emails = set()
    for index, student in enumerate(students, start=1):
        if index > MAX_STUDENTS:
            raise AllocationError(f'A cohort can contain at most {MAX_STUDENTS} students.')
        if not isinstance(student, User):
            raise AllocationError(f'Student {index} is invalid.')
        for field in ('first_name', 'last_name'):
            value = getattr(student, field)
            if not isinstance(value, str) or not value.strip() or len(value.strip()) > 50:
                raise AllocationError(f'Student {index}: {field} is required and must fit in 50 characters.')
        email = student.email
        if not isinstance(email, str) or len(email.strip()) > 254 or not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+', email.strip()):
            raise AllocationError(f'Student {index}: provide a valid email address.')
        # check for duplicates after normalising so case and spaces cannot hide them
        email = normalized_email(student)
        if email in emails:
            raise AllocationError(f'Duplicate student email: {email}.')
        emails.add(email)
        if type(student.committed) is not bool:
            raise AllocationError(f'Student {index}: commitment must be answered yes or no.')
        for field, choices in (('gender', Gender), ('ethnicity', Ethnicity), ('workload', Workload)):
            code = getattr(student, field)
            if isinstance(code, bool) or not isinstance(code, int) or code not in choices:
                raise AllocationError(f'Student {index}: invalid {field}.')
        if student.c_score is not None:
            percentage(student.c_score, f'Student {index} C-score')
        validated.append(student)
    if not validated:
        raise AllocationError('The cohort is empty. Provide at least one student.')
    if require_c_score:
        for student in validated:
            if student.c_score is None:
                raise AllocationError(f'{normalized_email(student)}: C-score is required when prior attainment is considered.')
    return validated


def gender_issues(team, cohort_gender_counts=None):
    """
    Check gender pairings against cohort
    If evaluated alone, gender pairings are checked against the team only
    """
    team_counts = Counter(student.gender for student in team if student.gender != Gender.NOT_PROVIDED)
    if cohort_gender_counts is None:
        cohort_gender_counts = team_counts
    return [
        normalized_email(student) for student in team
        if team_counts[student.gender] == 1
        and (cohort_gender_counts[student.gender] > 1
             or len(team_counts) == 1)
    ]


def known_marks(team):
    return [c_score(student) for student in team if student.c_score is not None]


def score_spread(marks):
    return max(marks) - min(marks) if marks else Decimal(0)


def disclosed_ethnicities(team):
    return [s.ethnicity for s in team if s.ethnicity != Ethnicity.NOT_PROVIDED]


def disclosed_workloads(team):
    return [s.workload for s in team if s.workload != Workload.NOT_PROVIDED]


def team_satisfies_hard_rules(team, options, cohort_gender_counts, *, complete=True):
    if len(team) > options.max_team_size or (complete and len(team) < options.min_team_size):
        return False
    if options.rule_config is not None:
        return configured_hard_rules_pass(team, options.rule_config, cohort_gender_counts, complete=complete)
    if options.commitment_mode == 'hard' and len({s.committed for s in team}) > 1:
        return False
    if options.workload_mode == 'hard' and len(set(disclosed_workloads(team))) > 1:
        return False
    if options.c_score_mode == 'hard' and score_spread(known_marks(team)) > options.c_score_target:
        return False
    if complete:
        if options.gender_mode == 'hard' and gender_issues(team, cohort_gender_counts):
            return False
        if options.ethnicity_mode == 'hard' and len(set(disclosed_ethnicities(team))) < 2:
            return False
    return True


def team_cost(team, options, cohort_gender_counts=None):
    if options.rule_config is not None:
        return configured_team_cost(team, options.rule_config, cohort_gender_counts)
    size = len(team)
    high = 0
    if options.c_score_mode == 'soft':
        spread = score_spread(known_marks(team))
        excess = max(Decimal(0), spread - options.c_score_target)
        # scale the mark penalty so hundredths of a mark count in the integer score
        high += size * int(excess * 100)
    if options.gender_mode == 'soft':
        high += 10000 * len(gender_issues(team, cohort_gender_counts))
    if options.commitment_mode == 'soft':
        commitments = Counter(s.committed for s in team)
        high += 10000 * (sum(commitments.values()) - max(commitments.values(), default=0))

    low = Fraction(0)
    if options.workload_mode == 'soft':
        levels = [WORKLOAD_LEVELS[workload] for workload in disclosed_workloads(team)]
        pairs = list(combinations(levels, 2))
        if pairs:
            low += size * Fraction(sum(abs(a - b) for a, b in pairs), 2 * len(pairs))
    if options.ethnicity_mode != 'ignore':
        ethnicities = disclosed_ethnicities(team)
        if options.ethnicity_mode == 'soft' and len(set(ethnicities)) < 2:
            low += size
        pairs = list(combinations(ethnicities, 2))
        if pairs:
            low += size * Fraction(sum(a == b for a, b in pairs), len(pairs))
    # the lower tier only decides between equal higher tier costs
    return high, low


def team_metrics(team, options, cohort_gender_counts=None):
    marks = known_marks(team)
    spread = score_spread(marks)
    commitments = {student.committed for student in team}
    workloads = disclosed_workloads(team) if options.workload_mode != 'ignore' else []
    ethnicities = disclosed_ethnicities(team) if options.ethnicity_mode != 'ignore' else []
    metrics = {
        'size': len(team),
        'commitment_label': 'Mixed' if len(commitments) > 1 else ('Yes' if True in commitments else 'No'),
        'mixed_commitment': options.commitment_mode != 'ignore' and len(commitments) > 1,
        'c_score_min': str(min(marks)) if marks else None,
        'c_score_max': str(max(marks)) if marks else None,
        'c_score_spread': str(spread) if marks else None,
        'c_score_exceeded': options.c_score_mode == 'soft' and spread > options.c_score_target,
        'gender_issues': gender_issues(team, cohort_gender_counts) if options.gender_mode != 'ignore' else [],
        'workload_mismatched_pairs': sum(a != b for a, b in combinations(workloads, 2)),
        'ethnicity_repeated_pairs': sum(a == b for a, b in combinations(ethnicities, 2)),
        'ethnicity_below_minimum': options.ethnicity_mode == 'soft' and len(set(ethnicities)) < 2,
    }
    score = team_cost(team, options, cohort_gender_counts)
    if options.rule_config is None:
        metrics['high_penalty'], low = score
        metrics['low_penalty'] = str(low)
    else:
        observations = rule_observations(team, options, cohort_gender_counts)
        by_key = {entry['key']: entry for entry in observations}
        gender = by_key.get('gender')
        metrics['gender_issues'] = (
            pairing_issues(team, cohort_gender_counts) if gender and gender['aim'] == 'pairing' else []
        )
        metrics['c_score_exceeded'] = False
        metrics['ethnicity_below_minimum'] = False
        metrics['rule_observations'] = observations
        metrics['soft_cost'] = tuple(str(value) for value in score)
    return metrics


def _size_feasible(count, options):
    minimum_teams = (count + options.max_team_size - 1) // options.max_team_size
    maximum_teams = count // options.min_team_size
    return minimum_teams <= maximum_teams


def _contiguous_teams(ordered, options, cohort_gender_counts):
    # for the first n students keep the best cost and size of the last team
    costs = [None] * (len(ordered) + 1)
    previous = [None] * len(costs)
    costs[0] = (0, 0)
    for end in range(options.min_team_size, len(costs)):
        for size in range(options.max_team_size, options.min_team_size - 1, -1):
            start = end - size
            if start < 0 or costs[start] is None:
                continue
            team = ordered[start:end]
            if not team_satisfies_hard_rules(team, options, cohort_gender_counts):
                continue
            high, low = team_cost(team, options, cohort_gender_counts)
            candidate = (costs[start][0] + high, costs[start][1] + low)
            if costs[end] is None or candidate < costs[end]:
                costs[end] = candidate
                previous[end] = size
    if costs[-1] is None:
        return None, None
    teams = []
    end = len(ordered)
    while end:
        size = previous[end]
        teams.append(ordered[end - size:end])
        end -= size
    return list(reversed(teams)), costs[-1]


def _spread_unmarked_students(ordered):
    # distribute unmarked students between the known marks in order of score
    marked = [student for student in ordered if student.c_score is not None]
    unmarked = ordered[len(marked):]
    result = []
    for index, student in enumerate(marked):
        result.append(student)
        start = index * len(unmarked) // len(marked)
        end = (index + 1) * len(unmarked) // len(marked)
        result.extend(unmarked[start:end])
    return result


def _alternative_teams(ordered, options, cohort_gender_counts):
    # find a valid allocation for the hard constraints by trying teams that include the first remaining student
    hard_gender = options.gender_mode == 'hard'
    hard_ethnicity = options.ethnicity_mode == 'hard'
    hard_workload = options.workload_mode == 'hard'
    hard_scores = options.c_score_mode == 'hard'
    profiles = [
        (
            student.gender if hard_gender else None,
            student.ethnicity if hard_ethnicity else None,
            student.workload if hard_workload else None,
            c_score(student) if hard_scores else None,
        )
        for student in ordered
    ]
    checks = 0

    def compatible(first, second):
        _, _, first_workload, first_score = first
        _, _, second_workload, second_score = second
        return (
            (not first_workload or not second_workload or first_workload == second_workload)
            and (first_score is None or second_score is None or abs(first_score - second_score) <= options.c_score_target)
        )

    if hard_workload or hard_scores:
        profile_counts = Counter(profiles)
        compatible_counts = {
            profile: sum(count for other, count in profile_counts.items() if compatible(profile, other))
            for profile in profile_counts
        }
        indices = sorted(range(len(ordered)), key=lambda index: compatible_counts[profiles[index]])
    else:
        indices = range(len(ordered))

    def remaining_can_satisfy_hard_rules(remaining):
        if hard_gender:
            genders = Counter(ordered[index].gender for index in remaining if ordered[index].gender)
            if any(count == 1 and cohort_gender_counts[gender] > 1 for gender, count in genders.items()):
                return False
        if hard_ethnicity:
            ethnicities = Counter(ordered[index].ethnicity for index in remaining if ordered[index].ethnicity)
            # Every team needs a disclosed category other than the most common one
            distinct_from_majority = sum(ethnicities.values()) - max(ethnicities.values(), default=0)
            minimum_teams = (len(remaining) + options.max_team_size - 1) // options.max_team_size
            if distinct_from_majority < minimum_teams:
                return False
        if hard_workload:
            workloads = Counter(ordered[index].workload for index in remaining)
            unknown = workloads.pop(Workload.NOT_PROVIDED, 0)
            needed = 0
            for count in workloads.values():
                minimum_teams = (count + options.max_team_size - 1) // options.max_team_size
                needed += max(0, minimum_teams * options.min_team_size - count)
            if needed > unknown:
                return False
        return True

    def candidates(remaining):
        if not remaining_can_satisfy_hard_rules(remaining):
            return
        allowed_sizes = {
            size for size in range(options.min_team_size, min(len(remaining), options.max_team_size) + 1)
            if _size_feasible(len(remaining) - size, options)
        }
        smallest_size = min(allowed_sizes)
        largest_size = max(allowed_sizes)

        def extend_team(selected, team, available):
            nonlocal checks
            if checks >= MAX_CONSTRUCTION_CHECKS:
                raise AllocationError(
                    'The allocation search limit was reached before finding teams that satisfy the hard constraints '
                    'Feasibility could not be determined. No allocation was produced '
                )
            checks += 1
            if not team_satisfies_hard_rules(team, options, cohort_gender_counts, complete=False):
                return

            if len(team) < largest_size and len(team) + len(available) >= smallest_size:
                # Give a known singleton a peer and add a second ethnicity early when needed
                genders = Counter(student.gender for student in team if hard_gender and student.gender)
                unpaired = {gender for gender, count in genders.items() if count == 1}
                ethnicities = {student.ethnicity for student in team if hard_ethnicity and student.ethnicity}
                needs_ethnicity = hard_ethnicity and len(ethnicities) < 2
                if hard_workload or hard_scores:
                    profile = profiles[selected[-1]]
                    available = [index for index in available if compatible(profile, profiles[index])]
                if unpaired or needs_ethnicity:
                    available = sorted(available, key=lambda index: (
                        bool(unpaired) and ordered[index].gender not in unpaired,
                        needs_ethnicity
                        and (not ordered[index].ethnicity or ordered[index].ethnicity in ethnicities),
                    ))

                # Students with the same hard attributes are interchangeable for feasibility
                seen_profiles = set()
                for offset, index in enumerate(available):
                    if len(team) + len(available) - offset < smallest_size:
                        break
                    profile = profiles[index]
                    if profile not in seen_profiles:
                        seen_profiles.add(profile)
                        yield from extend_team(
                            selected + (index,), team + [ordered[index]], available[offset + 1:],
                        )

            if len(team) in allowed_sizes and team_satisfies_hard_rules(team, options, cohort_gender_counts):
                chosen = set(selected)
                yield team, tuple(index for index in remaining if index not in chosen)

        first = remaining[0]
        yield from extend_team((first,), [ordered[first]], remaining[1:])

    # Keep the partition on an explicit stack and recurse only when constructing one team
    stack = [candidates(tuple(indices))]
    teams = []
    while stack:
        choice = next(stack[-1], None)
        if choice is None:
            stack.pop()
            if teams:
                teams.pop()
            continue
        team, remaining = choice
        teams.append(team)
        if not remaining:
            return teams
        stack.append(candidates(remaining))
    return None


def _initial_teams(students, options, cohort_gender_counts):
    group = f'commitment {"Yes" if students[0].committed else "No"} group' if options.commitment_mode == 'hard' else 'cohort'
    if not _size_feasible(len(students), options):
        raise AllocationError(
            f'The {group} has {len(students)} students and cannot form teams of {options.min_team_size} to {options.max_team_size}. '
            'No allocation was produced. Review the cohort or policy settings.'
        )

    def sort_key(student):
        mark = c_score(student) if options.c_score_mode != 'ignore' else None
        return mark is None, mark, normalized_email(student)

    ordered = sorted(students, key=sort_key)
    teams, cost = _contiguous_teams(ordered, options, cohort_gender_counts)
    mixed_marks = options.c_score_mode != 'ignore' and ordered[0].c_score is not None and ordered[-1].c_score is None
    if mixed_marks and (teams is None or any(score_spread(known_marks(team)) > options.c_score_target for team in teams)):
        alternative, alternative_cost = _contiguous_teams(_spread_unmarked_students(ordered), options, cohort_gender_counts)
        if alternative is not None and (teams is None or alternative_cost < cost):
            return alternative
    if teams is not None:
        return teams
    if options.workload_mode == 'hard':
        ordered.sort(key=lambda student: (student.workload == Workload.NOT_PROVIDED, student.workload))
        teams, _ = _contiguous_teams(ordered, options, cohort_gender_counts)
        if teams is not None:
            return teams
    teams = _alternative_teams(ordered, options, cohort_gender_counts)
    if teams is None:
        raise AllocationError(
            f'The {group} cannot form teams that satisfy the selected hard constraints. '
            'No allocation was produced. Review the cohort or policy settings.'
        )
    return teams


def _improve_teams(teams, options, cohort_gender_counts):
    costs = [team_cost(team, options, cohort_gender_counts) for team in teams]
    checks = 0
    for _ in range(MAX_SWAP_PASSES):
        changed = False
        # try nearby mark bands first because distant swaps can widen the score spread
        for distance in range(1, len(teams)):
            for left in range(len(teams) - distance):
                right = left + distance
                for a in range(len(teams[left])):
                    for b in range(len(teams[right])):
                        if checks >= MAX_SWAP_CHECKS:
                            return teams, True
                        checks += 1
                        # only the two teams in the swap can change the total cost
                        teams[left][a], teams[right][b] = teams[right][b], teams[left][a]
                        if (
                            team_satisfies_hard_rules(teams[left], options, cohort_gender_counts)
                            and team_satisfies_hard_rules(teams[right], options, cohort_gender_counts)
                        ):
                            left_cost = team_cost(teams[left], options, cohort_gender_counts)
                            right_cost = team_cost(teams[right], options, cohort_gender_counts)
                            old = (costs[left][0] + costs[right][0], costs[left][1] + costs[right][1])
                            new = (left_cost[0] + right_cost[0], left_cost[1] + right_cost[1])
                            if new < old:
                                costs[left], costs[right] = left_cost, right_cost
                                changed = True
                                continue
                        teams[left][a], teams[right][b] = teams[right][b], teams[left][a]
        if not changed:
            return teams, False
    return teams, True


def count_genders(students):
    return Counter(s.gender for s in students if s.gender != Gender.NOT_PROVIDED)


def allocate_students(students: Iterable[User], options: AllocationOptions = DEFAULT_ALLOCATION_OPTIONS) -> AllocationResult:
    options = validate_options(options)
    students = validate_students(students)
    cohort_gender_counts = count_genders(students) if options.gender_mode != 'ignore' else None
    if options.rule_config is not None:
        from allocations.services.configured_allocation import configured_teams

        teams, search_limited = configured_teams(
            students, options,
            partial(team_satisfies_hard_rules, options=options, cohort_gender_counts=cohort_gender_counts),
            partial(team_cost, options=options, cohort_gender_counts=cohort_gender_counts),
            construction_checks=MAX_CONSTRUCTION_CHECKS, swap_checks=MAX_SWAP_CHECKS, swap_passes=MAX_SWAP_PASSES,
        )
        ordered_teams = (sorted(team, key=normalized_email) for team in teams)
        return build_allocation_result(ordered_teams, options, cohort_gender_counts, search_limited)
    teams = []
    search_limited = False
    initial_groups = []
    # check every group can form teams before beginning to work on swaps
    if options.commitment_mode == 'hard':
        for committed in (True, False):
            group = [student for student in students if student.committed == committed]
            if group:
                initial_groups.append(_initial_teams(group, options, cohort_gender_counts))
    else:
        initial_groups.append(_initial_teams(students, options, cohort_gender_counts))
    for initial in initial_groups:
        improved, limited = _improve_teams(initial, options, cohort_gender_counts)
        teams.extend(improved)
        search_limited = search_limited or limited
    ordered_teams = (sorted(team, key=normalized_email) for team in teams)
    return build_allocation_result(ordered_teams, options, cohort_gender_counts, search_limited)


def build_allocation_result(teams, options, cohort_gender_counts, search_limited):
    teams = tuple(tuple(team) for team in teams)
    metrics = tuple(team_metrics(team, options, cohort_gender_counts) for team in teams)
    warnings = allocation_warnings(metrics, options)
    return AllocationResult(teams, metrics, tuple(warnings), search_limited)


def allocation_warnings(metrics, options):
    if options.rule_config is not None:
        return []
    warnings = []
    for number, metric in enumerate(metrics, start=1):
        if metric['c_score_exceeded']:
            warnings.append(f'Team {number}: C-score spread {metric["c_score_spread"]} exceeds the target {options.c_score_target}.')
        if metric['gender_issues']:
            warnings.append(f'Team {number}: gender preference doesnt meet for {", ".join(metric["gender_issues"])}.')
        if metric['mixed_commitment']:
            warnings.append(f'Team {number}: commitment answers are different.')
        if metric['workload_mismatched_pairs']:
            warnings.append(f'Team {number}: workload answers are different in {metric["workload_mismatched_pairs"]} student pair(s).')
        if metric['ethnicity_below_minimum']:
            warnings.append(f'Team {number}: fewer than two different ethnicities were disclosed.')
        if options.ethnicity_mode == 'soft' and metric['ethnicity_repeated_pairs']:
            warnings.append(f'Team {number}: {metric["ethnicity_repeated_pairs"]} student pair(s) share an ethnicity category.')
    return warnings
