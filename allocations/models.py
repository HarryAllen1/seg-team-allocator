from typing import ClassVar

from django.contrib.auth.models import AbstractUser
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models.functions import Lower

from allocations import choices


class User(AbstractUser):
    """A user of the group allocation application.

    AbstractUser already provides username, first_name, last_name, email,
    password and is_superuser (amongst others). We redefine first_name,
    last_name and email so that they are required, and so that no two users
    can share an email address.
    """

    first_name = models.CharField(max_length=50)
    last_name = models.CharField(max_length=50)
    email = models.EmailField(unique=True)

    Gender = choices.Gender
    Ethnicity = choices.Ethnicity
    Workload = choices.Workload

    gender = models.PositiveSmallIntegerField(
        choices=Gender.choices,
        default=Gender.NOT_PROVIDED,
    )
    ethnicity = models.PositiveSmallIntegerField(
        choices=Ethnicity.choices,
        default=Ethnicity.NOT_PROVIDED,
    )
    # student's average mark between 0-100
    c_score = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        blank=True,
        null=True,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
    )

    committed = models.BooleanField(default=True)

    workload = models.PositiveSmallIntegerField(
        choices=Workload.choices,
        default=Workload.NOT_PROVIDED,
    )

    class Meta:
        ordering: ClassVar[list[str]] = ['last_name', 'first_name']
        constraints: ClassVar[list[models.UniqueConstraint]] = [
            models.UniqueConstraint(
                Lower('email'),
                name='user_email_case_insensitive_unique',
            ),
        ]

    @property
    def is_student(self):
        """Staff and superusers run allocations. Everyone else is a student."""
        return not (self.is_staff or self.is_superuser)

    def save(self, *args, **kwargs):
        self.email = self.email.lower()
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.get_full_name()} ({self.username})'


class Team(models.Model):
    """A team whose members are users of the group allocation application."""

    name = models.CharField(max_length=100, unique=True)
    members = models.ManyToManyField(User, related_name='teams', blank=True)

    class Meta:
        ordering: ClassVar[list[str]] = ['name']

    def __str__(self):
        return self.name


class Project(models.Model):
    """A project workspace created by a user."""

    name = models.CharField('project name', max_length=150)
    created_by = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='projects',
    )
    members = models.ManyToManyField(
        User,
        related_name='member_projects',
        blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    allocation_rules = models.JSONField(blank=True, null=True)

    class Meta:
        ordering: ClassVar[list[str]] = ['name']

    def __str__(self):
        return self.name


class ProjectTeam(models.Model):
    """A team allocation belonging to one project."""

    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name='teams',
    )
    name = models.CharField(max_length=100)
    members = models.ManyToManyField(
        User,
        related_name='project_teams',
        blank=True,
    )

    class Meta:
        ordering: ClassVar[list[str]] = ['name']
        constraints: ClassVar[list[models.UniqueConstraint]] = [
            models.UniqueConstraint(
                fields=['project', 'name'],
                name='project_team_name_unique',
            ),
        ]

    def __str__(self):
        return f'{self.project}: {self.name}'
