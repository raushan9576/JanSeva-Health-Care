from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied

from accounts.models import ClinicUser


def clinic_admin_required(view):
    @login_required
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        user = request.user
        allowed_roles = {ClinicUser.Role.ADMIN, ClinicUser.Role.STAFF}
        if not user.is_staff or user.role not in allowed_roles:
            raise PermissionDenied
        if not user.is_superuser and not user.has_perm(
            "dashboard.view_clinic_dashboard"
        ):
            raise PermissionDenied
        return view(request, *args, **kwargs)

    return wrapped
