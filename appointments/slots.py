from datetime import datetime, timedelta

from django.utils import timezone

from doctors.models import (
    DoctorAvailabilityException,
    DoctorSchedule,
    clinic_operating_hours,
)

from .models import Appointment


def available_slots_for(doctor, appointment_date):
    if not doctor.is_active or appointment_date < timezone.localdate():
        return []

    appointments = list(
        Appointment.objects.select_related("schedule").filter(
            doctor=doctor,
            appointment_date=appointment_date,
            reserved_slot__isnull=False,
        )
    )
    reserved_times = {appointment.start_time for appointment in appointments}
    appointment_intervals = [
        (
            appointment.start_time,
            (
                datetime.combine(appointment_date, appointment.start_time)
                + timedelta(
                    minutes=appointment.schedule.effective_slot_duration_minutes
                )
            ).time(),
        )
        for appointment in appointments
    ]
    now = timezone.localtime()
    slots = set()
    opening_time, closing_time = clinic_operating_hours()
    if opening_time is None or closing_time is None:
        return []
    exceptions = list(
        DoctorAvailabilityException.objects.filter(
            doctor=doctor,
            date=appointment_date,
            is_active=True,
        )
    )
    if any(exception.start_time is None for exception in exceptions):
        return []
    schedules = DoctorSchedule.objects.filter(
        doctor=doctor,
        doctor__is_active=True,
        weekday=appointment_date.weekday(),
        is_active=True,
    ).prefetch_related("breaks")
    for schedule in schedules:
        if (
            schedule.start_time.second
            or schedule.start_time.microsecond
            or schedule.end_time.second
            or schedule.end_time.microsecond
        ):
            continue
        interval = timedelta(minutes=schedule.effective_slot_duration_minutes)
        current = datetime.combine(appointment_date, schedule.start_time)
        end = datetime.combine(appointment_date, schedule.end_time)
        breaks = list(schedule.breaks.all())
        while current + interval <= end:
            slot = current.time()
            slot_end = (current + interval).time()
            slot_is_past = (
                appointment_date == now.date()
                and slot <= now.time().replace(second=0, microsecond=0)
            )
            overlaps_break = any(
                item.start_time < slot_end and item.end_time > slot
                for item in breaks
            )
            overlaps_exception = any(
                exception.start_time < slot_end
                and exception.end_time > slot
                for exception in exceptions
            )
            overlaps_appointment = any(
                appointment_start < slot_end and appointment_end > slot
                for appointment_start, appointment_end in appointment_intervals
            )
            inside_clinic_hours = (
                slot >= opening_time and slot_end <= closing_time
            )
            if (
                inside_clinic_hours
                and not slot_is_past
                and slot not in reserved_times
                and not overlaps_break
                and not overlaps_exception
                and not overlaps_appointment
            ):
                slots.add(slot)
            current += interval
    return sorted(slots)


def schedule_for_slot(schedules, appointment_date, start_time):
    slot_start = datetime.combine(appointment_date, start_time)
    for schedule in schedules:
        schedule_start = datetime.combine(
            appointment_date,
            schedule.start_time,
        )
        schedule_end = datetime.combine(
            appointment_date,
            schedule.end_time,
        )
        interval = timedelta(minutes=schedule.effective_slot_duration_minutes)
        elapsed = slot_start - schedule_start
        if (
            elapsed.total_seconds() >= 0
            and elapsed.total_seconds() % interval.total_seconds() == 0
            and slot_start + interval <= schedule_end
        ):
            return schedule
    return None

