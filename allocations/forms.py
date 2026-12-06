from typing import ClassVar

from django import forms
from django.contrib.auth.forms import (
    AuthenticationForm,
    PasswordChangeForm,
    SetPasswordMixin,
    UserCreationForm,
)

from .models import Project, User


class BootstrapFormMixin:
    """Add Bootstrap's CSS classes to the input widgets of a form."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            if isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs['class'] = 'form-check-input'
            else:
                field.widget.attrs['class'] = 'form-control'


class LogInForm(BootstrapFormMixin, AuthenticationForm):
    """Form to log in with a username and password."""


class UserEmailFormMixin:
    """Normalize email addresses and reject case-insensitive duplicates."""

    def clean_email(self):
        email = self.cleaned_data['email'].lower()
        users = User.objects.filter(email__iexact=email)
        if self.instance.pk is not None:
            users = users.exclude(pk=self.instance.pk)
        if users.exists():
            raise forms.ValidationError('A user with this email address already exists.')
        return email


class OptionalProfileFieldsMixin:
    """Let the gender, ethnicity and workload fields be left blank, so the user keeps their current value.

    For a new user the current value is the model's default, "Not provided".
    """

    OPTIONAL_FIELDS = ('gender', 'ethnicity', 'workload')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in self.OPTIONAL_FIELDS:
            self.fields[name].required = False

    def clean(self):
        cleaned_data = super().clean()
        for name in self.OPTIONAL_FIELDS:
            # A blank choice is cleaned to '' and not to None.
            if cleaned_data.get(name) in (None, ''):
                cleaned_data[name] = getattr(self.instance, name)
        return cleaned_data


class StudentRegistrationForm(BootstrapFormMixin, UserEmailFormMixin, OptionalProfileFieldsMixin, UserCreationForm):
    """Form for a student to create their own account.

    The C-score is not included. It is only set by the department head, through the marks file.
    """

    class Meta:
        model = User
        fields: ClassVar[list[str]] = [
            'username',
            'first_name',
            'last_name',
            'email',
            'gender',
            'ethnicity',
            'committed',
            'workload',
        ]
        help_texts: ClassVar[dict[str, str]] = {
            'committed': (
                'Tick this if you are committed to the project. '
                'Students are placed in teams with others who gave the same answer.'
            ),
        }


class PasswordForm(BootstrapFormMixin, PasswordChangeForm):
    """Form for a logged in user to change their own password."""

    # Replace Django's new_password1 and new_password2 fields with clearer names.
    new_password1 = None  # pyright: ignore[reportIncompatibleVariableOverride, reportAssignmentType]
    new_password2 = None  # pyright: ignore[reportIncompatibleVariableOverride, reportAssignmentType]
    new_password, new_password_confirmation = SetPasswordMixin.create_password_fields(
        label1='New password', label2='New password confirmation'
    )
    def __init__(self, *args, **kwargs):
        self.field_order = ('old_password', 'new_password', 'new_password_confirmation')
        super().__init__(*args, **kwargs)

    def clean(self):
        self.validate_passwords('new_password', 'new_password_confirmation')
        self.validate_password_for_user(self.user, 'new_password_confirmation')
        return super().clean()

    def save(self, commit=True):
        return self.set_password_and_save(self.user, 'new_password', commit=commit)


class ProfileForm(BootstrapFormMixin, UserEmailFormMixin, forms.ModelForm):
    """Form for a logged in user to edit their own profile."""

    class Meta:
        model = User
        fields: ClassVar[list[str]] = ['username', 'first_name', 'last_name', 'email']


class UserCreateForm(BootstrapFormMixin, UserEmailFormMixin, OptionalProfileFieldsMixin, UserCreationForm):
    """Form for a superuser to create a new user, including a password."""

    # Replace Django's password1 and password2 fields with clearer names.
    password1 = None
    password2 = None
    password, password_confirmation = SetPasswordMixin.create_password_fields()

    class Meta:
        model = User
        fields: ClassVar[list[str]] = [
            'username',
            'first_name',
            'last_name',
            'email',
            'is_superuser',
            'gender',
            'ethnicity',
            'c_score',
            'committed',
            'workload',
        ]

    def validate_passwords(self, password1_field_name='password', password2_field_name='password_confirmation'):
        super().validate_passwords(password1_field_name, password2_field_name)

    def validate_password_for_user(self, user, password_field_name='password_confirmation'):
        super().validate_password_for_user(user, password_field_name)

    def set_password_and_save(self, user, password_field_name='password', commit=True):
        return super().set_password_and_save(user, password_field_name, commit)


class UserUpdateForm(BootstrapFormMixin, UserEmailFormMixin, OptionalProfileFieldsMixin, forms.ModelForm):
    """Form for a superuser to update the details of any user."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['c_score'].required = False

    def clean_c_score(self):
        return self.cleaned_data.get('c_score')

    class Meta:
        model = User
        fields: ClassVar[list[str]] = [
            'username',
            'first_name',
            'last_name',
            'email',
            'is_superuser',
            'gender',
            'ethnicity',
            'c_score',
            'committed',
            'workload',
        ]


class ProjectForm(BootstrapFormMixin, forms.ModelForm):
    """Create or update a project."""

    class Meta:
        model = Project
        fields: ClassVar[list[str]] = ['name']


class ProjectMembersForm(BootstrapFormMixin, forms.Form):
    """Choose users not yet assigned to a project."""

    def __init__(self, *args, project, **kwargs):
        super().__init__(*args, **kwargs)
        self.project = project
        self.fields['members'] = forms.ModelMultipleChoiceField(
            queryset=User.objects.filter(is_staff=False, is_superuser=False).exclude(
                pk__in=project.members.values('pk'),
            ),
            required=False,
            label='Users to add',
            widget=forms.SelectMultiple(attrs={'size': 8, 'class': 'form-select'}),
        )

    def save(self):
        self.project.members.add(*self.cleaned_data['members'])


# Rejects a name that does not end in .csv and a file larger than 2 MB, with a readable message
# (Note: File size is not too necessary and may be removed)
MAX_UPLOAD_BYTES = 2 * 1024 * 1024  # 2 MB is far more than ~300 students need


def _check_csv_upload(upload):
    """Shared checks for the uploaded CSV files: the extension and the size."""
    if not upload.name.lower().endswith('.csv'):
        raise forms.ValidationError('Please upload a file with a .csv extension.')
    if upload.size > MAX_UPLOAD_BYTES:
        raise forms.ValidationError('The file is larger than 2 MB. Check that it is the right file.')
    return upload


class CohortUploadForm(BootstrapFormMixin, forms.Form):
    """Form for a logged in user to upload a registrations CSV file, and optionally a marks file."""

    file = forms.FileField(
        label='Registrations CSV file',
        help_text='One row per student. Required columns: first_name, last_name, email. '
        'Optional: gender, ethnicity, c-score, and any other columns.',
        widget=forms.ClearableFileInput(attrs={'accept': '.csv,text/csv'}),
    )
    marks_file = forms.FileField(
        label='Marks CSV file (optional)',
        required=False,
        help_text='Columns: name, email, c-score. Students are matched to the registrations file by email.',
        widget=forms.ClearableFileInput(attrs={'accept': '.csv,text/csv'}),
    )

    def clean_file(self):
        return _check_csv_upload(self.cleaned_data['file'])

    def clean_marks_file(self):
        upload = self.cleaned_data['marks_file']
        return _check_csv_upload(upload) if upload else None
