"""The views of the application.

The views are grouped into modules. They are all imported here, so that
other code can keep using them as views.home, views.user_list, and so on.
"""

from .allocation_views import allocations
from .cohort_views import upload_cohort
from .export_views import export_allocation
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
    "home",
    "log_in",
    "log_out",
    "password",
    "profile",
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
