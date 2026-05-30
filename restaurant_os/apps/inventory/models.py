from django.db import models
from apps.accounts.models import Branch


class Category(models.Model):
    name = models.CharField(max_length=100, unique=True)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return self.name

    class Meta:
        verbose_name_plural = 'Categories'
        ordering = ['name']


class MenuItem(models.Model):
    class Unit(models.TextChoices):
        KG      = 'KG',      'Kilogram'
        LITRE   = 'LITRE',   'Litre'
        PIECE   = 'PIECE',   'Piece'
        PORTION = 'PORTION', 'Portion'
        PACK    = 'PACK',    'Pack'

    short_code  = models.CharField(max_length=20, unique=True, db_index=True)
    name        = models.CharField(max_length=200)
    base_price  = models.DecimalField(max_digits=10, decimal_places=2)
    tax_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    category    = models.ForeignKey(Category, on_delete=models.SET_NULL, null=True, related_name='items')
    unit        = models.CharField(max_length=10, choices=Unit.choices, default=Unit.PIECE)
    tags        = models.JSONField(default=list, blank=True)
    is_available = models.BooleanField(default=True)   # global toggle
    is_active    = models.BooleanField(default=True)   # soft delete
    created_at   = models.DateTimeField(auto_now_add=True)
    updated_at   = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"[{self.short_code}] {self.name}"

    class Meta:
        ordering = ['name']


class BranchInventory(models.Model):
    """
    Per-branch stock record for a MenuItem.
    One record per (MenuItem × Branch) pair — created by signals.py automatically.
    current_stock is the running total, updated atomically on every StockLog insert.
    """
    menu_item      = models.ForeignKey(MenuItem, on_delete=models.CASCADE, related_name='branch_inventories')
    branch         = models.ForeignKey(Branch,   on_delete=models.CASCADE, related_name='inventories')
    current_stock  = models.DecimalField(max_digits=12, decimal_places=3, default=0)
    reorder_level  = models.DecimalField(max_digits=12, decimal_places=3, default=10)
    max_stock      = models.DecimalField(max_digits=12, decimal_places=3, default=500)
    price_override = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    is_available   = models.BooleanField(default=True)  # branch-local toggle

    class Meta:
        unique_together = ('menu_item', 'branch')
        indexes = [
            models.Index(fields=['branch', 'menu_item']),
            models.Index(fields=['branch', 'current_stock']),
        ]

    @property
    def effective_price(self):
        return self.price_override if self.price_override is not None else self.menu_item.base_price

    @property
    def is_low_stock(self):
        return self.current_stock <= self.reorder_level

    @property
    def is_out_of_stock(self):
        return self.current_stock <= 0

    def __str__(self):
        return f"{self.menu_item.name} @ {self.branch.name} — stock: {self.current_stock}"


class StockLog(models.Model):
    """
    Immutable ledger of every stock movement per branch.
    Never edited or deleted after creation.
    """
    class Action(models.TextChoices):
        RESTOCK       = 'RESTOCK',       'Restock'
        SALE          = 'SALE',          'Sale Deduction'
        WASTE         = 'WASTE',         'Waste'
        ADJUST        = 'ADJUST',        'Manual Adjust'
        TRANSFER_IN   = 'TRANSFER_IN',   'Transfer In'
        TRANSFER_OUT  = 'TRANSFER_OUT',  'Transfer Out'

    menu_item    = models.ForeignKey(MenuItem, on_delete=models.CASCADE, related_name='stock_logs')
    branch       = models.ForeignKey(Branch,   on_delete=models.CASCADE, related_name='stock_logs')
    action       = models.CharField(max_length=20, choices=Action.choices)
    quantity     = models.DecimalField(max_digits=12, decimal_places=3)   # positive always
    before_stock = models.DecimalField(max_digits=12, decimal_places=3)
    after_stock  = models.DecimalField(max_digits=12, decimal_places=3)
    reference_id = models.CharField(max_length=100, blank=True)   # sale ID, transfer ID, etc.
    note         = models.TextField(blank=True)
    performed_by = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True)
    created_at   = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['branch', 'menu_item', '-created_at']),
        ]

    def __str__(self):
        return f"{self.action} {self.quantity} × {self.menu_item.short_code} @ {self.branch.name}"


class StockTransfer(models.Model):
    class Status(models.TextChoices):
        PENDING   = 'PENDING',   'Pending'
        COMPLETED = 'COMPLETED', 'Completed'
        CANCELLED = 'CANCELLED', 'Cancelled'

    menu_item     = models.ForeignKey(MenuItem, on_delete=models.CASCADE, related_name='transfers')
    source_branch = models.ForeignKey(Branch, on_delete=models.CASCADE, related_name='transfers_out')
    dest_branch   = models.ForeignKey(Branch, on_delete=models.CASCADE, related_name='transfers_in')
    quantity      = models.DecimalField(max_digits=12, decimal_places=3)
    status        = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    note          = models.TextField(blank=True)
    initiated_by  = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True)
    created_at    = models.DateTimeField(auto_now_add=True)
    completed_at  = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"Transfer {self.quantity} × {self.menu_item.short_code}: {self.source_branch} → {self.dest_branch}"