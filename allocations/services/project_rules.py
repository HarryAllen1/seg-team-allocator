# use the same settings for team results as for generation and late placement

from decimal import Decimal

from allocations.choices import Ethnicity, Gender, Workload
from allocations.services.allocation import (
    DEFAULT_ALLOCATION_OPTIONS,
    AllocationError,
    AllocationOptions,
)

RULE_KEYS = ('c_score', 'gender', 'ethnicity', 'workload', 'commitment')
CATEGORY_COUNTS = {
    'gender': len(Gender) - 1,
    'ethnicity': len(Ethnicity) - 1,
    'workload': len(Workload) - 1,
    'commitment': 2,
}


def default_rule_config():
    rules = {
        key: {
            'mode': 'hard' if key == 'commitment' else 'soft',
            'aim': {'gender': 'pairing', 'ethnicity': 'diversity'}.get(key, 'similarity'),
            'min_categories': 2, 'max_categories': 1, 'max_per_category': None,
        }
        for key in CATEGORY_COUNTS
    }
    rules['c_score'] = {
        'mode': 'ignore', 'aim': 'similarity', 'max_spread': 10,
        'bands': [[0, 39.99], [40, 69.99], [70, 100]],
    }
    return {'min_team_size': 4, 'max_team_size': 5, 'order': list(RULE_KEYS), 'rules': rules}


def _whole_number(value, maximum, label):
    if type(value) is not int or not 1 <= value <= maximum:
        raise AllocationError(f'{label} must be a whole number from 1 to {maximum}.')
    return value


def _mark(value):
    if type(value) not in (int, float) or not 0 <= value <= 100:
        raise AllocationError('C-score limits must be numbers between 0 and 100.')
    mark = Decimal(str(value))
    if mark != mark.quantize(Decimal('0.01')):
        raise AllocationError('C-score limits can have up to two decimal places.')
    return mark


def _check_score_rule(rule):
    _mark(rule.get('max_spread'))
    bands = rule.get('bands')
    if not isinstance(bands, list) or not 1 <= len(bands) <= 10:
        raise AllocationError('Enter between one and ten C-score bands.')
    previous_end = -1
    for band in bands:
        if not isinstance(band, list) or len(band) != 2:
            raise AllocationError('Each C-score band needs a lower and an upper mark.')
        start, end = map(_mark, band)
        if start > end or start <= previous_end:
            raise AllocationError('Enter C-score bands in ascending order without overlap.')
        previous_end = end


def validate_rule_config(config):
    if not isinstance(config, dict):
        raise AllocationError('Project allocation settings must be an object.')
    minimum = _whole_number(config.get('min_team_size'), 10, 'Minimum team size')
    maximum = _whole_number(config.get('max_team_size'), 10, 'Maximum team size')
    if minimum > maximum:
        raise AllocationError('Minimum team size cannot exceed maximum team size.')
    order = config.get('order')
    if not isinstance(order, list) or len(order) != len(RULE_KEYS) or any(order.count(key) != 1 for key in RULE_KEYS):
        raise AllocationError('List each allocation rule exactly once in the priority order.')
    rules = config.get('rules')
    if not isinstance(rules, dict) or set(rules) != set(RULE_KEYS):
        raise AllocationError('Settings must include each allocation rule.')
    for key in RULE_KEYS:
        rule = rules[key]
        aims = ('similarity', 'diversity', 'pairing') if key == 'gender' else ('similarity', 'diversity')
        if not isinstance(rule, dict) or rule.get('mode') not in ('hard', 'soft', 'ignore'):
            raise AllocationError(f'Choose an enforcement mode for {key}.')
        if rule.get('aim') not in aims:
            raise AllocationError(f'Choose a valid aim for {key}.')
        if key == 'c_score':
            _check_score_rule(rule)
        else:
            _whole_number(rule.get('min_categories'), CATEGORY_COUNTS[key], f'Minimum {key} categories')
            _whole_number(rule.get('max_categories'), CATEGORY_COUNTS[key], f'Maximum {key} categories')
            cap = rule.get('max_per_category')
            if cap is not None:
                _whole_number(cap, 10, f'Maximum students per {key} category')
    return config


def options_for_rules(config):
    if config is None:
        return DEFAULT_ALLOCATION_OPTIONS
    validate_rule_config(config)
    return AllocationOptions(
        min_team_size=config['min_team_size'],
        max_team_size=config['max_team_size'],
        c_score_target=Decimal(str(config['rules']['c_score']['max_spread'])),
        rule_config=config,
        **{f'{key}_mode': rule['mode'] for key, rule in config['rules'].items()},
    )
