from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from decimal import Decimal

from apps.accounts.models import Branch
from apps.accounts.permissions import IsOwnerOrManager, IsBillingStaff
from .models import MenuItem, BranchInventory, StockLog
from .serializers import (
    CategorySerializer, MenuItemSerializer, BranchInventorySerializer,
    PLULookupSerializer, StockAddSerializer, StockDeductSerializer,
    StockTransferSerializer, StockLogSerializer, BranchPriceOverrideSerializer,
)
from services.inventory_service import InventoryService, ItemNotFound, OutOfStock, InsufficientStock
from .models import Category


# ─── PLU Lookup (used by billing screen) ────────────────────────────────────

class PLULookupView(APIView):
    permission_classes = [IsBillingStaff]

    def get(self, request):
        short_code = request.query_params.get('code', '').strip().upper()
        branch_id  = request.query_params.get('branch_id')

        if not short_code or not branch_id:
            return Response({'error': True, 'message': 'code and branch_id are required'}, status=400)

        try:
            branch = Branch.objects.get(id=branch_id, is_active=True)
            data = InventoryService.lookup_by_plu(short_code, branch)
            return Response(data)
        except Branch.DoesNotExist:
            return Response({'error': True, 'message': 'Branch not found'}, status=404)
        except ItemNotFound as e:
            return Response({'error': True, 'message': str(e)}, status=404)
        except OutOfStock as e:
            return Response({'error': True, 'message': str(e)}, status=400)


# ─── Menu for branch (billing screen loads this) ─────────────────────────────

class BillingMenuView(APIView):
    permission_classes = [IsBillingStaff]

    def get(self, request):
        branch_id = request.query_params.get('branch_id')
        if not branch_id:
            return Response({'error': True, 'message': 'branch_id is required'}, status=400)

        try:
            branch = Branch.objects.get(id=branch_id, is_active=True)
        except Branch.DoesNotExist:
            return Response({'error': True, 'message': 'Branch not found'}, status=404)

        inventories = InventoryService.get_menu_for_branch(branch)
        serializer = BranchInventorySerializer(inventories, many=True)
        return Response(serializer.data)


# ─── Category CRUD ───────────────────────────────────────────────────────────

class CategoryListView(APIView):
    permission_classes = [IsOwnerOrManager]

    def get(self, request):
        cats = Category.objects.filter(is_active=True)
        return Response(CategorySerializer(cats, many=True).data)

    def post(self, request):
        s = CategorySerializer(data=request.data)
        if s.is_valid():
            s.save()
            return Response(s.data, status=201)
        return Response(s.errors, status=400)


# ─── MenuItem CRUD ───────────────────────────────────────────────────────────

class MenuItemListView(APIView):
    permission_classes = [IsOwnerOrManager]

    def get(self, request):
        items = MenuItem.objects.filter(is_active=True).select_related('category')
        return Response(MenuItemSerializer(items, many=True).data)

    def post(self, request):
        s = MenuItemSerializer(data=request.data)
        if s.is_valid():
            item = s.save()
            return Response(MenuItemSerializer(item).data, status=201)
        return Response(s.errors, status=400)


class MenuItemDetailView(APIView):
    permission_classes = [IsOwnerOrManager]

    def get_object(self, pk):
        try:
            return MenuItem.objects.get(pk=pk, is_active=True)
        except MenuItem.DoesNotExist:
            return None

    def get(self, request, pk):
        item = self.get_object(pk)
        if not item:
            return Response({'error': True, 'message': 'Not found'}, status=404)
        return Response(MenuItemSerializer(item).data)

    def patch(self, request, pk):
        item = self.get_object(pk)
        if not item:
            return Response({'error': True, 'message': 'Not found'}, status=404)
        s = MenuItemSerializer(item, data=request.data, partial=True)
        if s.is_valid():
            s.save()
            return Response(s.data)
        return Response(s.errors, status=400)

    def delete(self, request, pk):
        item = self.get_object(pk)
        if not item:
            return Response({'error': True, 'message': 'Not found'}, status=404)
        item.is_active = False
        item.save(update_fields=['is_active'])
        return Response({'message': 'Item deactivated'})


# ─── Branch Stock View ────────────────────────────────────────────────────────

class BranchStockView(APIView):
    permission_classes = [IsOwnerOrManager]

    def get(self, request):
        branch_id = request.query_params.get('branch_id')
        item_id   = request.query_params.get('item_id')

        if item_id and not branch_id:
            # Owner: see stock across all branches for one item
            data = InventoryService.get_all_branch_stock(item_id)
            return Response(BranchInventorySerializer(data, many=True).data)

        if branch_id:
            try:
                branch = Branch.objects.get(id=branch_id)
            except Branch.DoesNotExist:
                return Response({'error': True, 'message': 'Branch not found'}, status=404)

            qs = BranchInventory.objects.filter(branch=branch).select_related('menu_item', 'branch')
            return Response(BranchInventorySerializer(qs, many=True).data)

        return Response({'error': True, 'message': 'branch_id or item_id required'}, status=400)


# ─── Stock Operations ─────────────────────────────────────────────────────────

class StockAddView(APIView):
    permission_classes = [IsOwnerOrManager]

    def post(self, request):
        s = StockAddSerializer(data=request.data)
        if not s.is_valid():
            return Response(s.errors, status=400)

        d = s.validated_data
        try:
            item   = MenuItem.objects.get(id=d['menu_item_id'], is_active=True)
            branch = Branch.objects.get(id=d['branch_id'], is_active=True)
        except (MenuItem.DoesNotExist, Branch.DoesNotExist) as e:
            return Response({'error': True, 'message': str(e)}, status=404)

        log = InventoryService.add_stock(item, branch, d['quantity'], request.user, d['note'])
        return Response(StockLogSerializer(log).data, status=201)


class StockDeductView(APIView):
    permission_classes = [IsOwnerOrManager]

    def post(self, request):
        s = StockDeductSerializer(data=request.data)
        if not s.is_valid():
            return Response(s.errors, status=400)

        d = s.validated_data
        try:
            item   = MenuItem.objects.get(id=d['menu_item_id'], is_active=True)
            branch = Branch.objects.get(id=d['branch_id'], is_active=True)
        except (MenuItem.DoesNotExist, Branch.DoesNotExist) as e:
            return Response({'error': True, 'message': str(e)}, status=404)

        try:
            log = InventoryService.deduct_stock(
                item, branch, d['quantity'], request.user,
                action=d['action'], note=d['note']
            )
            return Response(StockLogSerializer(log).data, status=201)
        except InsufficientStock as e:
            return Response({'error': True, 'message': str(e)}, status=400)


class StockTransferView(APIView):
    permission_classes = [IsOwnerOrManager]

    def post(self, request):
        s = StockTransferSerializer(data=request.data)
        if not s.is_valid():
            return Response(s.errors, status=400)

        d = s.validated_data
        try:
            item   = MenuItem.objects.get(id=d['menu_item_id'], is_active=True)
            src    = Branch.objects.get(id=d['source_branch_id'], is_active=True)
            dst    = Branch.objects.get(id=d['dest_branch_id'],   is_active=True)
        except (MenuItem.DoesNotExist, Branch.DoesNotExist) as e:
            return Response({'error': True, 'message': str(e)}, status=404)

        if src == dst:
            return Response({'error': True, 'message': 'Source and destination cannot be the same'}, status=400)

        try:
            transfer = InventoryService.transfer_stock(item, src, dst, d['quantity'], request.user, d['note'])
            return Response({'message': 'Transfer completed', 'transfer_id': transfer.id}, status=201)
        except InsufficientStock as e:
            return Response({'error': True, 'message': str(e)}, status=400)


# ─── Low Stock Alerts ────────────────────────────────────────────────────────

class LowStockAlertView(APIView):
    permission_classes = [IsOwnerOrManager]

    def get(self, request):
        branch_id = request.query_params.get('branch_id')
        if not branch_id:
            return Response({'error': True, 'message': 'branch_id is required'}, status=400)

        from django.db.models import F
        alerts = BranchInventory.objects.filter(
            branch_id=branch_id,
            current_stock__lte=F('reorder_level'),
            menu_item__is_active=True,
        ).select_related('menu_item', 'branch')

        return Response(BranchInventorySerializer(alerts, many=True).data)


# ─── Stock History ────────────────────────────────────────────────────────────

class StockHistoryView(APIView):
    permission_classes = [IsOwnerOrManager]

    def get(self, request):
        item_id   = request.query_params.get('item_id')
        branch_id = request.query_params.get('branch_id')

        if not item_id or not branch_id:
            return Response({'error': True, 'message': 'item_id and branch_id are required'}, status=400)

        logs = StockLog.objects.filter(
            menu_item_id=item_id, branch_id=branch_id
        ).select_related('menu_item', 'branch', 'performed_by').order_by('-created_at')[:100]

        return Response(StockLogSerializer(logs, many=True).data)


# ─── Branch Price Override ────────────────────────────────────────────────────

class BranchPriceOverrideView(APIView):
    permission_classes = [IsOwnerOrManager]

    def post(self, request, item_id, branch_id):
        s = BranchPriceOverrideSerializer(data=request.data)
        if not s.is_valid():
            return Response(s.errors, status=400)

        try:
            inv = BranchInventory.objects.get(menu_item_id=item_id, branch_id=branch_id)
        except BranchInventory.DoesNotExist:
            return Response({'error': True, 'message': 'Inventory record not found'}, status=404)

        inv.price_override = s.validated_data.get('price')
        inv.save(update_fields=['price_override'])

        return Response({'message': 'Price override saved', 'effective_price': str(inv.effective_price)})