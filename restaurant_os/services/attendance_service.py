import json
from decimal import Decimal
from datetime import date, timedelta
from django.db import transaction
from django.utils import timezone

from apps.attendance.models import (
    Shift, ShiftAssignment, AttendancePolicy,
    AttendanceRecord, BreakLog, MonthlyAttendanceSummary,
)
from apps.accounts.models import Branch, User
from apps.attendance.utils import (
    get_active_shift, get_policy,
    is_late, is_early_out,
    compute_work_duration, get_attendance_status,
)


# ── Face Recognition Helper ───────────────────────────────────────────────────

FACE_RECOGNITION_AVAILABLE = False

try:
    import face_recognition
    import numpy as np
    FACE_RECOGNITION_AVAILABLE = True
except ImportError:
    pass


def _load_image_from_base64(image_data: str):
    """Decodes a base64 image string into a numpy array for face_recognition."""
    import base64
    import io
    from PIL import Image
    import numpy as np

    # Strip data URL prefix if present (data:image/jpeg;base64,...)
    if ',' in image_data:
        image_data = image_data.split(',', 1)[1]

    img_bytes = base64.b64decode(image_data)
    img       = Image.open(io.BytesIO(img_bytes)).convert('RGB')
    return np.array(img)


def _encode_face(image_data: str) -> list:
    """
    Detects and encodes the first face in the image.
    Returns a list of 128 floats.
    Raises ValueError if no face is found.
    """
    if not FACE_RECOGNITION_AVAILABLE:
        raise RuntimeError("face_recognition library is not installed")

    img      = _load_image_from_base64(image_data)
    encodings = face_recognition.face_encodings(img)

    if not encodings:
        raise ValueError("No face detected in the image. Please retake with better lighting.")

    return encodings[0].tolist()


def _find_matching_user(image_data: str, branch: Branch, tolerance: float = 0.5):
    """
    Compares the face in image_data against all registered staff at the branch.
    Returns (user, confidence_distance) or raises ValueError.
    """
    if not FACE_RECOGNITION_AVAILABLE:
        raise RuntimeError("face_recognition library is not installed")

    import numpy as np

    img       = _load_image_from_base64(image_data)
    encodings = face_recognition.face_encodings(img)

    if not encodings:
        raise ValueError("No face detected in image")

    unknown_encoding = encodings[0]

    # Load all registered staff at this branch
    staff = User.objects.filter(
        branch=branch, is_active=True, face_encoding__isnull=False
    )

    best_match    = None
    best_distance = 1.0

    for user in staff:
        known_encoding = np.array(user.face_encoding)
        distances      = face_recognition.face_distance([known_encoding], unknown_encoding)
        distance       = distances[0]

        if distance < tolerance and distance < best_distance:
            best_distance = distance
            best_match    = user

    if best_match is None:
        raise ValueError("Face not recognized. Please try again or check-in manually.")

    return best_match, float(best_distance)


# ── Attendance Service ────────────────────────────────────────────────────────

class AttendanceService:

    # ── Face Registration ─────────────────────────────────────────────────────

    @staticmethod
    def register_face(user: User, image_data: str) -> User:
        """
        Encodes a face from a base64 image and stores it in User.face_encoding.
        Raises RuntimeError if face_recognition is not installed.
        Raises ValueError if no face is detected.
        """
        encoding = _encode_face(image_data)
        user.face_encoding = encoding
        user.save(update_fields=['face_encoding'])
        return user

    # ── Check In ─────────────────────────────────────────────────────────────

    @staticmethod
    @transaction.atomic
    def check_in(image_data: str, branch: Branch) -> dict:
        """
        1. Identify staff by face recognition.
        2. Get or create AttendanceRecord for (user, branch, today).
        3. Set check_in, is_late flag.
        4. Returns summary dict.
        """
        user, confidence = _find_matching_user(image_data, branch)
        now              = timezone.now()
        today            = now.date()
        shift            = get_active_shift(user, branch, today)
        policy           = get_policy(branch)

        record, created = AttendanceRecord.objects.get_or_create(
            user=user, branch=branch, date=today,
            defaults={'shift': shift, 'status': AttendanceRecord.Status.PRESENT}
        )

        if record.check_in is not None:
            raise ValueError(f"{user.full_name} has already checked in today at {record.check_in}")

        late_flag        = is_late(now, shift, policy)
        record.check_in  = now
        record.shift     = shift
        record.is_late   = late_flag
        record.check_in_confidence = confidence
        record.save(update_fields=['check_in', 'shift', 'is_late',
                                   'check_in_confidence', 'updated_at'])

        return {
            'user_id':    user.id,
            'full_name':  user.full_name,
            'shift':      shift.name if shift else None,
            'check_in':   str(record.check_in),
            'is_late':    late_flag,
            'confidence': round(confidence, 4),
        }

    # ── Manual Check In (no face recognition) ────────────────────────────────

    @staticmethod
    @transaction.atomic
    def manual_check_in(user: User, branch: Branch, checked_by: User) -> dict:
        """
        Allows a manager to manually check in a staff member.
        Used when face recognition is unavailable.
        """
        now    = timezone.now()
        today  = now.date()
        shift  = get_active_shift(user, branch, today)
        policy = get_policy(branch)

        record, _ = AttendanceRecord.objects.get_or_create(
            user=user, branch=branch, date=today,
            defaults={'shift': shift}
        )

        if record.check_in is not None:
            raise ValueError(f"{user.full_name} has already checked in today")

        late_flag       = is_late(now, shift, policy)
        record.check_in = now
        record.shift    = shift
        record.is_late  = late_flag
        record.note     = f"Manual check-in by {checked_by.full_name}"
        record.save(update_fields=['check_in', 'shift', 'is_late', 'note', 'updated_at'])

        return {
            'user_id':   user.id,
            'full_name': user.full_name,
            'check_in':  str(record.check_in),
            'is_late':   late_flag,
            'manual':    True,
        }

    # ── Check Out ────────────────────────────────────────────────────────────

    @staticmethod
    @transaction.atomic
    def check_out(image_data: str, branch: Branch) -> dict:
        """
        1. Identify staff by face recognition.
        2. Find today's open AttendanceRecord.
        3. Close any open BreakLog entries.
        4. Compute work_duration, overtime, status.
        5. Returns summary dict.
        """
        user, confidence = _find_matching_user(image_data, branch)
        now              = timezone.now()
        today            = now.date()
        policy           = get_policy(branch)

        try:
            record = AttendanceRecord.objects.get(
                user=user, branch=branch, date=today
            )
        except AttendanceRecord.DoesNotExist:
            raise ValueError(f"No check-in record found for {user.full_name} today")

        if record.check_in is None:
            raise ValueError(f"{user.full_name} has not checked in today")

        if record.check_out is not None:
            raise ValueError(f"{user.full_name} has already checked out at {record.check_out}")

        # Close any open break logs
        open_breaks = BreakLog.objects.filter(
            attendance_record=record, break_end__isnull=True
        )
        for b in open_breaks:
            b.break_end        = now
            b.duration_minutes = max(int((now - b.break_start).total_seconds() / 60), 0)
            b.save(update_fields=['break_end', 'duration_minutes'])

        all_breaks = BreakLog.objects.filter(attendance_record=record)

        # Compute duration and status
        work_mins, ot_mins = compute_work_duration(record.check_in, now, all_breaks, policy)
        early_flag         = is_early_out(now, record.shift, policy)
        status             = get_attendance_status(record.is_late, early_flag, work_mins, policy)

        record.check_out             = now
        record.check_out_confidence  = confidence
        record.work_duration_minutes = work_mins
        record.overtime_minutes      = ot_mins
        record.is_early_out          = early_flag
        record.status                = status
        record.save(update_fields=[
            'check_out', 'check_out_confidence', 'work_duration_minutes',
            'overtime_minutes', 'is_early_out', 'status', 'updated_at'
        ])

        return {
            'user_id':               user.id,
            'full_name':             user.full_name,
            'check_out':             str(record.check_out),
            'work_duration_minutes': work_mins,
            'overtime_minutes':      ot_mins,
            'status':                status,
            'confidence':            round(confidence, 4),
        }

    # ── Manual Check Out ──────────────────────────────────────────────────────

    @staticmethod
    @transaction.atomic
    def manual_check_out(user: User, branch: Branch, checked_by: User) -> dict:
        """Manager manually checks out a staff member."""
        now    = timezone.now()
        today  = now.date()
        policy = get_policy(branch)

        try:
            record = AttendanceRecord.objects.get(user=user, branch=branch, date=today)
        except AttendanceRecord.DoesNotExist:
            raise ValueError(f"No attendance record for {user.full_name} today")

        if record.check_out is not None:
            raise ValueError(f"{user.full_name} has already checked out")

        open_breaks = BreakLog.objects.filter(attendance_record=record, break_end__isnull=True)
        for b in open_breaks:
            b.break_end        = now
            b.duration_minutes = max(int((now - b.break_start).total_seconds() / 60), 0)
            b.save(update_fields=['break_end', 'duration_minutes'])

        all_breaks = BreakLog.objects.filter(attendance_record=record)
        work_mins, ot_mins = compute_work_duration(record.check_in, now, all_breaks, policy)
        early_flag         = is_early_out(now, record.shift, policy)
        status             = get_attendance_status(record.is_late, early_flag, work_mins, policy)

        record.check_out             = now
        record.work_duration_minutes = work_mins
        record.overtime_minutes      = ot_mins
        record.is_early_out          = early_flag
        record.status                = status
        record.note                  = f"Manual check-out by {checked_by.full_name}"
        record.save(update_fields=[
            'check_out', 'work_duration_minutes', 'overtime_minutes',
            'is_early_out', 'status', 'note', 'updated_at'
        ])

        return {
            'user_id':               user.id,
            'full_name':             user.full_name,
            'check_out':             str(record.check_out),
            'work_duration_minutes': work_mins,
            'status':                status,
            'manual':                True,
        }

    # ── Break Management ──────────────────────────────────────────────────────

    @staticmethod
    @transaction.atomic
    def start_break(attendance_record_id: int, break_type: str = 'OTHER') -> BreakLog:
        """Creates a new open BreakLog entry."""
        try:
            record = AttendanceRecord.objects.get(id=attendance_record_id)
        except AttendanceRecord.DoesNotExist:
            raise ValueError("Attendance record not found")

        if record.check_out is not None:
            raise ValueError("Cannot start break — staff has already checked out")

        # Close any accidentally open break
        BreakLog.objects.filter(
            attendance_record=record, break_end__isnull=True
        ).update(break_end=timezone.now())

        return BreakLog.objects.create(
            attendance_record=record,
            break_start=timezone.now(),
            break_type=break_type,
        )

    @staticmethod
    @transaction.atomic
    def end_break(attendance_record_id: int) -> BreakLog:
        """Closes the open BreakLog entry and computes duration."""
        try:
            record = AttendanceRecord.objects.get(id=attendance_record_id)
        except AttendanceRecord.DoesNotExist:
            raise ValueError("Attendance record not found")

        open_break = BreakLog.objects.filter(
            attendance_record=record, break_end__isnull=True
        ).last()

        if not open_break:
            raise ValueError("No active break found for this record")

        now                          = timezone.now()
        open_break.break_end         = now
        open_break.duration_minutes  = max(
            int((now - open_break.break_start).total_seconds() / 60), 0
        )
        open_break.save(update_fields=['break_end', 'duration_minutes'])
        return open_break

    # ── Today's Attendance ────────────────────────────────────────────────────

    @staticmethod
    def get_today_attendance(branch: Branch) -> list:
        today = timezone.now().date()
        return (
            AttendanceRecord.objects
            .filter(branch=branch, date=today)
            .select_related('user', 'shift')
            .prefetch_related('breaks')
            .order_by('check_in')
        )

    @staticmethod
    def get_summary(branch: Branch, target_date: date = None) -> dict:
        """Present / absent / late counts for a date."""
        if target_date is None:
            target_date = timezone.now().date()

        records = AttendanceRecord.objects.filter(branch=branch, date=target_date)
        total_staff = branch.staff.filter(is_active=True).count()

        return {
            'date':        str(target_date),
            'total_staff': total_staff,
            'present':     records.filter(check_in__isnull=False).count(),
            'checked_out': records.filter(check_out__isnull=False).count(),
            'absent':      records.filter(status=AttendanceRecord.Status.ABSENT).count(),
            'late':        records.filter(is_late=True).count(),
            'half_day':    records.filter(status=AttendanceRecord.Status.HALF_DAY).count(),
            'on_leave':    records.filter(status=AttendanceRecord.Status.ON_LEAVE).count(),
            'on_break':    BreakLog.objects.filter(
                attendance_record__branch=branch,
                attendance_record__date=target_date,
                break_end__isnull=True,
            ).count(),
        }

    # ── Late Arrivals ─────────────────────────────────────────────────────────

    @staticmethod
    def get_late_arrivals(branch: Branch, target_date: date = None):
        if target_date is None:
            target_date = timezone.now().date()

        return (
            AttendanceRecord.objects
            .filter(branch=branch, date=target_date, is_late=True)
            .select_related('user', 'shift')
            .order_by('check_in')
        )

    # ── Absent List ───────────────────────────────────────────────────────────

    @staticmethod
    def get_absent_list(branch: Branch, target_date: date = None) -> list:
        """
        Returns staff who have a ShiftAssignment for the date
        but no AttendanceRecord (i.e. never checked in).
        """
        if target_date is None:
            target_date = timezone.now().date()

        # Staff assigned to shifts on this date
        assigned_users = ShiftAssignment.objects.filter(
            branch=branch,
            is_active=True,
            effective_from__lte=target_date,
        ).filter(
            effective_to__isnull=True
        ).values_list('user_id', flat=True)

        assigned_with_end = ShiftAssignment.objects.filter(
            branch=branch,
            is_active=True,
            effective_from__lte=target_date,
            effective_to__gte=target_date,
        ).values_list('user_id', flat=True)

        all_assigned = set(list(assigned_users) + list(assigned_with_end))

        # Staff who have already checked in
        checked_in = set(
            AttendanceRecord.objects.filter(
                branch=branch, date=target_date, check_in__isnull=False
            ).values_list('user_id', flat=True)
        )

        absent_ids = all_assigned - checked_in
        return list(
            branch.staff.filter(id__in=absent_ids, is_active=True).values(
                'id', 'full_name', 'email', 'role'
            )
        )

    # ── Staff History ─────────────────────────────────────────────────────────

    @staticmethod
    def get_staff_history(user: User, branch: Branch,
                          start_date: date, end_date: date):
        return (
            AttendanceRecord.objects
            .filter(user=user, branch=branch,
                    date__gte=start_date, date__lte=end_date)
            .select_related('shift')
            .prefetch_related('breaks')
            .order_by('-date')
        )

    # ── Correct Record ────────────────────────────────────────────────────────

    @staticmethod
    @transaction.atomic
    def correct_record(record_id: int, corrected_by: User,
                       new_status: str, note: str = '') -> AttendanceRecord:
        """
        Marks original record as CORRECTED and creates a new corrected record.
        Immutability is preserved — original row is never deleted.
        """
        try:
            original = AttendanceRecord.objects.get(id=record_id)
        except AttendanceRecord.DoesNotExist:
            raise ValueError(f"Attendance record {record_id} not found")

        # Mark original as corrected
        original.status = AttendanceRecord.Status.CORRECTED
        original.save(update_fields=['status', 'updated_at'])

        # Create the correction record
        correction = AttendanceRecord.objects.create(
            user                  = original.user,
            branch                = original.branch,
            shift                 = original.shift,
            date                  = original.date,
            check_in              = original.check_in,
            check_out             = original.check_out,
            work_duration_minutes = original.work_duration_minutes,
            overtime_minutes      = original.overtime_minutes,
            status                = new_status,
            is_late               = original.is_late,
            is_early_out          = original.is_early_out,
            note                  = note or f"Corrected by {corrected_by.full_name}",
            original_record       = original,
        )

        # Recompute monthly summary for the affected month
        AttendanceService.compute_monthly_summary(
            branch=original.branch,
            year=original.date.year,
            month=original.date.month,
        )

        return correction

    # ── Monthly Report ────────────────────────────────────────────────────────

    @staticmethod
    def get_monthly_report(branch: Branch, year: int, month: int):
        """Returns MonthlyAttendanceSummary for all staff at a branch."""
        # Auto-compute if not yet built for this month
        summaries = MonthlyAttendanceSummary.objects.filter(
            branch=branch, year=year, month=month
        )
        if not summaries.exists():
            AttendanceService.compute_monthly_summary(branch, year, month)
            summaries = MonthlyAttendanceSummary.objects.filter(
                branch=branch, year=year, month=month
            )

        return summaries.select_related('user').order_by('user__full_name')

    # ── Compute Monthly Summary ───────────────────────────────────────────────

    @staticmethod
    def compute_monthly_summary(branch: Branch, year: int, month: int):
        """
        Aggregates AttendanceRecord rows for the month.
        Upserts MonthlyAttendanceSummary. Safe to call multiple times.
        """
        from calendar import monthrange
        from django.db.models import Sum

        _, days_in_month = monthrange(year, month)
        start = date(year, month, 1)
        end   = date(year, month, days_in_month)

        staff = branch.staff.filter(is_active=True)

        for user in staff:
            records = AttendanceRecord.objects.filter(
                user=user, branch=branch,
                date__gte=start, date__lte=end,
            ).exclude(status=AttendanceRecord.Status.CORRECTED)

            days_present   = records.filter(
                status__in=[AttendanceRecord.Status.PRESENT,
                            AttendanceRecord.Status.LATE,
                            AttendanceRecord.Status.EARLY_OUT]
            ).count()
            days_absent    = records.filter(status=AttendanceRecord.Status.ABSENT).count()
            days_half      = records.filter(status=AttendanceRecord.Status.HALF_DAY).count()
            days_late      = records.filter(is_late=True).count()
            days_early     = records.filter(is_early_out=True).count()
            days_leave     = records.filter(status=AttendanceRecord.Status.ON_LEAVE).count()

            total_work_mins = records.aggregate(
                t=Sum('work_duration_minutes')
            )['t'] or 0
            total_ot_mins   = records.aggregate(
                t=Sum('overtime_minutes')
            )['t'] or 0

            # Total break time
            total_break_mins = BreakLog.objects.filter(
                attendance_record__user=user,
                attendance_record__branch=branch,
                attendance_record__date__gte=start,
                attendance_record__date__lte=end,
                duration_minutes__isnull=False,
            ).aggregate(t=Sum('duration_minutes'))['t'] or 0

            total_working_days = days_present + days_absent + days_half + days_leave
            attendance_pct = (
                Decimal(days_present) / Decimal(total_working_days) * 100
                if total_working_days > 0 else Decimal('0')
            ).quantize(Decimal('0.01'))

            MonthlyAttendanceSummary.objects.update_or_create(
                user=user, branch=branch, year=year, month=month,
                defaults={
                    'total_working_days':   total_working_days,
                    'days_present':         days_present,
                    'days_absent':          days_absent,
                    'days_half_day':        days_half,
                    'days_late':            days_late,
                    'days_early_out':       days_early,
                    'days_on_leave':        days_leave,
                    'total_work_hours':     Decimal(total_work_mins) / 60,
                    'total_overtime_hours': Decimal(total_ot_mins) / 60,
                    'total_break_hours':    Decimal(total_break_mins) / 60,
                    'attendance_percent':   attendance_pct,
                }
            )