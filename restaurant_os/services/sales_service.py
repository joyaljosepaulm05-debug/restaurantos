from decimal import Decimal
from django.db import transaction
from django.utils import timezone

from apps.billing.models import Sale, SaleItem, Payment
from apps.inventory.models import MenuItem, BranchInventory
from apps.accounts.models import Branch, User
from services.inventory_service import InventoryService, InsufficientStock, ItemNotFound


class SaleNotFound(Exception):
    pass


class SaleAlreadyPaid(Exception):
    pass


class SaleAlreadyVoided(Exception):
    pass


class PaymentError(Exception):
    pass


class SalesService:

    @staticmethod
    @transaction.atomic
    def create_sale(branch: Branch, billed_by: User, items_data: list,
                    discount_amount: Decimal = Decimal('0'),
                    member=None, note: str = '') -> Sale:
        """
        Creates a sale + deducts stock for every item in a single atomic block.

        items_data format:
        [
            {
                'menu_item_id': int,
                'quantity': Decimal,
            },
            ...
        ]

        If any item's stock deduction fails, the entire sale is rolled back.
        Totals are computed and frozen at creation time — never recalculated.
        """

        subtotal   = Decimal('0')
        tax_total  = Decimal('0')
        sale_items = []

        # ── Step 1: Validate all items and compute totals ──────────────────
        for entry in items_data:
            try:
                item = MenuItem.objects.get(id=entry['menu_item_id'], is_active=True)
            except MenuItem.DoesNotExist:
                raise ItemNotFound(f"Menu item {entry['menu_item_id']} not found")

            quantity = Decimal(str(entry['quantity']))

            # Get branch-specific price
            try:
                inv = BranchInventory.objects.get(menu_item=item, branch=branch)
                unit_price = inv.effective_price
            except BranchInventory.DoesNotExist:
                raise ItemNotFound(f"'{item.name}' not available at this branch")

            # Compute line totals
            line_subtotal = unit_price * quantity
            tax_amount    = (line_subtotal * item.tax_percent / Decimal('100')).quantize(Decimal('0.01'))
            line_total    = line_subtotal + tax_amount

            subtotal  += line_subtotal
            tax_total += tax_amount

            sale_items.append({
                'menu_item':   item,
                'item_name':   item.name,
                'short_code':  item.short_code,
                'unit_price':  unit_price,
                'tax_percent': item.tax_percent,
                'quantity':    quantity,
                'tax_amount':  tax_amount,
                'line_total':  line_total,
            })

        discount_amount = Decimal(str(discount_amount))
        grand_total     = (subtotal + tax_total - discount_amount).quantize(Decimal('0.01'))

        # ── Step 2: Create the Sale header ────────────────────────────────
        sale = Sale.objects.create(
            branch          = branch,
            billed_by       = billed_by,
            member          = member,
            subtotal        = subtotal.quantize(Decimal('0.01')),
            tax_total       = tax_total.quantize(Decimal('0.01')),
            discount_amount = discount_amount,
            total           = grand_total,
            status          = Sale.Status.PENDING,
            note            = note,
        )

        # ── Step 3: Create SaleItems + deduct stock (same atomic block) ───
        for entry in sale_items:
            SaleItem.objects.create(
                sale        = sale,
                menu_item   = entry['menu_item'],
                item_name   = entry['item_name'],
                short_code  = entry['short_code'],
                unit_price  = entry['unit_price'],
                tax_percent = entry['tax_percent'],
                quantity    = entry['quantity'],
                tax_amount  = entry['tax_amount'],
                line_total  = entry['line_total'],
            )

            # If this raises InsufficientStock, the entire atomic block rolls back
            InventoryService.deduct_stock(
                menu_item    = entry['menu_item'],
                branch       = branch,
                quantity     = entry['quantity'],
                user         = billed_by,
                action       = 'SALE',
                reference_id = sale.bill_number,
            )

        return sale

    @staticmethod
    @transaction.atomic
    def process_payment(sale_id: int, payments_data: list, received_by: User) -> Sale:
        """
        Records one or more payment entries for a PENDING sale and marks it PAID.

        payments_data format:
        [
            {'method': 'CASH', 'amount': '100.00', 'transaction_ref': ''},
            {'method': 'UPI',  'amount': '50.00',  'transaction_ref': 'TXN123'},
        ]

        Total payments must equal sale.total. Use SPLIT method if more than one payment entry.
        """
        try:
            sale = Sale.objects.select_for_update().get(id=sale_id)
        except Sale.DoesNotExist:
            raise SaleNotFound(f"Sale {sale_id} not found")

        if sale.status == Sale.Status.PAID:
            raise SaleAlreadyPaid("This sale has already been paid")

        if sale.status == Sale.Status.VOID:
            raise SaleAlreadyVoided("Cannot pay a voided sale")

        # Validate total payment matches sale total
        total_paid = sum(Decimal(str(p['amount'])) for p in payments_data)
        if total_paid < sale.total:
            raise PaymentError(
                f"Payment of ₹{total_paid} is less than sale total ₹{sale.total}"
            )

        # Determine payment method label
        if len(payments_data) > 1:
            method_label = Sale.PaymentMethod.SPLIT
        else:
            method_label = payments_data[0]['method']

        # Create payment records
        for p in payments_data:
            Payment.objects.create(
                sale            = sale,
                method          = p['method'],
                amount          = Decimal(str(p['amount'])),
                transaction_ref = p.get('transaction_ref', ''),
                received_by     = received_by,
            )

        sale.status         = Sale.Status.PAID
        sale.payment_method = method_label
        sale.save(update_fields=['status', 'payment_method', 'updated_at'])

        return sale

    @staticmethod
    @transaction.atomic
    def void_sale(sale_id: int, voided_by: User) -> Sale:
        """
        Voids a sale. Restocks all deducted inventory.
        Only PENDING or PAID sales can be voided.
        """
        try:
            sale = Sale.objects.select_for_update().get(id=sale_id)
        except Sale.DoesNotExist:
            raise SaleNotFound(f"Sale {sale_id} not found")

        if sale.status == Sale.Status.VOID:
            raise SaleAlreadyVoided("Sale is already voided")

        # Restock each item
        for item_line in sale.items.select_related('menu_item'):
            try:
                InventoryService.add_stock(
                    menu_item    = item_line.menu_item,
                    branch       = sale.branch,
                    quantity     = item_line.quantity,
                    user         = voided_by,
                    note         = f"Void of {sale.bill_number}",
                )
            except Exception:
                # If an item's BranchInventory no longer exists, skip silently
                # The sale void still proceeds
                pass

        sale.status    = Sale.Status.VOID
        sale.voided_by = voided_by
        sale.voided_at = timezone.now()
        sale.save(update_fields=['status', 'voided_by', 'voided_at', 'updated_at'])

        return sale

    @staticmethod
    def get_sale_detail(sale_id: int) -> Sale:
        try:
            return Sale.objects.prefetch_related(
                'items', 'payments', 'items__menu_item'
            ).select_related('branch', 'billed_by', 'member').get(id=sale_id)
        except Sale.DoesNotExist:
            raise SaleNotFound(f"Sale {sale_id} not found")