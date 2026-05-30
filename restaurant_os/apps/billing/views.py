from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status

from apps.accounts.models import Branch
from apps.accounts.permissions import IsBillingStaff, IsOwnerOrManager
from apps.members.models import Member
from .models import Sale
from .serializers import (
    SaleSerializer, SaleListSerializer,
    CreateSaleSerializer, ProcessPaymentSerializer,
)
from services.sales_service import (
    SalesService, SaleNotFound, SaleAlreadyPaid,
    SaleAlreadyVoided, PaymentError,
)
from services.inventory_service import InsufficientStock, ItemNotFound
from services.receipt_service import ReceiptService


class CreateSaleView(APIView):
    permission_classes = [IsBillingStaff]

    def post(self, request):
        s = CreateSaleSerializer(data=request.data)
        if not s.is_valid():
            return Response(s.errors, status=400)

        d = s.validated_data

        # Resolve branch
        try:
            branch = Branch.objects.get(id=d['branch_id'], is_active=True)
        except Branch.DoesNotExist:
            return Response({'error': True, 'message': 'Branch not found'}, status=404)

        # Resolve optional member
        member = None
        if d.get('member_id'):
            try:
                member = Member.objects.get(id=d['member_id'])
            except Member.DoesNotExist:
                return Response({'error': True, 'message': 'Member not found'}, status=404)

        try:
            sale = SalesService.create_sale(
                branch          = branch,
                billed_by       = request.user,
                items_data      = d['items'],
                discount_amount = d['discount_amount'],
                member          = member,
                note            = d['note'],
            )
            return Response(SaleSerializer(sale).data, status=201)

        except ItemNotFound as e:
            return Response({'error': True, 'message': str(e)}, status=404)
        except InsufficientStock as e:
            return Response({'error': True, 'message': str(e)}, status=400)
        except Exception as e:
            return Response({'error': True, 'message': str(e)}, status=500)


class SaleListView(APIView):
    permission_classes = [IsBillingStaff]

    def get(self, request):
        qs = Sale.objects.select_related('branch', 'billed_by')

        # Non-owners only see their own branch
        if request.user.role != 'OWNER':
            qs = qs.filter(branch=request.user.branch)

        # Filters
        branch_id = request.query_params.get('branch_id')
        status_q  = request.query_params.get('status')
        date_q    = request.query_params.get('date')      # YYYY-MM-DD

        if branch_id:
            qs = qs.filter(branch_id=branch_id)
        if status_q:
            qs = qs.filter(status=status_q.upper())
        if date_q:
            qs = qs.filter(created_at__date=date_q)

        qs = qs.order_by('-created_at')[:200]
        return Response(SaleListSerializer(qs, many=True).data)


class SaleDetailView(APIView):
    permission_classes = [IsBillingStaff]

    def get(self, request, pk):
        try:
            sale = SalesService.get_sale_detail(pk)
        except SaleNotFound as e:
            return Response({'error': True, 'message': str(e)}, status=404)

        # Branch isolation for non-owners
        if request.user.role != 'OWNER' and sale.branch != request.user.branch:
            return Response({'error': True, 'message': 'Access denied'}, status=403)

        return Response(SaleSerializer(sale).data)


class ProcessPaymentView(APIView):
    permission_classes = [IsBillingStaff]

    def post(self, request, pk):
        s = ProcessPaymentSerializer(data=request.data)
        if not s.is_valid():
            return Response(s.errors, status=400)

        try:
            sale = SalesService.process_payment(
                sale_id       = pk,
                payments_data = s.validated_data['payments'],
                received_by   = request.user,
            )
            return Response(SaleSerializer(sale).data)

        except SaleNotFound as e:
            return Response({'error': True, 'message': str(e)}, status=404)
        except SaleAlreadyPaid as e:
            return Response({'error': True, 'message': str(e)}, status=400)
        except SaleAlreadyVoided as e:
            return Response({'error': True, 'message': str(e)}, status=400)
        except PaymentError as e:
            return Response({'error': True, 'message': str(e)}, status=400)


class VoidSaleView(APIView):
    permission_classes = [IsOwnerOrManager]

    def post(self, request, pk):
        try:
            sale = SalesService.void_sale(sale_id=pk, voided_by=request.user)
            return Response({
                'message': f'{sale.bill_number} has been voided.',
                'sale':    SaleSerializer(sale).data,
            })
        except SaleNotFound as e:
            return Response({'error': True, 'message': str(e)}, status=404)
        except SaleAlreadyVoided as e:
            return Response({'error': True, 'message': str(e)}, status=400)


class PrintReceiptView(APIView):
    permission_classes = [IsBillingStaff]

    def get(self, request, pk):
        """Preview receipt as plain text."""
        try:
            sale = SalesService.get_sale_detail(pk)
        except SaleNotFound as e:
            return Response({'error': True, 'message': str(e)}, status=404)

        sale_data = SaleSerializer(sale).data
        # Add extra fields the receipt builder needs
        sale_data['branch_name']    = sale.branch.name
        sale_data['billed_by_name'] = sale.billed_by.full_name
        sale_data['member_card']    = sale.member.card_number if sale.member else None

        preview = ReceiptService.preview_receipt(sale_data)
        return Response({'receipt': preview, 'bill_number': sale.bill_number})

    def post(self, request, pk):
        """Trigger actual printer (requires python-escpos and a connected printer)."""
        try:
            sale = SalesService.get_sale_detail(pk)
        except SaleNotFound as e:
            return Response({'error': True, 'message': str(e)}, status=404)

        sale_data = SaleSerializer(sale).data
        sale_data['branch_name']    = sale.branch.name
        sale_data['billed_by_name'] = sale.billed_by.full_name
        sale_data['member_card']    = sale.member.card_number if sale.member else None

        connection_type = request.data.get('connection_type', 'usb')
        ReceiptService.print_receipt(sale_data, connection_type=connection_type)

        return Response({'message': 'Print sent'})