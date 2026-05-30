from decimal import Decimal
from django.db import transaction
from django.utils import timezone

from apps.inventory.models import (
    MenuItem, BranchInventory, StockLog, StockTransfer
)
from apps.accounts.models import Branch


class ItemNotFound(Exception):
    pass


class OutOfStock(Exception):
    pass


class InsufficientStock(Exception):
    pass


class InventoryService:

    @staticmethod
    def lookup_by_plu(short_code: str, branch: Branch) -> dict:
        """
        PLU lookup — returns item info with branch-specific price and stock.
        Raises ItemNotFound or OutOfStock.
        """
        try:
            item = MenuItem.objects.get(short_code=short_code, is_active=True)
        except MenuItem.DoesNotExist:
            raise ItemNotFound(f"No item with PLU '{short_code}'")

        if not item.is_available:
            raise OutOfStock(f"'{item.name}' is globally unavailable")

        try:
            inv = BranchInventory.objects.get(menu_item=item, branch=branch)
        except BranchInventory.DoesNotExist:
            raise ItemNotFound(f"No inventory record for '{item.name}' at this branch")

        if not inv.is_available:
            raise OutOfStock(f"'{item.name}' is not available at this branch")

        return {
            'id':            item.id,
            'short_code':    item.short_code,
            'name':          item.name,
            'effective_price': str(inv.effective_price),
            'tax_percent':   str(item.tax_percent),
            'unit':          item.unit,
            'current_stock': str(inv.current_stock),
            'is_low_stock':  inv.is_low_stock,
            'is_out_of_stock': inv.is_out_of_stock,
            'category':      item.category.name if item.category else None,
        }

    @staticmethod
    def get_stock_level(menu_item_id: int, branch_id: int) -> BranchInventory:
        """Returns BranchInventory for a single (item, branch) pair."""
        try:
            return BranchInventory.objects.select_related('menu_item', 'branch').get(
                menu_item_id=menu_item_id, branch_id=branch_id
            )
        except BranchInventory.DoesNotExist:
            raise ItemNotFound("No inventory record found")

    @staticmethod
    def get_all_branch_stock(menu_item_id: int):
        """Returns stock across all branches for one item. Owner-only."""
        return BranchInventory.objects.filter(
            menu_item_id=menu_item_id
        ).select_related('branch')

    @staticmethod
    def get_menu_for_branch(branch: Branch):
        """
        Returns all available items with branch-specific prices and stock.
        Excludes globally unavailable items and branch-locally unavailable items.
        """
        return (
            BranchInventory.objects
            .filter(branch=branch, is_available=True, menu_item__is_active=True, menu_item__is_available=True)
            .select_related('menu_item', 'menu_item__category')
            .order_by('menu_item__name')
        )

    @staticmethod
    def get_low_stock_items(branch: Branch):
        """Returns items at or below reorder level for a branch."""
        return (
            BranchInventory.objects
            .filter(branch=branch, current_stock__lte=models_F('reorder_level'))
            .select_related('menu_item')
        )

    @staticmethod
    @transaction.atomic
    def add_stock(menu_item: MenuItem, branch: Branch, quantity: Decimal, user, note: str = '') -> StockLog:
        """
        Restocks a branch. Creates StockLog + updates BranchInventory atomically.
        Uses select_for_update() to prevent race conditions.
        """
        inv = BranchInventory.objects.select_for_update().get(menu_item=menu_item, branch=branch)
        before = inv.current_stock
        inv.current_stock += Decimal(str(quantity))
        inv.save(update_fields=['current_stock'])

        log = StockLog.objects.create(
            menu_item=menu_item,
            branch=branch,
            action=StockLog.Action.RESTOCK,
            quantity=quantity,
            before_stock=before,
            after_stock=inv.current_stock,
            note=note,
            performed_by=user,
        )
        return log

    @staticmethod
    @transaction.atomic
    def deduct_stock(
        menu_item: MenuItem,
        branch: Branch,
        quantity: Decimal,
        user,
        action: str = StockLog.Action.SALE,
        reference_id: str = '',
        note: str = '',
    ) -> StockLog:
        """
        Deducts stock atomically. Raises InsufficientStock if not enough.
        Called by SalesService inside the same atomic block.
        """
        inv = BranchInventory.objects.select_for_update().get(menu_item=menu_item, branch=branch)

        if inv.current_stock < Decimal(str(quantity)):
            raise InsufficientStock(
                f"Only {inv.current_stock} units of '{menu_item.name}' available at this branch"
            )

        before = inv.current_stock
        inv.current_stock -= Decimal(str(quantity))
        inv.save(update_fields=['current_stock'])

        log = StockLog.objects.create(
            menu_item=menu_item,
            branch=branch,
            action=action,
            quantity=quantity,
            before_stock=before,
            after_stock=inv.current_stock,
            reference_id=reference_id,
            note=note,
            performed_by=user,
        )
        return log

    @staticmethod
    @transaction.atomic
    def transfer_stock(
        menu_item: MenuItem,
        source_branch: Branch,
        dest_branch: Branch,
        quantity: Decimal,
        user,
        note: str = '',
    ) -> StockTransfer:
        """
        Transfers stock between branches atomically.
        Creates a StockTransfer record + two StockLog entries.
        Raises InsufficientStock if source doesn't have enough.
        """
        src_inv = BranchInventory.objects.select_for_update().get(menu_item=menu_item, branch=source_branch)
        dst_inv = BranchInventory.objects.select_for_update().get(menu_item=menu_item, branch=dest_branch)

        if src_inv.current_stock < Decimal(str(quantity)):
            raise InsufficientStock(
                f"Only {src_inv.current_stock} units available at source branch"
            )

        transfer = StockTransfer.objects.create(
            menu_item=menu_item,
            source_branch=source_branch,
            dest_branch=dest_branch,
            quantity=quantity,
            status=StockTransfer.Status.PENDING,
            note=note,
            initiated_by=user,
        )

        # Deduct from source
        src_before = src_inv.current_stock
        src_inv.current_stock -= Decimal(str(quantity))
        src_inv.save(update_fields=['current_stock'])

        StockLog.objects.create(
            menu_item=menu_item, branch=source_branch,
            action=StockLog.Action.TRANSFER_OUT,
            quantity=quantity,
            before_stock=src_before, after_stock=src_inv.current_stock,
            reference_id=str(transfer.id), note=note, performed_by=user,
        )

        # Add to destination
        dst_before = dst_inv.current_stock
        dst_inv.current_stock += Decimal(str(quantity))
        dst_inv.save(update_fields=['current_stock'])

        StockLog.objects.create(
            menu_item=menu_item, branch=dest_branch,
            action=StockLog.Action.TRANSFER_IN,
            quantity=quantity,
            before_stock=dst_before, after_stock=dst_inv.current_stock,
            reference_id=str(transfer.id), note=note, performed_by=user,
        )

        transfer.status = StockTransfer.Status.COMPLETED
        transfer.completed_at = timezone.now()
        transfer.save(update_fields=['status', 'completed_at'])

        return transfer

    @staticmethod
    def ensure_branch_inventory_exists(branch: Branch):
        """
        Creates BranchInventory rows for every active MenuItem for a branch.
        Safe to call multiple times (uses get_or_create).
        """
        active_items = MenuItem.objects.filter(is_active=True)
        for item in active_items:
            BranchInventory.objects.get_or_create(
                menu_item=item,
                branch=branch,
                defaults={
                    'current_stock': 0,
                    'reorder_level': 10,
                    'max_stock': 500,
                    'price_override': None,
                    'is_available': True,
                }
            )


# Fix: import F expression for get_low_stock_items
from django.db.models import F as models_F  # noqa: E402