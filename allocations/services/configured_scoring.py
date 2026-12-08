"""Check and score candidate teams during allocation search."""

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


def _hard_rule_passes(team, key, rule, cohort_gender_counts, *, complete):
    values = disclosed_values(team, key)
    aim = rule['aim']
    if key == 'c_score':
        if aim == 'similarity':
            return mark_spread(values) <= Fraction(str(rule['max_spread']))
        return not complete or all(
            any(lower <= value <= upper for value in values)
            for lower, upper in mark_bands(rule)
        )
    if aim == 'pairing':
        return not complete or not pairing_issues(team, cohort_gender_counts)

    counts = Counter(values)
    if aim == 'similarity':
        return len(counts) <= rule['max_categories']
    max_per_category = rule.get('max_per_category')
    return (not complete or len(counts) >= rule['min_categories']) and (
        max_per_category is None or max(counts.values(), default=0) <= max_per_category
    )


def configured_hard_rules_pass(team, config, cohort_gender_counts, *, complete):
    return all(
        _hard_rule_passes(team, key, rule, cohort_gender_counts, complete=complete)
        for key, rule in config['rules'].items() if rule['mode'] == 'hard'
    )
