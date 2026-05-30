from django.db import models
from django.utils import timezone
import uuid


def generate_bill_number():
    today = timezone.now().strftime('%Y%m%d')
    suffix = uuid.uuid4().hex[:4].upper()
    return f"BILL-{today}-{suffix}"


class Sale(models.Model):

    class Status(models.TextChoices):
        PENDING = 'PENDING', 'Pending'
        PAID    = 'PAID',    'Paid'
        VOID    = 'VOID',    'Void'

    class PaymentMethod(models.TextChoices):
        CASH   = 'CASH',   'Cash'
        CARD   = 'CARD',   'Card'
        UPI    = 'UPI',    'UPI'
        CREDIT = 'CREDIT', 'Member Credit'
        SPLIT  = 'SPLIT',  'Split'

    bill_number     = models.CharField(max_length=30, unique=True, default=generate_bill_number)
    branch          = models.ForeignKey('accounts.Branch', on_delete=models.PROTECT, related_name='sales')
    billed_by       = models.ForeignKey('accounts.User',   on_delete=models.PROTECT, related_name='billed_sales')
    member          = models.ForeignKey('members.Member',  on_delete=models.SET_NULL,
                                        null=True, blank=True, related_name='sales')

    # Financials — frozen at billing time, NEVER recalculated
    subtotal        = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    tax_total       = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    discount_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    total           = models.DecimalField(max_digits=12, decimal_places=2, default=0)

    status          = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    payment_method  = models.CharField(max_length=10, choices=PaymentMethod.choices,
                                       null=True, blank=True)

    note            = models.TextField(blank=True)
    voided_by       = models.ForeignKey('accounts.User', on_delete=models.SET_NULL,
                                        null=True, blank=True, related_name='voided_sales')
    voided_at       = models.DateTimeField(null=True, blank=True)
    created_at      = models.DateTimeField(auto_now_add=True)
    updated_at      = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['branch', '-created_at']),
            models.Index(fields=['status']),
            models.Index(fields=['bill_number']),
        ]

    def __str__(self):
        return f"{self.bill_number} — ₹{self.total} [{self.status}]"


class SaleItem(models.Model):
    sale        = models.ForeignKey(Sale, on_delete=models.CASCADE, related_name='items')
    menu_item   = models.ForeignKey('inventory.MenuItem', on_delete=models.PROTECT)

    # Snapshot fields — frozen at billing time so history is preserved
    # even if the menu item is later edited or deleted
    item_name   = models.CharField(max_length=200)
    short_code  = models.CharField(max_length=20)
    unit_price  = models.DecimalField(max_digits=10, decimal_places=2)
    tax_percent = models.DecimalField(max_digits=5,  decimal_places=2)
    quantity    = models.DecimalField(max_digits=10, decimal_places=3)
    tax_amount  = models.DecimalField(max_digits=10, decimal_places=2)
    line_total  = models.DecimalField(max_digits=12, decimal_places=2)

    def __str__(self):
        return f"{self.quantity} × {self.item_name} = ₹{self.line_total}"


class Payment(models.Model):
    sale            = models.ForeignKey(Sale, on_delete=models.CASCADE, related_name='payments')
    method          = models.CharField(max_length=10, choices=Sale.PaymentMethod.choices)
    amount          = models.DecimalField(max_digits=12, decimal_places=2)
    transaction_ref = models.CharField(max_length=100, blank=True)
    received_by     = models.ForeignKey('accounts.User', on_delete=models.PROTECT)
    created_at      = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.method} ₹{self.amount} for {self.sale.bill_number}"