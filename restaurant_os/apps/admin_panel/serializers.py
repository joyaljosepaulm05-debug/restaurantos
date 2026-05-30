from rest_framework import serializers
from apps.accounts.models import User, Branch
from apps.billing.models import Sale
from .models import AdminAuditLog


class AdminUserListSerializer(serializers.ModelSerializer):
    branch_name = serializers.CharField(source='branch.name', read_only=True)

    class Meta:
        model  = User
        fields = [
            'id', 'email', 'full_name', 'role',
            'branch', 'branch_name', 'is_active', 'date_joined',
        ]
        read_only_fields = ['date_joined']


class AdminUserCreateSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, min_length=6)
    branch   = serializers.PrimaryKeyRelatedField(
        queryset=Branch.objects.all(),
        allow_null=True,
        required=False,
    )

    class Meta:
        model  = User
        fields = ['email', 'full_name', 'role', 'branch', 'password']

    def validate_email(self, value):
        if User.objects.filter(email=value).exists():
            raise serializers.ValidationError("A user with this email already exists.")
        return value

    def create(self, validated_data):
        password = validated_data.pop('password')
        user     = User(**validated_data)
        user.set_password(password)
        user.save()
        return user


class AdminUserUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model  = User
        fields = ['full_name', 'role', 'branch', 'is_active']


class AdminBranchSerializer(serializers.ModelSerializer):
    staff_count = serializers.SerializerMethodField()

    class Meta:
        model  = Branch
        fields = ['id', 'name', 'address', 'phone', 'is_active', 'staff_count']

    def get_staff_count(self, obj):
        return obj.staff.filter(is_active=True).count()


class AdminAuditLogSerializer(serializers.ModelSerializer):
    performed_by_name = serializers.CharField(source='performed_by.full_name', read_only=True)
    target_user_name  = serializers.CharField(source='target_user.full_name',  read_only=True)
    target_branch_name = serializers.CharField(source='target_branch.name',    read_only=True)

    class Meta:
        model  = AdminAuditLog
        fields = [
            'id', 'action_type', 'description', 'metadata',
            'performed_by', 'performed_by_name',
            'target_user', 'target_user_name',
            'target_branch', 'target_branch_name',
            'ip_address', 'created_at',
        ]


class SalesByUserSerializer(serializers.Serializer):
    user_id    = serializers.IntegerField()
    full_name  = serializers.CharField()
    bill_count = serializers.IntegerField()
    revenue    = serializers.DecimalField(max_digits=12, decimal_places=2)
    avg_bill   = serializers.DecimalField(max_digits=10, decimal_places=2)


class ResetPasswordSerializer(serializers.Serializer):
    new_password = serializers.CharField(min_length=6)