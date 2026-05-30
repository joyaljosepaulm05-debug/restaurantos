from rest_framework import serializers
from decimal import Decimal
from .models import Sale, SaleItem, Payment


class SaleItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = SaleItem
        fields = [
            'id', 'menu_item', 'item_name', 'short_code',
            'unit_price', 'tax_percent', 'quantity',
            'tax_amount', 'line_total',
        ]


class PaymentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Payment
        fields = ['id', 'method', 'amount', 'transaction_ref', 'received_by', 'created_at']


class SaleSerializer(serializers.ModelSerializer):
    items             = SaleItemSerializer(many=True, read_only=True)
    payments          = PaymentSerializer(many=True, read_only=True)
    branch_name       = serializers.CharField(source='branch.name',          read_only=True)
    billed_by_name    = serializers.CharField(source='billed_by.full_name',   read_only=True)
    member_card       = serializers.CharField(source='member.card_number',    read_only=True)

    class Meta:
        model = Sale
        fields = [
            'id', 'bill_number',
            'branch', 'branch_name',
            'billed_by', 'billed_by_name',
            'member', 'member_card',
            'subtotal', 'tax_total', 'discount_amount', 'total',
            'status', 'payment_method',
            'note', 'items', 'payments',
            'created_at', 'updated_at',
        ]


class CreateSaleItemSerializer(serializers.Serializer):
    menu_item_id = serializers.IntegerField()
    quantity     = serializers.DecimalField(max_digits=10, decimal_places=3, min_value=Decimal('0.001'))


class CreateSaleSerializer(serializers.Serializer):
    branch_id       = serializers.IntegerField()
    items           = CreateSaleItemSerializer(many=True, min_length=1)
    discount_amount = serializers.DecimalField(
        max_digits=10, decimal_places=2, required=False, default=Decimal('0')
    )
    member_id       = serializers.IntegerField(required=False, allow_null=True)
    note            = serializers.CharField(required=False, allow_blank=True, default='')


class ProcessPaymentEntrySerializer(serializers.Serializer):
    method          = serializers.ChoiceField(choices=Sale.PaymentMethod.choices)
    amount          = serializers.DecimalField(max_digits=12, decimal_places=2)
    transaction_ref = serializers.CharField(required=False, allow_blank=True, default='')


class ProcessPaymentSerializer(serializers.Serializer):
    payments = ProcessPaymentEntrySerializer(many=True, min_length=1)


class SaleListSerializer(serializers.ModelSerializer):
    """Lightweight serializer for list views — no nested items/payments."""
    branch_name    = serializers.CharField(source='branch.name',        read_only=True)
    billed_by_name = serializers.CharField(source='billed_by.full_name', read_only=True)

    class Meta:
        model = Sale
        fields = [
            'id', 'bill_number', 'branch', 'branch_name',
            'billed_by', 'billed_by_name',
            'subtotal', 'tax_total', 'discount_amount', 'total',
            'status', 'payment_method', 'created_at',
        ]