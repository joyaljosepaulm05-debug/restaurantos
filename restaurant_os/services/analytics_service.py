from decimal import Decimal
from datetime import date, timedelta
from django.db.models import (
    Sum, Count, Avg, F, Q,
    DecimalField, IntegerField
)
from django.db.models.functions import TruncDate, TruncHour, Coalesce
from django.utils import timezone

from apps.billing.models import Sale, SaleItem, Payment
from apps.members.models import Member, CreditLedger
from apps.accounts.models import Branch, User
from apps.inventory.models import BranchInventory


class AnalyticsService:

    # ── Dashboard Summary (owner sees all branches) ───────────────────────────

    @staticmethod
    def get_dashboard_summary(target_date: date = None) -> dict:
        """
        Returns today's key metrics across all branches.
        Used by the owner dashboard header cards.
        """
        if target_date is None:
            target_date = timezone.now().date()

        paid_sales = Sale.objects.filter(
            status=Sale.Status.PAID,
            created_at__date=target_date,
        )

        total_revenue  = paid_sales.aggregate(t=Sum('total'))['t'] or Decimal('0')
        total_tax      = paid_sales.aggregate(t=Sum('tax_total'))['t'] or Decimal('0')
        total_discount = paid_sales.aggregate(t=Sum('discount_amount'))['t'] or Decimal('0')
        total_bills    = paid_sales.count()
        avg_bill       = (total_revenue / total_bills).quantize(Decimal('0.01')) if total_bills else Decimal('0')

        void_count = Sale.objects.filter(
            status=Sale.Status.VOID,
            created_at__date=target_date,
        ).count()

        pending_count = Sale.objects.filter(
            status=Sale.Status.PENDING,
            created_at__date=target_date,
        ).count()

        # Items sold
        items_sold = SaleItem.objects.filter(
            sale__status=Sale.Status.PAID,
            sale__created_at__date=target_date,
        ).aggregate(qty=Sum('quantity'))['qty'] or 0

        # Active members who transacted today
        active_members_today = CreditLedger.objects.filter(
            created_at__date=target_date,
            entry_type=CreditLedger.EntryType.DEBIT,
        ).values('member').distinct().count()

        return {
            'date':                 str(target_date),
            'total_revenue':        str(total_revenue),
            'total_tax':            str(total_tax),
            'total_discount':       str(total_discount),
            'total_bills':          total_bills,
            'average_bill_value':   str(avg_bill),
            'items_sold':           str(items_sold),
            'void_count':           void_count,
            'pending_count':        pending_count,
            'active_members_today': active_members_today,
        }

    # ── Branch Performance ────────────────────────────────────────────────────

    @staticmethod
    def get_branch_performance(target_date: date = None) -> list:
        """
        Revenue + bill count per branch for a given date.
        Owner-only: shows all active branches.
        """
        if target_date is None:
            target_date = timezone.now().date()

        branches = Branch.objects.filter(is_active=True)
        result = []

        for branch in branches:
            paid = Sale.objects.filter(
                branch=branch,
                status=Sale.Status.PAID,
                created_at__date=target_date,
            )
            revenue     = paid.aggregate(t=Sum('total'))['t'] or Decimal('0')
            bill_count  = paid.count()
            avg_bill    = (revenue / bill_count).quantize(Decimal('0.01')) if bill_count else Decimal('0')
            void_count  = Sale.objects.filter(
                branch=branch, status=Sale.Status.VOID, created_at__date=target_date
            ).count()

            result.append({
                'branch_id':   branch.id,
                'branch_name': branch.name,
                'revenue':     str(revenue),
                'bill_count':  bill_count,
                'avg_bill':    str(avg_bill),
                'void_count':  void_count,
            })

        # Sort by revenue descending
        result.sort(key=lambda x: x['revenue'], reverse=True)
        return result

    # ── Revenue Trend (last N days) ───────────────────────────────────────────

    @staticmethod
    def get_revenue_trend(days: int = 7, branch_id: int = None) -> list:
        """
        Daily revenue for the last N days.
        If branch_id is provided, filters to that branch only.
        Otherwise aggregates all branches.
        """
        end_date   = timezone.now().date()
        start_date = end_date - timedelta(days=days - 1)

        qs = Sale.objects.filter(
            status=Sale.Status.PAID,
            created_at__date__gte=start_date,
            created_at__date__lte=end_date,
        )

        if branch_id:
            qs = qs.filter(branch_id=branch_id)

        daily = (
            qs.annotate(day=TruncDate('created_at'))
              .values('day')
              .annotate(
                  revenue    = Sum('total'),
                  bills      = Count('id'),
                  avg_bill   = Avg('total'),
              )
              .order_by('day')
        )

        # Fill gaps with zero so the chart has a point for every day
        daily_map = {str(row['day']): row for row in daily}
        result    = []

        for i in range(days):
            day_str = str(start_date + timedelta(days=i))
            if day_str in daily_map:
                row = daily_map[day_str]
                result.append({
                    'date':    day_str,
                    'revenue': str(row['revenue'] or 0),
                    'bills':   row['bills'],
                    'avg_bill': str((row['avg_bill'] or 0).quantize(Decimal('0.01'))),
                })
            else:
                result.append({
                    'date':    day_str,
                    'revenue': '0',
                    'bills':   0,
                    'avg_bill': '0',
                })

        return result

    # ── Top Selling Items ─────────────────────────────────────────────────────

    @staticmethod
    def get_top_items(limit: int = 10, days: int = 7, branch_id: int = None) -> list:
        """
        Top N items by quantity sold in the last N days.
        """
        start_date = timezone.now().date() - timedelta(days=days - 1)

        qs = SaleItem.objects.filter(
            sale__status=Sale.Status.PAID,
            sale__created_at__date__gte=start_date,
        )

        if branch_id:
            qs = qs.filter(sale__branch_id=branch_id)

        top = (
            qs.values('short_code', 'item_name')
              .annotate(
                  total_qty     = Sum('quantity'),
                  total_revenue = Sum('line_total'),
                  order_count   = Count('sale', distinct=True),
              )
              .order_by('-total_qty')[:limit]
        )

        return [
            {
                'short_code':    row['short_code'],
                'item_name':     row['item_name'],
                'total_qty':     str(row['total_qty']),
                'total_revenue': str(row['total_revenue']),
                'order_count':   row['order_count'],
            }
            for row in top
        ]

    # ── Payment Method Breakdown ──────────────────────────────────────────────

    @staticmethod
    def get_payment_breakdown(target_date: date = None, branch_id: int = None) -> list:
        """
        Revenue split by payment method for a date.
        """
        if target_date is None:
            target_date = timezone.now().date()

        qs = Payment.objects.filter(
            sale__status=Sale.Status.PAID,
            sale__created_at__date=target_date,
        )

        if branch_id:
            qs = qs.filter(sale__branch_id=branch_id)

        breakdown = (
            qs.values('method')
              .annotate(
                  total      = Sum('amount'),
                  count      = Count('id'),
              )
              .order_by('-total')
        )

        return [
            {
                'method': row['method'],
                'total':  str(row['total']),
                'count':  row['count'],
            }
            for row in breakdown
        ]

    # ── Hourly Sales Pattern ──────────────────────────────────────────────────

    @staticmethod
    def get_hourly_pattern(target_date: date = None, branch_id: int = None) -> list:
        """
        Bill count and revenue per hour of day.
        Used for peak hour identification on the dashboard chart.
        """
        if target_date is None:
            target_date = timezone.now().date()

        qs = Sale.objects.filter(
            status=Sale.Status.PAID,
            created_at__date=target_date,
        )

        if branch_id:
            qs = qs.filter(branch_id=branch_id)

        hourly = (
            qs.annotate(hour=TruncHour('created_at'))
              .values('hour')
              .annotate(
                  revenue = Sum('total'),
                  bills   = Count('id'),
              )
              .order_by('hour')
        )

        hourly_map = {}
        for row in hourly:
            h = row['hour'].astimezone(timezone.get_current_timezone()).hour
            hourly_map[h] = row

        result = []
        for h in range(24):
            if h in hourly_map:
                row = hourly_map[h]
                result.append({
                    'hour':    h,
                    'label':   f"{h:02d}:00",
                    'revenue': str(row['revenue'] or 0),
                    'bills':   row['bills'],
                })
            else:
                result.append({
                    'hour':    h,
                    'label':   f"{h:02d}:00",
                    'revenue': '0',
                    'bills':   0,
                })

        return result

    # ── Top Members by Spend ──────────────────────────────────────────────────

    @staticmethod
    def get_top_members(limit: int = 10, days: int = 30) -> list:
        """
        Members with highest total credit spend in the last N days.
        """
        start_date = timezone.now().date() - timedelta(days=days - 1)

        top = (
            CreditLedger.objects
            .filter(
                entry_type=CreditLedger.EntryType.DEBIT,
                created_at__date__gte=start_date,
            )
            .values('member__id', 'member__card_number',
                    'member__full_name', 'member__tier')
            .annotate(
                total_spent  = Sum(F('amount') * -1),   # amount is negative for debits
                visit_count  = Count('id'),
            )
            .order_by('-total_spent')[:limit]
        )

        return [
            {
                'member_id':   row['member__id'],
                'card_number': row['member__card_number'],
                'full_name':   row['member__full_name'],
                'tier':        row['member__tier'],
                'total_spent': str(row['total_spent']),
                'visit_count': row['visit_count'],
            }
            for row in top
        ]

    # ── Mobile Owner Dashboard (lightweight, single call) ────────────────────

    @staticmethod
    def get_mobile_dashboard() -> dict:
        """
        Single-call summary for the owner's mobile dashboard.
        Returns today + last 7 days trend in one response.
        """
        today   = timezone.now().date()
        summary = AnalyticsService.get_dashboard_summary(today)
        trend   = AnalyticsService.get_revenue_trend(days=7)
        top5    = AnalyticsService.get_top_items(limit=5, days=7)

        # Yesterday comparison
        yesterday = today - timedelta(days=1)
        y_paid    = Sale.objects.filter(
            status=Sale.Status.PAID, created_at__date=yesterday
        )
        y_revenue = y_paid.aggregate(t=Sum('total'))['t'] or Decimal('0')

        today_revenue = Decimal(summary['total_revenue'])
        if y_revenue > 0:
            change_pct = ((today_revenue - y_revenue) / y_revenue * 100).quantize(Decimal('0.1'))
        else:
            change_pct = Decimal('0')

        return {
            'today':             summary,
            'vs_yesterday':      str(change_pct),
            'trend_7_days':      trend,
            'top_5_items':       top5,
        }

    # ── Attendance Overview (for analytics dashboard) ─────────────────────────

    @staticmethod
    def get_attendance_overview(target_date: date = None) -> dict:
        """
        Staff attendance counts across all branches for a date.
        """
        if target_date is None:
            target_date = timezone.now().date()

        try:
            from apps.attendance.models import AttendanceRecord
            records = AttendanceRecord.objects.filter(date=target_date)

            return {
                'date':      str(target_date),
                'present':   records.filter(status='PRESENT').count(),
                'absent':    records.filter(status='ABSENT').count(),
                'late':      records.filter(is_late=True).count(),
                'half_day':  records.filter(status='HALF_DAY').count(),
                'on_leave':  records.filter(status='ON_LEAVE').count(),
                'total':     records.count(),
            }
        except Exception:
            return {'date': str(target_date), 'message': 'Attendance data unavailable'}