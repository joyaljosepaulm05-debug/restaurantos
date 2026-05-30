from django.urls import path
from . import views

urlpatterns = [
    # Users
    path('users/',                        views.AdminUserListCreateView.as_view(), name='admin-user-list'),
    path('users/<int:pk>/',               views.AdminUserDetailView.as_view(),     name='admin-user-detail'),
    path('users/<int:pk>/reset-password/', views.AdminResetPasswordView.as_view(), name='admin-reset-password'),

    # Branches
    path('branches/',                     views.AdminBranchListCreateView.as_view(), name='admin-branch-list'),
    path('branches/<int:pk>/',            views.AdminBranchDetailView.as_view(),     name='admin-branch-detail'),

    # Audit + Reports
    path('audit-log/',                    views.AdminAuditLogView.as_view(),         name='audit-log'),
    path('sales-by-user/',                views.SalesByUserView.as_view(),           name='sales-by-user'),
    path('permissions/',                  views.PermissionReferenceView.as_view(),   name='permissions'),
]