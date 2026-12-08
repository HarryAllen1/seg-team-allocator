from unittest import TestCase

from allocations.services.allocation import DEFAULT_ALLOCATION_OPTIONS, AllocationError
from allocations.services.project_rules import (
    default_rule_config,
    options_for_rules,
    validate_rule_config,
)


class ProjectRulesTests(TestCase):
    def assertRejected(self, config, message):
        with self.assertRaisesRegex(AllocationError, message):
            validate_rule_config(config)

    def test_no_config_uses_the_default_options(self):
        self.assertIs(options_for_rules(None), DEFAULT_ALLOCATION_OPTIONS)

    def test_config_must_be_an_object(self):
        self.assertRejected(['not', 'a', 'dict'], 'must be an object')

    def test_team_sizes_must_be_whole_numbers_in_range(self):
        for value in (0, 11, '4', 4.0, True):
            with self.subTest(value=value):
                config = default_rule_config()
                config['min_team_size'] = value
                self.assertRejected(config, 'Minimum team size must be a whole number from 1 to 10')

    def test_order_must_list_each_rule_once(self):
        for order in (None, ['c_score'], ['c_score', 'c_score', 'gender', 'ethnicity', 'workload']):
            with self.subTest(order=order):
                config = default_rule_config()
                config['order'] = order
                self.assertRejected(config, 'exactly once in the priority order')

    def test_every_rule_must_be_present(self):
        config = default_rule_config()
        del config['rules']['workload']
        self.assertRejected(config, 'must include each allocation rule')

        config = default_rule_config()
        config['rules'] = None
        self.assertRejected(config, 'must include each allocation rule')

    def test_each_rule_needs_a_valid_mode(self):
        for rule in ('hard', {'mode': 'strict', 'aim': 'pairing'}):
            with self.subTest(rule=rule):
                config = default_rule_config()
                config['rules']['gender'] = rule
                self.assertRejected(config, 'Choose an enforcement mode for gender')

    def test_pairing_is_only_a_valid_aim_for_gender(self):
        config = default_rule_config()
        config['rules']['ethnicity']['aim'] = 'pairing'
        self.assertRejected(config, 'Choose a valid aim for ethnicity')

    def test_score_limits_must_be_marks_with_at_most_two_decimal_places(self):
        for value, message in (
            ('10', 'must be numbers between 0 and 100'),
            (101, 'must be numbers between 0 and 100'),
            (True, 'must be numbers between 0 and 100'),
            (10.555, 'up to two decimal places'),
        ):
            with self.subTest(value=value):
                config = default_rule_config()
                config['rules']['c_score']['max_spread'] = value
                self.assertRejected(config, message)

    def test_score_bands_must_be_a_list_of_one_to_ten_bands(self):
        for bands in (None, [], [[index * 10, index * 10 + 5] for index in range(11)]):
            with self.subTest(bands=bands):
                config = default_rule_config()
                config['rules']['c_score']['bands'] = bands
                self.assertRejected(config, 'between one and ten C-score bands')

    def test_each_score_band_needs_a_lower_and_upper_mark(self):
        for band in (40, [40], [40, 50, 60]):
            with self.subTest(band=band):
                config = default_rule_config()
                config['rules']['c_score']['bands'] = [[0, 39.99], band]
                self.assertRejected(config, 'needs a lower and an upper mark')
