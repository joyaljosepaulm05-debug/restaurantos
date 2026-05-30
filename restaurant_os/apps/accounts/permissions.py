from rest_framework.permissions import BasePermission


class IsOwner(BasePermission):
    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and request.user.role == 'OWNER')


class IsOwnerOrManager(BasePermission):
    def has_permission(self, request, view):
        return bool(
            request.user and
            request.user.is_authenticated and
            request.user.role in ('OWNER', 'MANAGER')
        )


class IsBillingStaff(BasePermission):
    def has_permission(self, request, view):
        return bool(
            request.user and
            request.user.is_authenticated and
            request.user.role in ('OWNER', 'MANAGER', 'BILLING')
        )


class IsSameBranch(BasePermission):
    """Object-level: ensure staff can only access their own branch's objects."""
    def has_object_permission(self, request, view, obj):
        if request.user.role == 'OWNER':
            return True
        branch = getattr(obj, 'branch', None) or getattr(obj, 'branch_id', None)
        return branch == request.user.branch or branch == request.user.branch_id