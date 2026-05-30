from django.db import models
from django.db.models import TextChoices


class Shift(models.Model):
    """
    Named work shift with fixed start and end times.
    is_overnight = True when end_time < start_time (crosses midnight).
    """
    branch      = models.ForeignKey('accounts.Branch', on_delete=models.CASCADE,
                                    related_name='shifts')
    name        = models.CharField(max_length=100)   # e.g. "Morning", "Evening"
    start_time  = models.TimeField()
    end_time    = models.TimeField()
    is_overnight = models.BooleanField(default=False)
    is_active   = models.BooleanField(default=True)
    created_at  = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.name} ({self.start_time}–{self.end_time}) @ {self.branch.name}"

    class Meta:
        ordering = ['branch', 'start_time']


class ShiftAssignment(models.Model):
    """
    Assigns a staff member to a shift for a date range.
    effective_to = None means the assignment is ongoing.
    """
    user           = models.ForeignKey('accounts.User', on_delete=models.CASCADE,
                                       related_name='shift_assignments')
    shift          = models.ForeignKey(Shift, on_delete=models.CASCADE,
                                       related_name='assignments')
    branch         = models.ForeignKey('accounts.Branch', on_delete=models.CASCADE,
                                       related_name='shift_assignments')
    effective_from = models.DateField()
    effective_to   = models.DateField(null=True, blank=True)
    assigned_by    = models.ForeignKey('accounts.User', on_delete=models.SET_NULL,
                                       null=True, related_name='assignments_made')
    is_active      = models.BooleanField(default=True)
    created_at     = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=['user', 'branch', 'effective_from']),
        ]

    def __str__(self):
        return f"{self.user.full_name} → {self.shift.name} from {self.effective_from}"


class AttendancePolicy(models.Model):
    """
    Branch-level attendance rules.
    One record per branch. Falls back to settings.py defaults if not set.
    """
    branch                   = models.OneToOneField(
        'accounts.Branch', on_delete=models.CASCADE, related_name='attendance_policy'
    )
    late_grace_minutes       = models.IntegerField(default=10)
    early_out_grace_minutes  = models.IntegerField(default=15)
    minimum_work_hours       = models.DecimalField(max_digits=4, decimal_places=1, default=4.0)
    overtime_threshold_hours = models.DecimalField(max_digits=4, decimal_places=1, default=9.0)
    auto_checkout_hours      = models.IntegerField(default=12)
    updated_by               = models.ForeignKey('accounts.User', on_delete=models.SET_NULL,
                                                  null=True)
    updated_at               = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Policy @ {self.branch.name}"


class AttendanceRecord(models.Model):
    """
    One record per staff per calendar date per branch.
    NEVER deleted. Corrections use status=CORRECTED + original_record FK.
    """

    class Status(TextChoices):
        PRESENT   = 'PRESENT',   'Present'
        HALF_DAY  = 'HALF_DAY',  'Half Day'
        ABSENT    = 'ABSENT',    'Absent'
        LATE      = 'LATE',      'Late'
        EARLY_OUT = 'EARLY_OUT', 'Early Out'
        ON_LEAVE  = 'ON_LEAVE',  'On Leave'
        CORRECTED = 'CORRECTED', 'Corrected'

    user                  = models.ForeignKey('accounts.User', on_delete=models.CASCADE,
                                              related_name='attendance_records')
    branch                = models.ForeignKey('accounts.Branch', on_delete=models.CASCADE,
                                              related_name='attendance_records')
    shift                 = models.ForeignKey(Shift, on_delete=models.SET_NULL,
                                              null=True, blank=True)
    date                  = models.DateField()
    check_in              = models.DateTimeField(null=True, blank=True)
    check_out             = models.DateTimeField(null=True, blank=True)
    check_in_confidence   = models.FloatField(null=True, blank=True)
    check_out_confidence  = models.FloatField(null=True, blank=True)
    work_duration_minutes = models.IntegerField(null=True, blank=True)
    overtime_minutes      = models.IntegerField(default=0)
    status                = models.CharField(max_length=10,
                                             choices=Status.choices,
                                             default=Status.PRESENT)
    is_late               = models.BooleanField(default=False)
    is_early_out          = models.BooleanField(default=False)
    note                  = models.CharField(max_length=255, blank=True)
    original_record       = models.ForeignKey('self', on_delete=models.SET_NULL,
                                              null=True, blank=True,
                                              related_name='corrections')
    created_at            = models.DateTimeField(auto_now_add=True)
    updated_at            = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('user', 'branch', 'date')
        indexes = [
            models.Index(fields=['branch', 'date']),
            models.Index(fields=['user', 'date']),
            models.Index(fields=['branch', 'status', 'date']),
        ]

    def __str__(self):
        return f"{self.user.full_name} — {self.date} [{self.status}]"


class BreakLog(models.Model):
    """
    Records break periods within a shift.
    Multiple breaks allowed per AttendanceRecord.
    Total break time is subtracted from work_duration at check-out.
    """

    class BreakType(TextChoices):
        MEAL   = 'MEAL',   'Meal Break'
        PRAYER = 'PRAYER', 'Prayer Break'
        OTHER  = 'OTHER',  'Other'

    attendance_record = models.ForeignKey(AttendanceRecord, on_delete=models.CASCADE,
                                          related_name='breaks')
    break_start       = models.DateTimeField()
    break_end         = models.DateTimeField(null=True, blank=True)
    duration_minutes  = models.IntegerField(null=True, blank=True)
    break_type        = models.CharField(max_length=10,
                                         choices=BreakType.choices,
                                         default=BreakType.OTHER)

    def __str__(self):
        return f"{self.break_type} break on {self.attendance_record.date}"


class MonthlyAttendanceSummary(models.Model):
    """
    Pre-aggregated monthly metrics per staff per branch.
    Rebuilt by compute_monthly_summary(). Never edited directly.
    """
    user                 = models.ForeignKey('accounts.User', on_delete=models.CASCADE,
                                             related_name='monthly_summaries')
    branch               = models.ForeignKey('accounts.Branch', on_delete=models.CASCADE,
                                             related_name='monthly_summaries')
    year                 = models.IntegerField()
    month                = models.IntegerField()   # 1–12
    total_working_days   = models.IntegerField(default=0)
    days_present         = models.IntegerField(default=0)
    days_absent          = models.IntegerField(default=0)
    days_half_day        = models.IntegerField(default=0)
    days_late            = models.IntegerField(default=0)
    days_early_out       = models.IntegerField(default=0)
    days_on_leave        = models.IntegerField(default=0)
    total_work_hours     = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    total_overtime_hours = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    total_break_hours    = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    attendance_percent   = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    computed_at          = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('user', 'branch', 'year', 'month')

    def __str__(self):
        return f"{self.user.full_name} — {self.year}/{self.month:02d} @ {self.branch.name}"