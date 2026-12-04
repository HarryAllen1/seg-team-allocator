from django import forms

from allocations.services.allocation import AllocationError, percentage
from allocations.services.project_rules import (
    CATEGORY_COUNTS,
    default_rule_config,
    validate_rule_config,
)

RULE_LABELS = {
    'gender': 'Gender',
    'ethnicity': 'Ethnicity',
    'workload': 'Workload',
    'commitment': 'Commitment',
    'c_score': 'C-score',
}
MODES = [('hard', 'Hard'), ('soft', 'Soft'), ('ignore', 'Ignore')]
AIMS = [('diversity', 'Diversity'), ('similarity', 'Similarity')]
PRIORITIES = [(number, str(number)) for number in range(1, len(RULE_LABELS) + 1)]
CATEGORICAL_LIMITS = {'diversity': ('min_categories', 'max_per_category'), 'similarity': ('max_categories',)}
C_SCORE_LIMITS = {'diversity': ('bands',), 'similarity': ('max_spread',)}


class ProjectAllocationSettingsForm(forms.Form):
    # edit rule modes and aims along with priorities and hard limits

    min_team_size = forms.IntegerField(label='Minimum team size', min_value=1, max_value=10)
    max_team_size = forms.IntegerField(label='Maximum team size', min_value=1, max_value=10)

    def __init__(self, *args, settings, **kwargs):
        super().__init__(*args, **kwargs)
        self.rule_config = default_rule_config() if settings is None else settings
        self.initial.update(
            min_team_size=self.rule_config['min_team_size'],
            max_team_size=self.rule_config['max_team_size'],
        )
        priorities = {key: number for number, key in enumerate(self.rule_config['order'], start=1)}
        for key, rule in self.rule_config['rules'].items():
            aims = [*AIMS, ('pairing', 'Pairing')] if key == 'gender' else AIMS
            self._add_rule_field(key, 'mode', forms.ChoiceField(choices=MODES, label='Mode'))
            self._add_rule_field(key, 'aim', forms.ChoiceField(
                choices=[('', 'Select aim'), *aims], label='Aim', required=False,
            ))
            self._add_rule_field(key, 'priority', forms.TypedChoiceField(
                choices=[('', 'Select priority'), *PRIORITIES], coerce=int, empty_value=None,
                label='Soft priority', required=False,
            ))
            self.initial[f'{key}_priority'] = priorities[key]
            if key == 'c_score':
                self._add_rule_field(key, 'max_spread', forms.DecimalField(
                    min_value=0, max_value=100, decimal_places=2, label='Maximum C-score spread',
                    help_text='Maximum gap in percentage points between known marks in a team.', required=False,
                ))
                self._add_rule_field(key, 'bands', forms.CharField(
                    label='C-score bands', max_length=1000, required=False,
                    help_text='Separate inclusive ranges with commas, for example 0-39.99, 40-69.99, 70-100. '
                    'Each team must have a known mark in every band.',
                ))
                self.initial[f'{key}_bands'] = ', '.join(f'{low}-{high}' for low, high in rule['bands'])
            else:
                self._add_rule_field(key, 'min_categories', forms.IntegerField(
                    min_value=1, max_value=CATEGORY_COUNTS[key], label='Minimum distinct categories', required=False,
                ))
                self._add_rule_field(key, 'max_per_category', forms.IntegerField(
                    min_value=1, max_value=10, label='Maximum per category', required=False,
                    help_text='Leave blank for no cap.',
                ))
                self._add_rule_field(key, 'max_categories', forms.IntegerField(
                    min_value=1, max_value=CATEGORY_COUNTS[key], label='Maximum distinct categories', required=False,
                ))
        for field in self.fields.values():
            if isinstance(field.widget, forms.Select):
                field.widget.attrs['class'] = 'form-select'
            else:
                field.widget.attrs['class'] = 'form-control'
        if self.is_bound:
            self._discard_inactive_fields()

    def _add_rule_field(self, key, name, field):
        self.fields[f'{key}_{name}'] = field
        self.initial[f'{key}_{name}'] = self.rule_config['rules'][key].get(name)

    def rule_sections(self):
        for key, label in RULE_LABELS.items():
            limits = C_SCORE_LIMITS if key == 'c_score' else CATEGORICAL_LIMITS
            yield {
                'label': label,
                'mode': self[f'{key}_mode'],
                'aim': self[f'{key}_aim'],
                'priority': self[f'{key}_priority'],
                'hard_fields': [(aim, self[f'{key}_{name}']) for aim, names in limits.items() for name in names],
            }

    def _discard_inactive_fields(self):
        data = self.data.copy()
        for key in RULE_LABELS:
            mode = data.get(self.add_prefix(f'{key}_mode'))
            aim = data.get(self.add_prefix(f'{key}_aim'))
            if mode == 'ignore':
                data.pop(self.add_prefix(f'{key}_aim'), None)
            if mode != 'soft':
                data.pop(self.add_prefix(f'{key}_priority'), None)
            limits = C_SCORE_LIMITS if key == 'c_score' else CATEGORICAL_LIMITS
            for limit_aim, names in limits.items():
                if mode != 'hard' or aim != limit_aim:
                    for name in names:
                        data.pop(self.add_prefix(f'{key}_{name}'), None)
        self.data = data

    def clean(self):
        cleaned_data = super().clean()
        if self.errors:
            return cleaned_data

        order = {}
        rules = {}
        for key in RULE_LABELS:
            mode = cleaned_data[f'{key}_mode']
            aim = cleaned_data[f'{key}_aim']
            if mode != 'ignore' and not aim:
                self.add_error(f'{key}_aim', 'Select an aim for this rule.')
            rule = dict(self.rule_config['rules'][key], mode=mode)
            if aim:
                rule['aim'] = aim
            rules[key] = rule

            if mode == 'soft':
                rank = cleaned_data[f'{key}_priority']
                if rank is None:
                    self.add_error(f'{key}_priority', 'Select a priority for this soft rule.')
                elif rank in order:
                    self.add_error(f'{key}_priority', f'Priority {rank} is already used by {RULE_LABELS[order[rank]]}.')
                else:
                    order[rank] = key
            if mode == 'hard' and aim:
                self._clean_hard_limits(key, rule, cleaned_data)

        if self.errors:
            return cleaned_data

        soft_order = [order[rank] for rank in sorted(order)]
        config = {
            'min_team_size': cleaned_data['min_team_size'],
            'max_team_size': cleaned_data['max_team_size'],
            'order': soft_order + [key for key in self.rule_config['order'] if key not in soft_order],
            'rules': rules,
        }
        try:
            self.settings = validate_rule_config(config)
        except AllocationError as error:
            raise forms.ValidationError(str(error)) from error
        return cleaned_data

    def _clean_hard_limits(self, key, rule, values):
        aim = rule['aim']
        if aim == 'pairing':
            return
        if key == 'c_score' and aim == 'diversity':
            field = f'{key}_bands'
            try:
                rule['bands'] = _parse_bands(values[field])
            except (AllocationError, ValueError):
                self.add_error(field, 'Enter comma-separated ranges with endpoints from 0 to 100.')
            return
        if key == 'c_score':
            limit = 'max_spread'
        elif aim == 'diversity':
            limit = 'min_categories'
            rule['max_per_category'] = values[f'{key}_max_per_category']
        else:
            limit = 'max_categories'
        field = f'{key}_{limit}'
        value = values[field]
        if value is None:
            self.add_error(field, 'Enter the limit for this hard rule.')
        else:
            rule[limit] = float(value) if key == 'c_score' else value


def _parse_bands(raw):
    bands = []
    for band in raw.split(','):
        low, high = band.split('-')
        bands.append([float(percentage(bound.strip(), 'Band endpoint')) for bound in (low, high)])
    return bands
