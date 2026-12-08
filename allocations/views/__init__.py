"""The views of the application.

The views are grouped into modules. They are all imported here, so that
other code can keep using them as views.home, views.user_list, and so on.
"""

from .allocation_views import allocations
from .cohort_views import upload_cohort
from .export_views import export_allocation, export_project_allocation
from .project_import_views import project_import_cohort
from .project_member_views import project_add_users, project_remove_all_members
from .project_views import (
    project_allocation_settings,
    project_assign_teams,
    project_delete,
    project_detail,
    project_list,
    project_remove_member,
    project_update,
    project_update_members,
)
from .session_views import dashboard, home, log_in, log_out, register
from .user_management_views import (
    password,
    profile,
    superuser_required,
    user_auto_assign,
    user_create,
    user_delete,
    user_detail,
    user_list,
    user_move,
    user_update,
)

__all__ = [
    "allocations",
    "dashboard",
    "export_allocation",
    "export_project_allocation",
    "home",
    "log_in",
    "log_out",
    "password",
    "profile",
    "project_add_users",
    "project_allocation_settings",
    "project_assign_teams",
    "project_delete",
    "project_detail",
    "project_import_cohort",
    "project_list",
    "project_remove_all_members",
    "project_remove_member",
    "project_update",
    "project_update_members",
    "register",
    "superuser_required",
    "upload_cohort",
    "user_auto_assign",
    "user_create",
    "user_delete",
    "user_detail",
    "user_list",
    "user_move",
    "user_update",
]
