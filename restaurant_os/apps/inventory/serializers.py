from rest_framework import serializers
from .models import Category, MenuItem, BranchInventory, StockLog, StockTransfer


class CategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = ['id', 'name', 'is_active']


class MenuItemSerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(source='category.name', read_only=True)

    class Meta:
        model = MenuItem
        fields = [
            'id', 'short_code', 'name', 'base_price', 'tax_percent',
            'category', 'category_name', 'unit', 'tags',
            'is_available', 'is_active', 'created_at',
        ]
        read_only_fields = ['created_at']


class BranchInventorySerializer(serializers.ModelSerializer):
    item_name     = serializers.CharField(source='menu_item.name',       read_only=True)
    short_code    = serializers.CharField(source='menu_item.short_code',  read_only=True)
    branch_name   = serializers.CharField(source='branch.name',           read_only=True)
    effective_price = serializers.DecimalField(
        max_digits=10, decimal_places=2, read_only=True
    )
    is_low_stock    = serializers.BooleanField(read_only=True)
    is_out_of_stock = serializers.BooleanField(read_only=True)

    class Meta:
        model = BranchInventory
        fields = [
            'id', 'menu_item', 'item_name', 'short_code',
            'branch', 'branch_name',
            'current_stock', 'reorder_level', 'max_stock',
            'price_override', 'effective_price', 'is_available',
            'is_low_stock', 'is_out_of_stock',
        ]
        read_only_fields = ['current_stock']


class PLULookupSerializer(serializers.Serializer):
    short_code = serializers.CharField()
    branch_id  = serializers.IntegerField()


class StockAddSerializer(serializers.Serializer):
    menu_item_id = serializers.IntegerField()
    branch_id    = serializers.IntegerField()
    quantity     = serializers.DecimalField(max_digits=12, decimal_places=3)
    note         = serializers.CharField(required=False, allow_blank=True, default='')


class StockDeductSerializer(serializers.Serializer):
    menu_item_id = serializers.IntegerField()
    branch_id    = serializers.IntegerField()
    quantity     = serializers.DecimalField(max_digits=12, decimal_places=3)
    action       = serializers.ChoiceField(choices=['WASTE', 'ADJUST'], default='ADJUST')
    note         = serializers.CharField(required=False, allow_blank=True, default='')


class StockTransferSerializer(serializers.Serializer):
    menu_item_id    = serializers.IntegerField()
    source_branch_id = serializers.IntegerField()
    dest_branch_id   = serializers.IntegerField()
    quantity         = serializers.DecimalField(max_digits=12, decimal_places=3)
    note             = serializers.CharField(required=False, allow_blank=True, default='')


class StockLogSerializer(serializers.ModelSerializer):
    item_name    = serializers.CharField(source='menu_item.name',  read_only=True)
    branch_name  = serializers.CharField(source='branch.name',     read_only=True)
    performed_by_name = serializers.CharField(source='performed_by.full_name', read_only=True)

    class Meta:
        model = StockLog
        fields = [
            'id', 'menu_item', 'item_name', 'branch', 'branch_name',
            'action', 'quantity', 'before_stock', 'after_stock',
            'reference_id', 'note', 'performed_by', 'performed_by_name', 'created_at',
        ]


class BranchPriceOverrideSerializer(serializers.Serializer):
    price = serializers.DecimalField(
        max_digits=10, decimal_places=2, allow_null=True, required=False
    )