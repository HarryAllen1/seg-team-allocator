from collections import Counter
from fractions import Fraction
from itertools import pairwise
from math import comb

RULE_LABELS = {
    'c_score': 'C-score',
    'gender': 'Gender',
    'ethnicity': 'Ethnicity',
    'workload': 'Workload',
    'commitment': 'Commitment',
}


def rule_value(student, key):
    if key == 'commitment':
        return student.committed
    if key == 'c_score':
        return None if student.c_score is None else Fraction(str(student.c_score))
    return getattr(student, key) or None


def disclosed_values(team, key):
    return [value for student in team if (value := rule_value(student, key)) is not None]


def pairing_issues(team, cohort_gender_counts):
    counts = Counter(disclosed_values(team, 'gender'))
    cohort_counts = cohort_gender_counts if cohort_gender_counts is not None else counts
    return [
        student.email.strip().casefold() for student in team
        if counts[student.gender] == 1 and cohort_counts[student.gender] > 1
    ]


def mark_bands(rule):
    return [(Fraction(str(lower)), Fraction(str(upper))) for lower, upper in rule['bands']]


def mark_spread(values):
    return max(values) - min(values) if values else 0


def _mark_gaps(values):
    gaps = [right - left for left, right in pairwise(sorted(values))]
    return (min(gaps), sum(gaps) / len(gaps)) if gaps else (0, 0)


def _category_pairs(counts, aim):
    pairs = comb(sum(counts.values()), 2)
    same = sum(comb(count, 2) for count in counts.values())
    return (same if aim == 'similarity' else pairs - same), pairs


def configured_team_cost(team, config, cohort_gender_counts):
    cost = []
    for key in config['order']:
        rule = config['rules'][key]
        if rule['mode'] != 'soft':
            continue
        values = disclosed_values(team, key)
        aim = rule['aim']
        if key == 'c_score' and aim == 'similarity':
            cost.append(mark_spread(values))
        elif key == 'c_score':
            minimum_gap, mean_gap = _mark_gaps(values)
            cost.extend((-minimum_gap, -mean_gap))
        elif aim == 'pairing':
            cost.append(Fraction(len(pairing_issues(team, cohort_gender_counts)), len(values)) if values else 0)
        else:
            preferred_pairs, pairs = _category_pairs(Counter(values), aim)
            cost.append(-Fraction(preferred_pairs, pairs) if pairs else 0)
    return tuple(cost)


def _rule_assessment(team, key, rule, cohort_gender_counts, *, complete=True, report=False):
    values = disclosed_values(team, key)
    aim = rule['aim']
    if key == 'c_score':
        if aim == 'similarity':
            spread = mark_spread(values)
            passed = spread <= Fraction(str(rule['max_spread']))
            measurement = ''
            if report:
                maximum = f'{float(rule["max_spread"]):g}'
                measurement = f'Mark spread {float(spread):g} points (target at most {maximum})'
                if len(values) < 2:
                    measurement = f'Fewer than two marks disclosed (target spread at most {maximum})'
            return passed, measurement
        if not complete:
            return True, ''
        bands = mark_bands(rule)
        represented = sum(any(lower <= value <= upper for value in values) for lower, upper in bands)
        measurement = ''
        if report:
            minimum_gap, mean_gap = _mark_gaps(values)
            measurement = f'{represented} of {len(bands)} mark bands represented'
            if len(values) >= 2:
                measurement += f', minimum gap {float(minimum_gap):g} points, mean gap {float(mean_gap):g} points'
            else:
                measurement += ', fewer than two marks disclosed'
        return represented == len(bands), measurement
    if aim == 'pairing':
        if not complete:
            return True, ''
        issues = pairing_issues(team, cohort_gender_counts)
        return not issues, f'{len(issues)} of {len(values)} students with disclosed gender are unpaired'
    counts = Counter(values)
    distinct = len(counts)
    if aim == 'similarity':
        measurement = f'{distinct} disclosed categories (target at most {rule["max_categories"]})' if report else ''
        if report:
            preferred, pairs = _category_pairs(counts, aim)
            measurement = f'{preferred} of {pairs} disclosed pairs match, {measurement}'
        return distinct <= rule['max_categories'], measurement
    max_per_category = rule.get('max_per_category')
    largest = max(counts.values(), default=0)
    passed = (not complete or distinct >= rule['min_categories']) and (
        max_per_category is None or largest <= max_per_category
    )
    measurement = ''
    if report:
        preferred, pairs = _category_pairs(counts, aim)
        measurement = f'{preferred} of {pairs} disclosed pairs differ, {distinct} disclosed categories (target at least {rule["min_categories"]})'
        if max_per_category is not None:
            measurement += f', largest category has {largest} student(s) (target at most {max_per_category})'
    return passed, measurement


def configured_hard_rules_pass(team, config, cohort_gender_counts, *, complete):
    return all(
        _rule_assessment(team, key, rule, cohort_gender_counts, complete=complete)[0]
        for key, rule in config['rules'].items() if rule['mode'] == 'hard'
    )


def _soft_measurement(team, key, aim, cohort_gender_counts):
    values = disclosed_values(team, key)
    if aim == 'pairing' and values:
        issues = pairing_issues(team, cohort_gender_counts)
        return f'{len(issues)} of {len(values)} students with disclosed gender are unpaired'
    if len(values) < 2:
        return 'Insufficient disclosed data to compare'
    if key == 'c_score':
        if aim == 'similarity':
            return f'Mark spread {float(mark_spread(values)):g} points'
        minimum_gap, mean_gap = _mark_gaps(values)
        return f'Minimum gap {float(minimum_gap):g} points, mean gap {float(mean_gap):g} points'
    preferred, pairs = _category_pairs(Counter(values), aim)
    verb = 'match' if aim == 'similarity' else 'differ'
    return f'{preferred} of {pairs} disclosed pairs {verb}'


def rule_observations(team, options, cohort_gender_counts):
    config = options.rule_config
    if config is None:
        return []
    observations = []
    for key in config['order']:
        rule = config['rules'][key]
        if rule['mode'] == 'ignore':
            continue
        if rule['mode'] == 'hard':
            passed, measurement = _rule_assessment(team, key, rule, cohort_gender_counts, report=True)
        else:
            passed = None
            measurement = _soft_measurement(team, key, rule['aim'], cohort_gender_counts)
        observations.append({
            'key': key,
            'label': RULE_LABELS[key],
            'mode': rule['mode'],
            'aim': rule['aim'],
            'measurement': measurement,
            'passes': passed,
        })
    return observations
