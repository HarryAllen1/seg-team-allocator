from collections import Counter
from fractions import Fraction
from functools import cache, partial
from itertools import chain, combinations

from allocations.choices import Ethnicity, Gender, Workload
from allocations.services.allocation import AllocationError, normalized_email
from allocations.services.configured_scoring import (
    RULE_LABELS,
    configured_hard_rules_pass,
    disclosed_values,
    mark_bands,
    mark_spread,
    rule_value,
)


class SearchLimitReached(Exception):
    pass


def add_costs(left, right):
    return tuple(a + b for a, b in zip(left, right, strict=True))


def average_cost(cost, count):
    return tuple(Fraction(value, count) for value in cost)


def configured_teams(students, options, hard_passes, cost, *, construction_checks, swap_checks, swap_passes):
    students = sorted(students, key=normalized_email)
    minimum = options.min_team_size
    maximum = options.max_team_size
    min_teams = (len(students) + maximum - 1) // maximum
    max_teams = len(students) // minimum
    if min_teams > max_teams:
        raise AllocationError(f'The cohort has {len(students)} students and cannot form teams of {minimum} to {maximum}.')
    config = options.rule_config
    hard_keys = [key for key in config['order'] if config['rules'][key]['mode'] == 'hard']
    _check_hard_rule_bounds(students, options, hard_keys, min_teams, max_teams)
    c_score_rule = config['rules']['c_score']
    prefer_tighter_scores = c_score_rule['mode'] == 'hard' and c_score_rule['aim'] == 'similarity'

    def rank(team):
        soft_cost = cost(team)
        if prefer_tighter_scores:
            return (*soft_cost, mark_spread(disclosed_values(team, 'c_score')))
        return soft_cost

    zero = (0,) * len(rank(()))
    spread_is_only_cost = prefer_tighter_scores and len(zero) == 1
    teams = None
    best_score = None
    for ordering in _seed_orderings(students, config, min_teams, max_teams):
        seed, score = _contiguous_seed(ordering, minimum, maximum, hard_passes, rank, zero)
        if seed is not None and (best_score is None or score < best_score):
            teams, best_score = seed, score
            if not zero or (spread_is_only_cost and score == zero):
                return teams, False

    limited = False
    if len(students) <= 12 and zero:
        try:
            teams = _optimal_small_partition(students, minimum, maximum, hard_passes, rank, zero, construction_checks)
        except SearchLimitReached:
            limited = True
        else:
            if teams is not None:
                return teams, False
            _raise_hard_conflict(students, options, hard_keys, construction_checks)

    if teams is None:
        try:
            teams = _search_for_partition(students, options, hard_passes, hard_keys, construction_checks)
        except SearchLimitReached:
            raise AllocationError(
                'The allocation search limit was reached. Feasibility under the selected hard rules could not be determined.'
            ) from None
        if teams is None:
            _raise_hard_conflict(students, options, hard_keys, construction_checks)
    if zero:
        limited = _improve(teams, minimum, maximum, hard_passes, rank, swap_checks, swap_passes) or limited
    return teams, limited


def _hard_rule_description(key, rule):
    aim = rule['aim']
    name = f'{RULE_LABELS[key]} {aim}'
    if aim == 'pairing':
        return name
    if key == 'c_score':
        if aim == 'similarity':
            return f'{name} (spread at most {rule["max_spread"]:g} points)'
        return f'{name} (a mark in each of {len(rule["bands"])} bands)'
    if aim == 'similarity':
        return f'{name} (at most {rule["max_categories"]} disclosed categories)'
    limits = f'at least {rule["min_categories"]} disclosed categories'
    if rule.get('max_per_category') is not None:
        limits += f', at most {rule["max_per_category"]} students per category'
    return f'{name} ({limits})'


def _raise_hard_conflict(students, options, hard_keys, limit):
    rules = options.rule_config['rules']
    conflicting = hard_keys.copy()
    if len(students) <= 12:
        gender_counts = Counter(disclosed_values(students, 'gender'))
        for key in hard_keys:
            subset = [candidate for candidate in conflicting if candidate != key]
            if not subset:
                break
            hard_passes = partial(
                configured_hard_rules_pass,
                config={'rules': {name: rules[name] for name in subset}},
                cohort_gender_counts=gender_counts,
                complete=True,
            )
            try:
                partition = _search_for_partition(students, options, hard_passes, subset, min(limit, 5000))
            except SearchLimitReached:
                continue
            if partition is None:
                conflicting = subset
    described_rules = ', '.join(_hard_rule_description(key, rules[key]) for key in conflicting)
    raise AllocationError(
        f'The cohort cannot form teams of {options.min_team_size} to {options.max_team_size} '
        f'while meeting these hard rules ({described_rules}).'
    )


def _check_hard_rule_bounds(students, options, hard_keys, min_teams, max_teams):
    for key in hard_keys:
        rule = options.rule_config['rules'][key]
        aim = rule['aim']
        label = RULE_LABELS[key]
        counts = Counter(disclosed_values(students, key))
        if key == 'c_score':
            if aim == 'diversity':
                for lower, upper in mark_bands(rule):
                    available = sum(count for value, count in counts.items() if lower <= value <= upper)
                    if available < min_teams:
                        raise AllocationError(
                            f'Hard C-score diversity needs a mark in the {float(lower):g} to {float(upper):g} band for each '
                            f'team. At least {min_teams} teams are needed, but only {available} marks are in that band.'
                        )
        elif aim == 'similarity' and rule['max_categories'] == 1 and sum(counts.values()) == len(students):
            for value, count in counts.items():
                needed = (count + options.max_team_size - 1) // options.max_team_size
                if needed > count // options.min_team_size:
                    categories = {'gender': Gender, 'ethnicity': Ethnicity, 'workload': Workload}
                    category = ('Yes' if value else 'No') if key == 'commitment' else categories[key](value).label
                    raise AllocationError(
                        f'Hard {label.lower()} similarity requires teams within the {category} category. '
                        f'The {count} students in that category cannot form teams of '
                        f'{options.min_team_size} to {options.max_team_size} on their own.'
                    )
        elif aim == 'diversity':
            needed = min_teams * rule['min_categories']
            available = sum(min(count, min_teams) for count in counts.values())
            if available < needed:
                raise AllocationError(
                    f'Hard {label.lower()} diversity needs {rule["min_categories"]} disclosed categories per team. '
                    'The cohort does not have enough students across different categories to meet that minimum.'
                )
            limit = rule.get('max_per_category')
            if limit is not None and max(counts.values(), default=0) > max_teams * limit:
                raise AllocationError(
                    f'Hard {label.lower()} diversity allows {limit} student(s) per category in a team. '
                    'One category has too many students to fit across the maximum number of teams.'
                )


def _seed_orderings(students, config, min_teams, max_teams):
    yield students
    keys = [key for key in config['order'] if config['rules'][key]['mode'] != 'ignore']
    for key in keys:
        ordered = sorted(students, key=lambda student: (rule_value(student, key) is None, rule_value(student, key)))
        yield ordered
        if config['rules'][key]['aim'] == 'diversity':
            for count in sorted({min_teams, max_teams}):
                yield list(chain.from_iterable(ordered[index::count] for index in range(count)))


def _contiguous_seed(ordered, minimum, maximum, hard_passes, cost, zero):
    paths = [None] * (len(ordered) + 1)
    paths[0] = (zero, 0, 0)
    for end in range(minimum, len(paths)):
        best_score = None
        for size in range(min(maximum, end), minimum - 1, -1):
            previous = paths[end - size]
            if previous is None:
                continue
            team = ordered[end - size:end]
            if not hard_passes(team):
                continue
            total, count, _ = previous
            candidate = add_costs(total, cost(team)), count + 1, size
            score = average_cost(candidate[0], candidate[1])
            if best_score is None or score < best_score:
                paths[end], best_score = candidate, score
    if paths[-1] is None:
        return None, None
    teams = []
    end = len(ordered)
    while end:
        size = paths[end][2]
        teams.append(ordered[end - size:end])
        end -= size
    total, count, _ = paths[-1]
    return teams[::-1], average_cost(total, count)


def _optimal_small_partition(students, minimum, maximum, hard_passes, cost, zero, limit):
    checks = 0

    @cache
    def score_team(indices):
        nonlocal checks
        if checks >= limit:
            raise SearchLimitReached
        checks += 1
        team = [students[index] for index in indices]
        return cost(team) if hard_passes(team) else None

    @cache
    def solve(remaining):
        if not remaining:
            return {0: (zero, ())}
        best = {}
        for size in _allowed_sizes(len(remaining), minimum, maximum):
            for partners in combinations(remaining[1:], size - 1):
                indices = (remaining[0], *partners)
                score = score_team(indices)
                if score is None:
                    continue
                others = tuple(index for index in remaining if index not in indices)
                for count, (tail_score, tail) in solve(others).items():
                    total = add_costs(score, tail_score)
                    if count + 1 not in best or total < best[count + 1][0]:
                        best[count + 1] = (total, (indices, *tail))
        return best

    best_by_count = solve(tuple(range(len(students))))
    if not best_by_count:
        return None
    count = min(best_by_count, key=lambda count: average_cost(best_by_count[count][0], count))
    return [[students[index] for index in team] for team in best_by_count[count][1]]


def _allowed_sizes(count, minimum, maximum):
    return [
        size for size in range(min(maximum, count), minimum - 1, -1)
        if (count - size + maximum - 1) // maximum <= (count - size) // minimum
    ]


def _search_for_partition(students, options, hard_passes, hard_keys, limit):
    minimum, maximum = options.min_team_size, options.max_team_size
    rules = options.rule_config['rules']
    categorical_similarity = [
        key for key in hard_keys if key != 'c_score'
        and rules[key]['aim'] == 'similarity' and rules[key]['max_categories'] == 1
        and len(disclosed_values(students, key)) == len(students)
    ]
    groups = {}
    for index, student in enumerate(students):
        signature = tuple(rule_value(student, key) for key in categorical_similarity)
        groups.setdefault(signature, []).append(index)

    bands = mark_bands(rules['c_score']) if 'c_score' in hard_keys and rules['c_score']['aim'] == 'diversity' else []
    pairing = 'gender' in hard_keys and rules['gender']['aim'] == 'pairing'
    gender_counts = Counter(disclosed_values(students, 'gender')) if pairing else Counter()

    def profile_value(student, key):
        value = rule_value(student, key)
        if key == 'c_score' and bands:
            return next((index for index, (lower, upper) in enumerate(bands) if value is not None and lower <= value <= upper), None)
        return value

    profiles = [{key: profile_value(student, key) for key in hard_keys} for student in students]
    profile_ids = {}
    signatures = []
    for profile in profiles:
        signature = tuple(profile.values())
        signatures.append(profile_ids.setdefault(signature, len(profile_ids)))
    failed = set()
    checks = 0

    def has_required_profiles(remaining):
        if pairing:
            available = Counter(profiles[index]['gender'] for index in remaining)
            if any(count == 1 and gender_counts[gender] > 1 for gender, count in available.items()):
                return False
        if bands:
            available = Counter(profiles[index]['c_score'] for index in remaining)
            teams_needed = (len(remaining) + maximum - 1) // maximum
            if any(available[band] < teams_needed for band in range(len(bands))):
                return False
        return True

    def candidates(remaining):
        occurrences = Counter(signatures[index] for index in remaining)
        state = tuple(sorted(occurrences.items()))
        if state in failed:
            return
        sizes = _allowed_sizes(len(remaining), minimum, maximum)
        if not sizes or not has_required_profiles(remaining):
            failed.add(state)
            return
        smallest, largest = sizes[-1], sizes[0]

        def can_extend(indices, available):
            slots = largest - len(indices)
            if bands:
                represented = {profiles[index]['c_score'] for index in indices}
                missing = set(range(len(bands))) - represented
                if len(missing) > slots or not missing.issubset(profiles[index]['c_score'] for index in available):
                    return False
            if pairing:
                represented = Counter(profiles[index]['gender'] for index in indices)
                unpaired = {gender for gender, count in represented.items() if count == 1 and gender_counts[gender] > 1}
                if len(unpaired) > slots or not unpaired.issubset(profiles[index]['gender'] for index in available):
                    return False
            return True

        def extend(indices, team, available):
            nonlocal checks
            if checks >= limit:
                raise SearchLimitReached
            checks += 1
            if not hard_passes(team, complete=False):
                return
            if len(team) in sizes and hard_passes(team):
                yield team, tuple(index for index in remaining if index not in indices)
            if len(team) < largest and can_extend(indices, available):
                seen = set()
                for position, index in enumerate(available):
                    if len(team) + len(available) - position < smallest:
                        break
                    profile = signatures[index]
                    if profile in seen:
                        continue
                    seen.add(profile)
                    yield from extend((*indices, index), [*team, students[index]], available[position + 1:])

        anchor = min(remaining, key=lambda index: occurrences[signatures[index]])
        available = sorted((index for index in remaining if index != anchor), key=lambda index: (
            pairing and profiles[anchor]['gender'] != profiles[index]['gender'],
            bool(bands) and (profiles[index]['c_score'] is None or profiles[anchor]['c_score'] == profiles[index]['c_score']),
        ))
        yield from extend((anchor,), [students[anchor]], available)
        failed.add(state)

    def partition_group(indices):
        stack = [candidates(tuple(indices))]
        teams = []
        while stack:
            candidate = next(stack[-1], None)
            if candidate is None:
                stack.pop()
                if teams:
                    teams.pop()
                continue
            team, remaining = candidate
            teams.append(team)
            if not remaining:
                return teams
            stack.append(candidates(remaining))
        return None

    teams = []
    for indices in groups.values():
        result = partition_group(indices)
        if result is None:
            return None
        teams.extend(result)
    return teams


def _pair_changes(left, right, minimum, maximum):
    for first in range(len(left)):
        for second in range(len(right)):
            new_left, new_right = left.copy(), right.copy()
            new_left[first], new_right[second] = right[second], left[first]
            yield new_left, new_right
    if len(left) > minimum and len(right) < maximum:
        for position, student in enumerate(left):
            yield left[:position] + left[position + 1:], [*right, student]
    if len(right) > minimum and len(left) < maximum:
        for position, student in enumerate(right):
            yield [*left, student], right[:position] + right[position + 1:]


def _improve(teams, minimum, maximum, hard_passes, cost, limit, passes):
    scores = [cost(team) for team in teams]
    checks = 0
    for _ in range(passes):
        changed = False
        for distance in range(1, len(teams)):
            for left in range(len(teams) - distance):
                right = left + distance
                best = None
                best_cost = add_costs(scores[left], scores[right])
                for team_left, team_right in _pair_changes(teams[left], teams[right], minimum, maximum):
                    if checks >= limit:
                        return True
                    checks += 1
                    if not hard_passes(team_left) or not hard_passes(team_right):
                        continue
                    new_left, new_right = cost(team_left), cost(team_right)
                    new = add_costs(new_left, new_right)
                    if new < best_cost:
                        best_cost = new
                        best = team_left, team_right, new_left, new_right
                if best is not None:
                    teams[left], teams[right], scores[left], scores[right] = best
                    changed = True
        if not changed:
            return False
    return True
