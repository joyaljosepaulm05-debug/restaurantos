from django.urls import path
from . import views

urlpatterns = [
    path('dashboard/',          views.DashboardSummaryView.as_view(),    name='analytics-dashboard'),
    path('branch-performance/', views.BranchPerformanceView.as_view(),   name='branch-performance'),
    path('trend/',              views.RevenueTrendView.as_view(),         name='revenue-trend'),
    path('top-items/',          views.TopItemsView.as_view(),            name='top-items'),
    path('payment-breakdown/',  views.PaymentBreakdownView.as_view(),    name='payment-breakdown'),
    path('hourly/',             views.HourlyPatternView.as_view(),       name='hourly-pattern'),
    path('top-members/',        views.TopMembersView.as_view(),          name='top-members'),
    path('mobile/',             views.MobileOwnerDashboardView.as_view(), name='mobile-dashboard'),
    path('attendance/',         views.AttendanceOverviewView.as_view(),  name='attendance-overview'),
]