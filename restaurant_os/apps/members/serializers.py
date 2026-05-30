from rest_framework import serializers
from decimal import Decimal
from .models import Member, CreditLedger


class MemberSerializer(serializers.ModelSerializer):
    balance          = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    available_credit = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)

    class Meta:
        model  = Member
        fields = [
            'id', 'card_number', 'full_name', 'phone', 'email',
            'tier', 'credit_limit', 'balance', 'available_credit',
            'is_active', 'joined_at',
        ]
        read_only_fields = ['card_number', 'joined_at', 'balance', 'available_credit']


class MemberCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model  = Member
        fields = ['full_name', 'phone', 'email', 'tier', 'credit_limit']


class CardLookupSerializer(serializers.Serializer):
    """Used for quick card swipe / phone lookup at billing screen."""
    card_number = serializers.CharField(required=False)
    phone       = serializers.CharField(required=False)

    def validate(self, attrs):
        if not attrs.get('card_number') and not attrs.get('phone'):
            raise serializers.ValidationError("Provide card_number or phone")
        return attrs


class TopUpSerializer(serializers.Serializer):
    amount      = serializers.DecimalField(
        max_digits=10, decimal_places=2,
        min_value=Decimal('1.00')
    )
    description = serializers.CharField(required=False, allow_blank=True, default='')


class CreditLedgerSerializer(serializers.ModelSerializer):
    sale_bill    = serializers.CharField(source='sale.bill_number', read_only=True)
    created_by_name = serializers.CharField(source='created_by.full_name', read_only=True)

    class Meta:
        model  = CreditLedger
        fields = [
            'id', 'entry_type', 'amount', 'description',
            'sale', 'sale_bill', 'created_by', 'created_by_name', 'created_at',
        ]


class CreditPaymentSerializer(serializers.Serializer):
    """Pay a bill using member credit."""
    sale_id     = serializers.IntegerField()
    card_number = serializers.CharField()
    amount      = serializers.DecimalField(max_digits=12, decimal_places=2)


class ReversalSerializer(serializers.Serializer):
    entry_id = serializers.IntegerField()
    reason   = serializers.CharField(required=False, allow_blank=True, default='')