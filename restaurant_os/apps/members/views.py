from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status

from apps.accounts.permissions import IsOwnerOrManager, IsBillingStaff
from apps.billing.models import Sale
from .models import Member, CreditLedger
from .serializers import (
    MemberSerializer, MemberCreateSerializer,
    CardLookupSerializer, TopUpSerializer,
    CreditLedgerSerializer, CreditPaymentSerializer,
    ReversalSerializer,
)
from services.credit_service import (
    CreditService, MemberNotFound, InsufficientCredit,
    CreditLimitExceeded, InvalidAmount,
)
from services.sales_service import SalesService, SaleNotFound


# ── Card / Phone Lookup (called from billing screen) ──────────────────────────

class CardLookupView(APIView):
    permission_classes = [IsBillingStaff]

    def get(self, request):
        card  = request.query_params.get('card_number', '').strip()
        phone = request.query_params.get('phone', '').strip()

        if not card and not phone:
            return Response(
                {'error': True, 'message': 'Provide card_number or phone'},
                status=400
            )

        try:
            if card:
                member = CreditService.get_member_by_card(card)
            else:
                member = CreditService.get_member_by_phone(phone)

            summary = CreditService.get_balance_summary(member)
            return Response(summary)

        except MemberNotFound as e:
            return Response({'error': True, 'message': str(e)}, status=404)


# ── Member CRUD ───────────────────────────────────────────────────────────────

class MemberListView(APIView):
    permission_classes = [IsBillingStaff]

    def get(self, request):
        search = request.query_params.get('search', '').strip()
        qs = Member.objects.filter(is_active=True)

        if search:
            qs = qs.filter(
                full_name__icontains=search
            ) | Member.objects.filter(
                phone__icontains=search, is_active=True
            ) | Member.objects.filter(
                card_number__icontains=search, is_active=True
            )
            qs = qs.distinct()

        return Response(MemberSerializer(qs[:100], many=True).data)

    def post(self, request):
        s = MemberCreateSerializer(data=request.data)
        if s.is_valid():
            member = s.save()
            return Response(MemberSerializer(member).data, status=201)
        return Response(s.errors, status=400)


class MemberDetailView(APIView):
    permission_classes = [IsBillingStaff]

    def get_object(self, pk):
        try:
            return Member.objects.get(pk=pk, is_active=True)
        except Member.DoesNotExist:
            return None

    def get(self, request, pk):
        member = self.get_object(pk)
        if not member:
            return Response({'error': True, 'message': 'Member not found'}, status=404)
        return Response(MemberSerializer(member).data)

    def patch(self, request, pk):
        member = self.get_object(pk)
        if not member:
            return Response({'error': True, 'message': 'Member not found'}, status=404)

        s = MemberSerializer(member, data=request.data, partial=True)
        if s.is_valid():
            s.save()
            return Response(s.data)
        return Response(s.errors, status=400)

    def delete(self, request, pk):
        if request.user.role not in ('OWNER', 'MANAGER'):
            return Response({'error': True, 'message': 'Not authorized'}, status=403)
        member = self.get_object(pk)
        if not member:
            return Response({'error': True, 'message': 'Member not found'}, status=404)
        member.is_active = False
        member.save(update_fields=['is_active'])
        return Response({'message': 'Member deactivated'})


# ── Top-up ────────────────────────────────────────────────────────────────────

class TopUpView(APIView):
    permission_classes = [IsBillingStaff]

    def post(self, request, pk):
        member = Member.objects.filter(pk=pk, is_active=True).first()
        if not member:
            return Response({'error': True, 'message': 'Member not found'}, status=404)

        s = TopUpSerializer(data=request.data)
        if not s.is_valid():
            return Response(s.errors, status=400)

        try:
            entry = CreditService.top_up(
                member      = member,
                amount      = s.validated_data['amount'],
                created_by  = request.user,
                description = s.validated_data['description'],
            )
            return Response({
                'message':     f"₹{entry.amount} credited to {member.card_number}",
                'new_balance': str(member.balance),
                'entry':       CreditLedgerSerializer(entry).data,
            }, status=201)

        except CreditLimitExceeded as e:
            return Response({'error': True, 'message': str(e)}, status=400)
        except InvalidAmount as e:
            return Response({'error': True, 'message': str(e)}, status=400)


# ── Member Statement ──────────────────────────────────────────────────────────

class MemberStatementView(APIView):
    permission_classes = [IsBillingStaff]

    def get(self, request, pk):
        member = Member.objects.filter(pk=pk, is_active=True).first()
        if not member:
            return Response({'error': True, 'message': 'Member not found'}, status=404)

        limit     = int(request.query_params.get('limit', 20))
        statement = CreditService.get_statement(member, limit=limit)
        summary   = CreditService.get_balance_summary(member)

        return Response({
            'summary':   summary,
            'statement': statement,
        })


# ── Credit Payment (pay a bill using member credit balance) ───────────────────

class CreditPaymentView(APIView):
    permission_classes = [IsBillingStaff]

    def post(self, request):
        s = CreditPaymentSerializer(data=request.data)
        if not s.is_valid():
            return Response(s.errors, status=400)

        d = s.validated_data

        # Get member
        try:
            member = CreditService.get_member_by_card(d['card_number'])
        except MemberNotFound as e:
            return Response({'error': True, 'message': str(e)}, status=404)

        # Get sale
        try:
            sale = SalesService.get_sale_detail(d['sale_id'])
        except SaleNotFound as e:
            return Response({'error': True, 'message': str(e)}, status=404)

        if sale.status == Sale.Status.VOID:
            return Response({'error': True, 'message': 'Cannot pay a voided sale'}, status=400)

        if sale.status == Sale.Status.PAID:
            return Response({'error': True, 'message': 'Sale is already paid'}, status=400)

        try:
            # Debit member's credit ledger
            CreditService.debit_for_sale(
                member     = member,
                sale       = sale,
                amount     = d['amount'],
                created_by = request.user,
            )

            # Mark sale as paid via CREDIT method using SalesService
            from services.sales_service import SalesService as SS
            paid_sale = SS.process_payment(
                sale_id       = sale.id,
                payments_data = [{'method': 'CREDIT', 'amount': str(d['amount']), 'transaction_ref': member.card_number}],
                received_by   = request.user,
            )

            return Response({
                'message':       'Payment successful via member credit',
                'bill_number':   paid_sale.bill_number,
                'amount_paid':   str(d['amount']),
                'new_balance':   str(member.balance),
            })

        except InsufficientCredit as e:
            return Response({'error': True, 'message': str(e)}, status=400)


# ── Reversal (manager corrects a wrong top-up or debit) ──────────────────────

class ReversalView(APIView):
    permission_classes = [IsOwnerOrManager]

    def post(self, request):
        s = ReversalSerializer(data=request.data)
        if not s.is_valid():
            return Response(s.errors, status=400)

        try:
            entry = CreditService.reverse_entry(
                original_entry_id = s.validated_data['entry_id'],
                created_by        = request.user,
                reason            = s.validated_data['reason'],
            )
            member  = entry.member
            return Response({
                'message':     f"Entry #{s.validated_data['entry_id']} reversed",
                'new_balance': str(member.balance),
                'reversal':    CreditLedgerSerializer(entry).data,
            }, status=201)

        except MemberNotFound as e:
            return Response({'error': True, 'message': str(e)}, status=404)