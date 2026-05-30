from rest_framework import serializers
from .models import (
    Shift, ShiftAssignment, AttendancePolicy,
    AttendanceRecord, BreakLog, MonthlyAttendanceSummary,
)


class ShiftSerializer(serializers.ModelSerializer):
    branch_name = serializers.CharField(source='branch.name', read_only=True)

    class Meta:
        model  = Shift
        fields = [
            'id', 'branch', 'branch_name', 'name',
            'start_time', 'end_time', 'is_overnight', 'is_active',
        ]


class ShiftAssignmentSerializer(serializers.ModelSerializer):
    user_name  = serializers.CharField(source='user.full_name',  read_only=True)
    shift_name = serializers.CharField(source='shift.name',      read_only=True)

    class Meta:
        model  = ShiftAssignment
        fields = [
            'id', 'user', 'user_name', 'shift', 'shift_name',
            'branch', 'effective_from', 'effective_to',
            'assigned_by', 'is_active',
        ]


class AttendancePolicySerializer(serializers.ModelSerializer):
    branch_name = serializers.CharField(source='branch.name', read_only=True)

    class Meta:
        model  = AttendancePolicy
        fields = [
            'id', 'branch', 'branch_name',
            'late_grace_minutes', 'early_out_grace_minutes',
            'minimum_work_hours', 'overtime_threshold_hours',
            'auto_checkout_hours', 'updated_at',
        ]
        read_only_fields = ['updated_at']


class BreakLogSerializer(serializers.ModelSerializer):
    class Meta:
        model  = BreakLog
        fields = [
            'id', 'break_start', 'break_end',
            'duration_minutes', 'break_type',
        ]


class AttendanceRecordSerializer(serializers.ModelSerializer):
    user_name   = serializers.CharField(source='user.full_name', read_only=True)
    shift_name  = serializers.CharField(source='shift.name',     read_only=True)
    breaks      = BreakLogSerializer(many=True, read_only=True)
    work_hours  = serializers.SerializerMethodField()

    class Meta:
        model  = AttendanceRecord
        fields = [
            'id', 'user', 'user_name', 'branch', 'shift', 'shift_name',
            'date', 'check_in', 'check_out',
            'check_in_confidence', 'check_out_confidence',
            'work_duration_minutes', 'work_hours',
            'overtime_minutes', 'status',
            'is_late', 'is_early_out',
            'note', 'breaks', 'created_at',
        ]

    def get_work_hours(self, obj):
        if obj.work_duration_minutes is None:
            return None
        hours   = obj.work_duration_minutes // 60
        minutes = obj.work_duration_minutes % 60
        return f"{hours}h {minutes:02d}m"


class MonthlyAttendanceSummarySerializer(serializers.ModelSerializer):
    user_name   = serializers.CharField(source='user.full_name', read_only=True)
    branch_name = serializers.CharField(source='branch.name',    read_only=True)

    class Meta:
        model  = MonthlyAttendanceSummary
        fields = [
            'id', 'user', 'user_name', 'branch', 'branch_name',
            'year', 'month',
            'total_working_days', 'days_present', 'days_absent',
            'days_half_day', 'days_late', 'days_early_out', 'days_on_leave',
            'total_work_hours', 'total_overtime_hours', 'total_break_hours',
            'attendance_percent', 'computed_at',
        ]


class RegisterFaceSerializer(serializers.Serializer):
    user_id    = serializers.IntegerField()
    image_data = serializers.CharField()   # base64 encoded image


class FaceVerifySerializer(serializers.Serializer):
    image_data = serializers.CharField()   # base64 encoded image
    branch_id  = serializers.IntegerField()


class ManualCheckSerializer(serializers.Serializer):
    user_id   = serializers.IntegerField()
    branch_id = serializers.IntegerField()


class BreakSerializer(serializers.Serializer):
    attendance_record_id = serializers.IntegerField()
    break_type           = serializers.ChoiceField(
        choices=['MEAL', 'PRAYER', 'OTHER'], default='OTHER'
    )


class CorrectionSerializer(serializers.Serializer):
    new_status = serializers.ChoiceField(choices=AttendanceRecord.Status.choices)
    note       = serializers.CharField(required=False, allow_blank=True, default='')