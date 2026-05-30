from rest_framework.views import APIView
from rest_framework.response import Response
from datetime import date

from apps.accounts.permissions import IsOwner, IsOwnerOrManager
from services.analytics_service import AnalyticsService


def parse_date(date_str):
    """Safely parse YYYY-MM-DD string. Returns today if invalid."""
    try:
        return date.fromisoformat(date_str)
    except (ValueError, TypeError):
        from django.utils import timezone
        return timezone.now().date()


class DashboardSummaryView(APIView):
    permission_classes = [IsOwnerOrManager]

    def get(self, request):
        date_str    = request.query_params.get('date')
        target_date = parse_date(date_str) if date_str else None
        data        = AnalyticsService.get_dashboard_summary(target_date)
        return Response(data)


class BranchPerformanceView(APIView):
    permission_classes = [IsOwner]

    def get(self, request):
        date_str    = request.query_params.get('date')
        target_date = parse_date(date_str) if date_str else None
        data        = AnalyticsService.get_branch_performance(target_date)
        return Response(data)


class RevenueTrendView(APIView):
    permission_classes = [IsOwnerOrManager]

    def get(self, request):
        days      = int(request.query_params.get('days', 7))
        branch_id = request.query_params.get('branch_id')

        # Non-owners can only see their own branch
        if request.user.role != 'OWNER' and not branch_id:
            branch_id = request.user.branch_id

        days = min(max(days, 1), 90)   # clamp between 1 and 90 days
        data = AnalyticsService.get_revenue_trend(days=days, branch_id=branch_id)
        return Response(data)


class TopItemsView(APIView):
    permission_classes = [IsOwnerOrManager]

    def get(self, request):
        limit     = int(request.query_params.get('limit', 10))
        days      = int(request.query_params.get('days', 7))
        branch_id = request.query_params.get('branch_id')

        if request.user.role != 'OWNER' and not branch_id:
            branch_id = request.user.branch_id

        limit = min(max(limit, 1), 50)
        days  = min(max(days, 1), 90)
        data  = AnalyticsService.get_top_items(limit=limit, days=days, branch_id=branch_id)
        return Response(data)


class PaymentBreakdownView(APIView):
    permission_classes = [IsOwnerOrManager]

    def get(self, request):
        date_str  = request.query_params.get('date')
        branch_id = request.query_params.get('branch_id')

        if request.user.role != 'OWNER' and not branch_id:
            branch_id = request.user.branch_id

        target_date = parse_date(date_str) if date_str else None
        data        = AnalyticsService.get_payment_breakdown(target_date, branch_id)
        return Response(data)


class HourlyPatternView(APIView):
    permission_classes = [IsOwnerOrManager]

    def get(self, request):
        date_str  = request.query_params.get('date')
        branch_id = request.query_params.get('branch_id')

        if request.user.role != 'OWNER' and not branch_id:
            branch_id = request.user.branch_id

        target_date = parse_date(date_str) if date_str else None
        data        = AnalyticsService.get_hourly_pattern(target_date, branch_id)
        return Response(data)


class TopMembersView(APIView):
    permission_classes = [IsOwnerOrManager]

    def get(self, request):
        limit = int(request.query_params.get('limit', 10))
        days  = int(request.query_params.get('days', 30))
        limit = min(max(limit, 1), 50)
        days  = min(max(days, 1), 90)
        data  = AnalyticsService.get_top_members(limit=limit, days=days)
        return Response(data)


class MobileOwnerDashboardView(APIView):
    permission_classes = [IsOwner]

    def get(self, request):
        data = AnalyticsService.get_mobile_dashboard()
        return Response(data)


class AttendanceOverviewView(APIView):
    permission_classes = [IsOwnerOrManager]

    def get(self, request):
        date_str    = request.query_params.get('date')
        target_date = parse_date(date_str) if date_str else None
        data        = AnalyticsService.get_attendance_overview(target_date)
        return Response(data)