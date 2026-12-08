from django.test import SimpleTestCase

from allocations.project_allocation_form import ProjectAllocationSettingsForm


def post_data(**overrides):
    """Valid-looking POST data built from the form's own defaults, plus overrides."""
    form = ProjectAllocationSettingsForm(settings=None)
    data = {name: '' if value is None else value for name, value in form.initial.items()}
    data.update(overrides)
    return data


def bound_form(**overrides):
    form = ProjectAllocationSettingsForm(post_data(**overrides), settings=None)
    form.is_valid()
    return form


# ---- add these inside your existing test class, or keep as a new class ----

class ProjectAllocationSettingsFormCoverageTest(SimpleTestCase):

    # line 113: clean() returns early when field-level validation already failed
    def test_clean_returns_early_when_field_validation_fails(self):
        form = ProjectAllocationSettingsForm({}, settings=None)

        self.assertFalse(form.is_valid())
        self.assertIn('min_team_size', form.errors)
        self.assertNotIn('gender_aim', form.errors)
        self.assertFalse(hasattr(form, 'settings'))

    # line 121: non-ignored rule without an aim
    def test_active_rule_requires_an_aim(self):
        for mode in ('soft', 'hard'):
            with self.subTest(mode=mode):
                form = bound_form(gender_mode=mode, gender_aim='')

                self.assertIn('Select an aim for this rule.', form.errors['gender_aim'])

    # line 130: soft rule without a priority
    def test_soft_rule_requires_a_priority(self):
        form = bound_form(gender_mode='soft', gender_aim='diversity', gender_priority='')

        self.assertIn('Select a priority for this soft rule.', form.errors['gender_priority'])

    # line 157: hard pairing has no extra limits to validate
    def test_hard_pairing_needs_no_limits(self):
        form = ProjectAllocationSettingsForm(settings=None)
        rule = {'mode': 'hard', 'aim': 'pairing'}

        form._clean_hard_limits('gender', rule, {})

        self.assertEqual(rule, {'mode': 'hard', 'aim': 'pairing'})
        self.assertFalse(form.errors)

    def test_hard_pairing_does_not_add_limit_errors(self):
        form = bound_form(gender_mode='hard', gender_aim='pairing')

        for name in ('min_categories', 'max_per_category', 'max_categories'):
            self.assertNotIn(f'gender_{name}', form.errors)

    # lines 162-163: unparsable C-score bands
    def test_invalid_c_score_bands_are_rejected(self):
        for bands in ('abc', '0-39, 40', '0-39-50'):
            with self.subTest(bands=bands):
                form = bound_form(c_score_mode='hard', c_score_aim='diversity', c_score_bands=bands)

                self.assertIn(
                    'Enter comma-separated ranges with endpoints from 0 to 100.',
                    form.errors['c_score_bands'],
                )

    # lines 167-169: hard diversity on a categorical rule
    def test_hard_diversity_reads_min_categories_and_max_per_category(self):
        form = ProjectAllocationSettingsForm(settings=None)
        rule = {'mode': 'hard', 'aim': 'diversity'}
        values = {'ethnicity_min_categories': 2, 'ethnicity_max_per_category': 3}

        form._clean_hard_limits('ethnicity', rule, values)

        self.assertEqual(rule['min_categories'], 2)
        self.assertEqual(rule['max_per_category'], 3)
        self.assertFalse(form.errors)

    # lines 170-171: hard similarity on a categorical rule
    def test_hard_similarity_reads_max_categories(self):
        form = ProjectAllocationSettingsForm(settings=None)
        rule = {'mode': 'hard', 'aim': 'similarity'}

        form._clean_hard_limits('ethnicity', rule, {'ethnicity_max_categories': 2})

        self.assertEqual(rule['max_categories'], 2)
        self.assertFalse(form.errors)

    # line 175: hard rule with the limit left blank
    def test_hard_rule_requires_its_limit(self):
        cases = (
            ('diversity', 'ethnicity_min_categories'),
            ('similarity', 'ethnicity_max_categories'),
        )
        for aim, field in cases:
            with self.subTest(aim=aim):
                form = bound_form(
                    ethnicity_mode='hard', ethnicity_aim=aim, **{field: ''},
                )

                self.assertIn('Enter the limit for this hard rule.', form.errors[field])

    def test_hard_c_score_similarity_requires_max_spread(self):
        form = bound_form(c_score_mode='hard', c_score_aim='similarity', c_score_max_spread='')

        self.assertIn('Enter the limit for this hard rule.', form.errors['c_score_max_spread'])
