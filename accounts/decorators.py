from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied

from .models import ClinicUser


def patient_required(view):
    @login_required
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if request.user.role != ClinicUser.Role.PATIENT:
            raise PermissionDenied
        return view(request, *args, **kwargs)

    return wrapped
