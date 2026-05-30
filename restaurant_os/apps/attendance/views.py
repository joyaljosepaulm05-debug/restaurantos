from datetime import date

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import AllowAny

from apps.accounts.models import Branch, User
from apps.accounts.permissions import IsOwnerOrManager
from .models import (
    Shift, ShiftAssignment, AttendancePolicy,
    AttendanceRecord, BreakLog,
)
from .serializers import (
    ShiftSerializer, ShiftAssignmentSerializer,
    AttendancePolicySerializer, AttendanceRecordSerializer,
    MonthlyAttendanceSummarySerializer,
    RegisterFaceSerializer, FaceVerifySerializer,
    ManualCheckSerializer, BreakSerializer, CorrectionSerializer,
)
from services.attendance_service import AttendanceService


def parse_date_param(date_str):
    try:
        return date.fromisoformat(date_str)
    except (TypeError, ValueError):
        from django.utils import timezone
        return timezone.now().date()


# ── Face Registration ─────────────────────────────────────────────────────────

class RegisterFaceView(APIView):
    permission_classes = [IsOwnerOrManager]

    def post(self, request):
        s = RegisterFaceSerializer(data=request.data)
        if not s.is_valid():
            return Response(s.errors, status=400)

        try:
            user = User.objects.get(id=s.validated_data['user_id'], is_active=True)
        except User.DoesNotExist:
            return Response({'error': True, 'message': 'User not found'}, status=404)

        try:
            AttendanceService.register_face(user, s.validated_data['image_data'])

            # Log to admin audit trail
            from apps.admin_panel.models import AdminAuditLog
            AdminAuditLog.objects.create(
                performed_by = request.user,
                action_type  = AdminAuditLog.ActionType.FACE_REGISTERED,
                description  = f"Face registered for {user.full_name}",
                target_user  = user,
            )

            return Response({'message': f"Face registered for {user.full_name}"})

        except RuntimeError as e:
            return Response({'error': True, 'message': str(e)}, status=503)
        except ValueError as e:
            return Response({'error': True, 'message': str(e)}, status=400)


# ── Check In / Check Out (face recognition) ───────────────────────────────────

class CheckInView(APIView):
    permission_classes = [AllowAny]   # Kiosk endpoint — no JWT required

    def post(self, request):
        s = FaceVerifySerializer(data=request.data)
        if not s.is_valid():
            return Response(s.errors, status=400)

        try:
            branch = Branch.objects.get(id=s.validated_data['branch_id'], is_active=True)
        except Branch.DoesNotExist:
            return Response({'error': True, 'message': 'Branch not found'}, status=404)

        try:
            result = AttendanceService.check_in(s.validated_data['image_data'], branch)
            return Response(result)
        except RuntimeError as e:
            return Response({'error': True, 'message': str(e),
                             'hint': 'Use manual check-in if face recognition is unavailable'}, status=503)
        except ValueError as e:
            return Response({'error': True, 'message': str(e)}, status=400)


class CheckOutView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        s = FaceVerifySerializer(data=request.data)
        if not s.is_valid():
            return Response(s.errors, status=400)

        try:
            branch = Branch.objects.get(id=s.validated_data['branch_id'], is_active=True)
        except Branch.DoesNotExist:
            return Response({'error': True, 'message': 'Branch not found'}, status=404)

        try:
            result = AttendanceService.check_out(s.validated_data['image_data'], branch)
            return Response(result)
        except RuntimeError as e:
            return Response({'error': True, 'message': str(e)}, status=503)
        except ValueError as e:
            return Response({'error': True, 'message': str(e)}, status=400)


# ── Manual Check In / Out (manager fallback) ──────────────────────────────────

class ManualCheckInView(APIView):
    permission_classes = [IsOwnerOrManager]

    def post(self, request):
        s = ManualCheckSerializer(data=request.data)
        if not s.is_valid():
            return Response(s.errors, status=400)

        try:
            user   = User.objects.get(id=s.validated_data['user_id'], is_active=True)
            branch = Branch.objects.get(id=s.validated_data['branch_id'], is_active=True)
        except (User.DoesNotExist, Branch.DoesNotExist) as e:
            return Response({'error': True, 'message': str(e)}, status=404)

        try:
            result = AttendanceService.manual_check_in(user, branch, request.user)
            return Response(result)
        except ValueError as e:
            return Response({'error': True, 'message': str(e)}, status=400)


class ManualCheckOutView(APIView):
    permission_classes = [IsOwnerOrManager]

    def post(self, request):
        s = ManualCheckSerializer(data=request.data)
        if not s.is_valid():
            return Response(s.errors, status=400)

        try:
            user   = User.objects.get(id=s.validated_data['user_id'], is_active=True)
            branch = Branch.objects.get(id=s.validated_data['branch_id'], is_active=True)
        except (User.DoesNotExist, Branch.DoesNotExist) as e:
            return Response({'error': True, 'message': str(e)}, status=404)

        try:
            result = AttendanceService.manual_check_out(user, branch, request.user)
            return Response(result)
        except ValueError as e:
            return Response({'error': True, 'message': str(e)}, status=400)


# ── Break Management ──────────────────────────────────────────────────────────

class StartBreakView(APIView):
    permission_classes = [IsOwnerOrManager]

    def post(self, request):
        s = BreakSerializer(data=request.data)
        if not s.is_valid():
            return Response(s.errors, status=400)

        try:
            log = AttendanceService.start_break(
                s.validated_data['attendance_record_id'],
                s.validated_data['break_type'],
            )
            return Response({'message': 'Break started', 'break_id': log.id,
                             'break_start': str(log.break_start)}, status=201)
        except ValueError as e:
            return Response({'error': True, 'message': str(e)}, status=400)


class EndBreakView(APIView):
    permission_classes = [IsOwnerOrManager]

    def post(self, request):
        record_id = request.data.get('attendance_record_id')
        if not record_id:
            return Response({'error': True, 'message': 'attendance_record_id required'}, status=400)

        try:
            log = AttendanceService.end_break(record_id)
            return Response({'message': 'Break ended',
                             'duration_minutes': log.duration_minutes,
                             'break_end': str(log.break_end)})
        except ValueError as e:
            return Response({'error': True, 'message': str(e)}, status=400)


# ── Shift Management ──────────────────────────────────────────────────────────

class ShiftListCreateView(APIView):
    permission_classes = [IsOwnerOrManager]

    def get(self, request):
        branch_id = request.query_params.get('branch_id')
        qs = Shift.objects.filter(is_active=True).select_related('branch')
        if branch_id:
            qs = qs.filter(branch_id=branch_id)
        return Response(ShiftSerializer(qs, many=True).data)

    def post(self, request):
        s = ShiftSerializer(data=request.data)
        if s.is_valid():
            shift = s.save()
            return Response(ShiftSerializer(shift).data, status=201)
        return Response(s.errors, status=400)


class ShiftDetailView(APIView):
    permission_classes = [IsOwnerOrManager]

    def get_object(self, pk):
        try:
            return Shift.objects.get(pk=pk)
        except Shift.DoesNotExist:
            return None

    def patch(self, request, pk):
        shift = self.get_object(pk)
        if not shift:
            return Response({'error': True, 'message': 'Shift not found'}, status=404)
        s = ShiftSerializer(shift, data=request.data, partial=True)
        if s.is_valid():
            return Response(ShiftSerializer(s.save()).data)
        return Response(s.errors, status=400)

    def delete(self, request, pk):
        shift = self.get_object(pk)
        if not shift:
            return Response({'error': True, 'message': 'Shift not found'}, status=404)
        shift.is_active = False
        shift.save(update_fields=['is_active'])
        return Response({'message': 'Shift deactivated'})


# ── Shift Assignment ──────────────────────────────────────────────────────────

class ShiftAssignmentView(APIView):
    permission_classes = [IsOwnerOrManager]

    def get(self, request):
        branch_id   = request.query_params.get('branch_id')
        date_str    = request.query_params.get('date')
        target_date = parse_date_param(date_str) if date_str else None

        qs = ShiftAssignment.objects.filter(is_active=True).select_related(
            'user', 'shift', 'branch'
        )
        if branch_id:
            qs = qs.filter(branch_id=branch_id)
        if target_date:
            qs = qs.filter(effective_from__lte=target_date).filter(
                effective_to__isnull=True
            ) | qs.filter(
                effective_from__lte=target_date,
                effective_to__gte=target_date,
            )
            qs = qs.distinct()

        return Response(ShiftAssignmentSerializer(qs, many=True).data)

    def post(self, request):
        s = ShiftAssignmentSerializer(data=request.data)
        if s.is_valid():
            assignment = s.save(assigned_by=request.user)
            return Response(ShiftAssignmentSerializer(assignment).data, status=201)
        return Response(s.errors, status=400)

    def delete(self, request, pk):
        try:
            assignment = ShiftAssignment.objects.get(pk=pk)
            assignment.is_active = False
            assignment.save(update_fields=['is_active'])
            return Response({'message': 'Assignment removed'})
        except ShiftAssignment.DoesNotExist:
            return Response({'error': True, 'message': 'Not found'}, status=404)


# ── Attendance Policy ─────────────────────────────────────────────────────────

class AttendancePolicyView(APIView):
    permission_classes = [IsOwnerOrManager]

    def get(self, request):
        branch_id = request.query_params.get('branch_id')
        if not branch_id:
            return Response({'error': True, 'message': 'branch_id required'}, status=400)

        try:
            branch = Branch.objects.get(id=branch_id)
            policy, _ = AttendancePolicy.objects.get_or_create(
                branch=branch,
                defaults={'updated_by': request.user}
            )
            return Response(AttendancePolicySerializer(policy).data)
        except Branch.DoesNotExist:
            return Response({'error': True, 'message': 'Branch not found'}, status=404)

    def patch(self, request):
        branch_id = request.query_params.get('branch_id') or request.data.get('branch_id')
        if not branch_id:
            return Response({'error': True, 'message': 'branch_id required'}, status=400)

        try:
            branch = Branch.objects.get(id=branch_id)
        except Branch.DoesNotExist:
            return Response({'error': True, 'message': 'Branch not found'}, status=404)

        policy, _ = AttendancePolicy.objects.get_or_create(
            branch=branch, defaults={'updated_by': request.user}
        )
        s = AttendancePolicySerializer(policy, data=request.data, partial=True)
        if s.is_valid():
            s.save(updated_by=request.user)
            return Response(s.data)
        return Response(s.errors, status=400)


# ── Today's Attendance ────────────────────────────────────────────────────────

class TodayAttendanceView(APIView):
    permission_classes = [IsOwnerOrManager]

    def get(self, request):
        branch_id = request.query_params.get('branch_id')
        if not branch_id:
            return Response({'error': True, 'message': 'branch_id required'}, status=400)

        try:
            branch = Branch.objects.get(id=branch_id)
        except Branch.DoesNotExist:
            return Response({'error': True, 'message': 'Branch not found'}, status=404)

        records = AttendanceService.get_today_attendance(branch)
        summary = AttendanceService.get_summary(branch)

        return Response({
            'summary': summary,
            'records': AttendanceRecordSerializer(records, many=True).data,
        })


class AttendanceSummaryView(APIView):
    permission_classes = [IsOwnerOrManager]

    def get(self, request):
        branch_id = request.query_params.get('branch_id')
        date_str  = request.query_params.get('date')

        if not branch_id:
            return Response({'error': True, 'message': 'branch_id required'}, status=400)

        try:
            branch = Branch.objects.get(id=branch_id)
        except Branch.DoesNotExist:
            return Response({'error': True, 'message': 'Branch not found'}, status=404)

        target_date = parse_date_param(date_str) if date_str else None
        summary     = AttendanceService.get_summary(branch, target_date)
        return Response(summary)


class LateArrivalsView(APIView):
    permission_classes = [IsOwnerOrManager]

    def get(self, request):
        branch_id = request.query_params.get('branch_id')
        date_str  = request.query_params.get('date')

        try:
            branch = Branch.objects.get(id=branch_id)
        except Branch.DoesNotExist:
            return Response({'error': True, 'message': 'Branch not found'}, status=404)

        target_date = parse_date_param(date_str) if date_str else None
        records     = AttendanceService.get_late_arrivals(branch, target_date)
        return Response(AttendanceRecordSerializer(records, many=True).data)


class AbsentListView(APIView):
    permission_classes = [IsOwnerOrManager]

    def get(self, request):
        branch_id = request.query_params.get('branch_id')
        date_str  = request.query_params.get('date')

        try:
            branch = Branch.objects.get(id=branch_id)
        except Branch.DoesNotExist:
            return Response({'error': True, 'message': 'Branch not found'}, status=404)

        target_date = parse_date_param(date_str) if date_str else None
        absent      = AttendanceService.get_absent_list(branch, target_date)
        return Response({'absent_staff': absent, 'count': len(absent)})


# ── Staff Attendance Detail ───────────────────────────────────────────────────

class StaffAttendanceDetailView(APIView):
    permission_classes = [IsOwnerOrManager]

    def get(self, request, user_id):
        branch_id  = request.query_params.get('branch_id')
        start_str  = request.query_params.get('start_date')
        end_str    = request.query_params.get('end_date')

        try:
            user   = User.objects.get(id=user_id, is_active=True)
            branch = Branch.objects.get(id=branch_id)
        except (User.DoesNotExist, Branch.DoesNotExist) as e:
            return Response({'error': True, 'message': str(e)}, status=404)

        from django.utils import timezone
        today      = timezone.now().date()
        start_date = parse_date_param(start_str) if start_str else today.replace(day=1)
        end_date   = parse_date_param(end_str)   if end_str   else today

        records = AttendanceService.get_staff_history(user, branch, start_date, end_date)
        return Response({
            'user_id':   user.id,
            'full_name': user.full_name,
            'records':   AttendanceRecordSerializer(records, many=True).data,
        })


# ── Monthly Report ────────────────────────────────────────────────────────────

class MonthlyReportView(APIView):
    permission_classes = [IsOwnerOrManager]

    def get(self, request):
        branch_id = request.query_params.get('branch_id')
        year      = int(request.query_params.get('year',  0) or 0)
        month     = int(request.query_params.get('month', 0) or 0)

        if not branch_id or not year or not month:
            return Response(
                {'error': True, 'message': 'branch_id, year and month are required'},
                status=400
            )

        try:
            branch = Branch.objects.get(id=branch_id)
        except Branch.DoesNotExist:
            return Response({'error': True, 'message': 'Branch not found'}, status=404)

        summaries = AttendanceService.get_monthly_report(branch, year, month)
        return Response(MonthlyAttendanceSummarySerializer(summaries, many=True).data)


# ── Correction ────────────────────────────────────────────────────────────────

class CorrectionView(APIView):
    permission_classes = [IsOwnerOrManager]

    def post(self, request, record_id):
        s = CorrectionSerializer(data=request.data)
        if not s.is_valid():
            return Response(s.errors, status=400)

        try:
            correction = AttendanceService.correct_record(
                record_id    = record_id,
                corrected_by = request.user,
                new_status   = s.validated_data['new_status'],
                note         = s.validated_data['note'],
            )
            return Response({
                'message':    'Record corrected',
                'correction': AttendanceRecordSerializer(correction).data,
            }, status=201)
        except ValueError as e:
            return Response({'error': True, 'message': str(e)}, status=400)