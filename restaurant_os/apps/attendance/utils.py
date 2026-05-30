from datetime import datetime, timedelta, date
from decimal import Decimal


def get_active_shift(user, branch, target_date):
    """
    Returns the active Shift for a user at a branch on a given date.
    Returns None if no assignment exists for that date.
    """
    from apps.attendance.models import ShiftAssignment

    assignment = ShiftAssignment.objects.filter(
        user=user,
        branch=branch,
        is_active=True,
        effective_from__lte=target_date,
    ).filter(
        # effective_to is null (ongoing) OR effective_to >= target_date
        effective_to__isnull=True
    ).select_related('shift').first()

    if not assignment:
        # Also check assignments with an end date
        assignment = ShiftAssignment.objects.filter(
            user=user,
            branch=branch,
            is_active=True,
            effective_from__lte=target_date,
            effective_to__gte=target_date,
        ).select_related('shift').first()

    return assignment.shift if assignment else None


def get_policy(branch):
    """
    Returns the AttendancePolicy for a branch.
    Falls back to Django settings defaults if no policy exists.
    """
    from apps.attendance.models import AttendancePolicy
    from django.conf import settings

    try:
        return branch.attendance_policy
    except AttendancePolicy.DoesNotExist:
        # Return a mock object using settings defaults
        class DefaultPolicy:
            late_grace_minutes       = getattr(settings, 'ATTENDANCE_LATE_GRACE_MINUTES', 10)
            early_out_grace_minutes  = getattr(settings, 'ATTENDANCE_EARLY_OUT_GRACE_MINUTES', 15)
            minimum_work_hours       = Decimal(str(getattr(settings, 'ATTENDANCE_MINIMUM_WORK_HOURS', 4)))
            overtime_threshold_hours = Decimal('9.0')
            auto_checkout_hours      = 12

        return DefaultPolicy()


def is_late(check_in: datetime, shift, policy) -> bool:
    """
    Returns True if check_in is after (shift.start_time + grace minutes).
    Handles overnight shifts correctly.
    """
    if shift is None:
        return False

    tz         = check_in.tzinfo
    check_date = check_in.date()

    # Build the deadline: shift start + grace
    deadline = datetime.combine(check_date, shift.start_time, tzinfo=tz)
    deadline = deadline + timedelta(minutes=policy.late_grace_minutes)

    # For overnight shifts starting after midnight reference
    if shift.is_overnight and check_in.time() < shift.start_time:
        # check_in is after midnight — shift started the day before
        deadline = datetime.combine(
            check_date - timedelta(days=1), shift.start_time, tzinfo=tz
        ) + timedelta(minutes=policy.late_grace_minutes)

    return check_in > deadline


def is_early_out(check_out: datetime, shift, policy) -> bool:
    """
    Returns True if check_out is before (shift.end_time - grace minutes).
    Handles overnight shifts correctly.
    """
    if shift is None:
        return False

    tz         = check_out.tzinfo
    check_date = check_out.date()

    end_dt = datetime.combine(check_date, shift.end_time, tzinfo=tz)

    # Overnight: end_time is on the next calendar day
    if shift.is_overnight:
        if check_out.time() < shift.end_time:
            # already past midnight, end is today
            pass
        else:
            # not yet past midnight, end is tomorrow
            end_dt = datetime.combine(
                check_date + timedelta(days=1), shift.end_time, tzinfo=tz
            )

    deadline = end_dt - timedelta(minutes=policy.early_out_grace_minutes)
    return check_out < deadline


def compute_work_duration(check_in: datetime, check_out: datetime,
                          break_logs, policy) -> tuple:
    """
    Returns (work_duration_minutes, overtime_minutes).
    Subtracts total break time from gross duration.
    Handles overnight shifts (check_out < check_in adds 24h).
    """
    if not check_in or not check_out:
        return (0, 0)

    gross_minutes = int((check_out - check_in).total_seconds() / 60)

    # Handle overnight: if somehow negative, add 24h
    if gross_minutes < 0:
        gross_minutes += 24 * 60

    # Subtract completed breaks
    total_break_minutes = sum(
        (bl.duration_minutes or 0)
        for bl in break_logs
        if bl.duration_minutes is not None
    )

    work_minutes = max(gross_minutes - total_break_minutes, 0)

    # Overtime
    threshold_minutes = int(float(policy.overtime_threshold_hours) * 60)
    overtime_minutes  = max(work_minutes - threshold_minutes, 0)

    return (work_minutes, overtime_minutes)


def get_attendance_status(is_late_flag: bool, is_early_out_flag: bool,
                          work_duration_minutes: int, policy) -> str:
    """
    Derives final status from attendance flags.
    Priority: HALF_DAY > LATE > EARLY_OUT > PRESENT
    """
    from apps.attendance.models import AttendanceRecord

    min_minutes = int(float(policy.minimum_work_hours) * 60)

    if work_duration_minutes is not None and work_duration_minutes < min_minutes:
        return AttendanceRecord.Status.HALF_DAY

    if is_late_flag:
        return AttendanceRecord.Status.LATE

    if is_early_out_flag:
        return AttendanceRecord.Status.EARLY_OUT

    return AttendanceRecord.Status.PRESENT