from decimal import Decimal
from datetime import date

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from django.db.models import Sum, Count, Avg

from apps.accounts.models import User, Branch
from apps.accounts.permissions import IsOwner
from apps.billing.models import Sale
from .models import AdminAuditLog
from .serializers import (
    AdminUserListSerializer, AdminUserCreateSerializer,
    AdminUserUpdateSerializer, AdminBranchSerializer,
    AdminAuditLogSerializer, ResetPasswordSerializer,
)


def get_client_ip(request):
    x_forwarded = request.META.get('HTTP_X_FORWARDED_FOR')
    if x_forwarded:
        return x_forwarded.split(',')[0].strip()
    return request.META.get('REMOTE_ADDR')


def log_action(performed_by, action_type, description,
               target_user=None, target_branch=None,
               metadata=None, request=None):
    AdminAuditLog.objects.create(
        performed_by  = performed_by,
        action_type   = action_type,
        description   = description,
        target_user   = target_user,
        target_branch = target_branch,
        metadata      = metadata or {},
        ip_address    = get_client_ip(request) if request else None,
    )


# ── User Management ───────────────────────────────────────────────────────────

class AdminUserListCreateView(APIView):
    permission_classes = [IsOwner]

    def get(self, request):
        role      = request.query_params.get('role')
        branch_id = request.query_params.get('branch_id')
        search    = request.query_params.get('search', '')

        qs = User.objects.select_related('branch').all()

        if role:
            qs = qs.filter(role=role.upper())
        if branch_id:
            qs = qs.filter(branch_id=branch_id)
        if search:
            qs = qs.filter(full_name__icontains=search) | \
                 User.objects.filter(email__icontains=search)
            qs = qs.distinct()

        return Response(AdminUserListSerializer(qs, many=True).data)

    def post(self, request):
        s = AdminUserCreateSerializer(data=request.data)
        if not s.is_valid():
            return Response(s.errors, status=400)

        user = s.save()

        log_action(
            performed_by  = request.user,
            action_type   = AdminAuditLog.ActionType.USER_CREATED,
            description   = f"Created user {user.email} with role {user.role}",
            target_user   = user,
            metadata      = {'email': user.email, 'role': user.role},
            request       = request,
        )

        return Response(AdminUserListSerializer(user).data, status=201)


class AdminUserDetailView(APIView):
    permission_classes = [IsOwner]

    def get_object(self, pk):
        try:
            return User.objects.select_related('branch').get(pk=pk)
        except User.DoesNotExist:
            return None

    def get(self, request, pk):
        user = self.get_object(pk)
        if not user:
            return Response({'error': True, 'message': 'User not found'}, status=404)
        return Response(AdminUserListSerializer(user).data)

    def patch(self, request, pk):
        user = self.get_object(pk)
        if not user:
            return Response({'error': True, 'message': 'User not found'}, status=404)

        old_role = user.role
        s        = AdminUserUpdateSerializer(user, data=request.data, partial=True)
        if not s.is_valid():
            return Response(s.errors, status=400)

        updated = s.save()

        log_action(
            performed_by = request.user,
            action_type  = AdminAuditLog.ActionType.USER_UPDATED,
            description  = f"Updated user {user.email}",
            target_user  = user,
            metadata     = {'old_role': old_role, 'new_role': updated.role},
            request      = request,
        )

        return Response(AdminUserListSerializer(updated).data)

    def delete(self, request, pk):
        user = self.get_object(pk)
        if not user:
            return Response({'error': True, 'message': 'User not found'}, status=404)

        was_active   = user.is_active
        user.is_active = False
        user.save(update_fields=['is_active'])

        action = (AdminAuditLog.ActionType.USER_DEACTIVATED
                  if was_active else AdminAuditLog.ActionType.USER_ACTIVATED)

        log_action(
            performed_by = request.user,
            action_type  = action,
            description  = f"{'Deactivated' if was_active else 'Activated'} user {user.email}",
            target_user  = user,
            request      = request,
        )

        return Response({'message': f"User {'deactivated' if was_active else 'activated'}"})


class AdminResetPasswordView(APIView):
    permission_classes = [IsOwner]

    def post(self, request, pk):
        try:
            user = User.objects.get(pk=pk)
        except User.DoesNotExist:
            return Response({'error': True, 'message': 'User not found'}, status=404)

        s = ResetPasswordSerializer(data=request.data)
        if not s.is_valid():
            return Response(s.errors, status=400)

        user.set_password(s.validated_data['new_password'])
        user.save(update_fields=['password'])

        log_action(
            performed_by = request.user,
            action_type  = AdminAuditLog.ActionType.PASSWORD_RESET,
            description  = f"Password reset for {user.email}",
            target_user  = user,
            request      = request,
        )

        return Response({'message': f"Password reset for {user.email}"})


# ── Branch Management ─────────────────────────────────────────────────────────

class AdminBranchListCreateView(APIView):
    permission_classes = [IsOwner]

    def get(self, request):
        branches = Branch.objects.all()
        return Response(AdminBranchSerializer(branches, many=True).data)

    def post(self, request):
        s = AdminBranchSerializer(data=request.data)
        if not s.is_valid():
            return Response(s.errors, status=400)

        branch = s.save()

        log_action(
            performed_by  = request.user,
            action_type   = AdminAuditLog.ActionType.BRANCH_CREATED,
            description   = f"Created branch '{branch.name}'",
            target_branch = branch,
            metadata      = {'name': branch.name, 'address': branch.address},
            request       = request,
        )

        return Response(AdminBranchSerializer(branch).data, status=201)


class AdminBranchDetailView(APIView):
    permission_classes = [IsOwner]

    def get_object(self, pk):
        try:
            return Branch.objects.get(pk=pk)
        except Branch.DoesNotExist:
            return None

    def get(self, request, pk):
        branch = self.get_object(pk)
        if not branch:
            return Response({'error': True, 'message': 'Branch not found'}, status=404)
        return Response(AdminBranchSerializer(branch).data)

    def patch(self, request, pk):
        branch = self.get_object(pk)
        if not branch:
            return Response({'error': True, 'message': 'Branch not found'}, status=404)

        s = AdminBranchSerializer(branch, data=request.data, partial=True)
        if not s.is_valid():
            return Response(s.errors, status=400)

        updated = s.save()

        log_action(
            performed_by  = request.user,
            action_type   = AdminAuditLog.ActionType.BRANCH_UPDATED,
            description   = f"Updated branch '{branch.name}'",
            target_branch = branch,
            request       = request,
        )

        return Response(AdminBranchSerializer(updated).data)

    def delete(self, request, pk):
        branch = self.get_object(pk)
        if not branch:
            return Response({'error': True, 'message': 'Branch not found'}, status=404)

        branch.is_active = not branch.is_active
        branch.save(update_fields=['is_active'])

        log_action(
            performed_by  = request.user,
            action_type   = AdminAuditLog.ActionType.BRANCH_TOGGLED,
            description   = f"Branch '{branch.name}' set to is_active={branch.is_active}",
            target_branch = branch,
            request       = request,
        )

        return Response({'message': f"Branch {'activated' if branch.is_active else 'deactivated'}"})


# ── Audit Log ─────────────────────────────────────────────────────────────────

class AdminAuditLogView(APIView):
    permission_classes = [IsOwner]

    def get(self, request):
        action    = request.query_params.get('action')
        user_id   = request.query_params.get('user_id')
        limit     = int(request.query_params.get('limit', 50))

        qs = AdminAuditLog.objects.select_related(
            'performed_by', 'target_user', 'target_branch'
        )

        if action:
            qs = qs.filter(action_type=action.upper())
        if user_id:
            qs = qs.filter(performed_by_id=user_id)

        qs = qs.order_by('-created_at')[:min(limit, 200)]
        return Response(AdminAuditLogSerializer(qs, many=True).data)


# ── Sales by Staff ────────────────────────────────────────────────────────────

class SalesByUserView(APIView):
    permission_classes = [IsOwner]

    def get(self, request):
        date_str  = request.query_params.get('date')
        branch_id = request.query_params.get('branch_id')

        qs = Sale.objects.filter(status=Sale.Status.PAID)

        if date_str:
            try:
                target_date = date.fromisoformat(date_str)
                qs = qs.filter(created_at__date=target_date)
            except ValueError:
                pass

        if branch_id:
            qs = qs.filter(branch_id=branch_id)

        report = (
            qs.values('billed_by__id', 'billed_by__full_name')
              .annotate(
                  bill_count = Count('id'),
                  revenue    = Sum('total'),
                  avg_bill   = Avg('total'),
              )
              .order_by('-revenue')
        )

        return Response([
            {
                'user_id':    row['billed_by__id'],
                'full_name':  row['billed_by__full_name'],
                'bill_count': row['bill_count'],
                'revenue':    str(row['revenue'] or 0),
                'avg_bill':   str((row['avg_bill'] or Decimal('0')).quantize(Decimal('0.01'))),
            }
            for row in report
        ])


# ── Permission Reference ──────────────────────────────────────────────────────

class PermissionReferenceView(APIView):
    permission_classes = [IsOwner]

    def get(self, request):
        return Response({
            'roles': {
                'OWNER':     'Full access to everything including admin panel',
                'MANAGER':   'Inventory, billing, members, attendance, analytics',
                'BILLING':   'Create sales, process payments, view menu',
                'INVENTORY': 'Manage stock, view items',
            },
            'role_choices': User.Role.choices,
        })