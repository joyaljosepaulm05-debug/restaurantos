from django.urls import path
from . import views

urlpatterns = [
    # Face recognition (kiosk — no JWT)
    path('checkin/',           views.CheckInView.as_view(),          name='face-checkin'),
    path('checkout/',          views.CheckOutView.as_view(),         name='face-checkout'),

    # Manual (manager fallback — JWT required)
    path('checkin/manual/',    views.ManualCheckInView.as_view(),    name='manual-checkin'),
    path('checkout/manual/',   views.ManualCheckOutView.as_view(),   name='manual-checkout'),

    # Face registration
    path('register-face/',     views.RegisterFaceView.as_view(),     name='register-face'),

    # Breaks
    path('break/start/',       views.StartBreakView.as_view(),       name='break-start'),
    path('break/end/',         views.EndBreakView.as_view(),         name='break-end'),

    # Shifts
    path('shifts/',            views.ShiftListCreateView.as_view(),  name='shift-list'),
    path('shifts/<int:pk>/',   views.ShiftDetailView.as_view(),      name='shift-detail'),
    path('assignments/',       views.ShiftAssignmentView.as_view(),  name='shift-assignments'),
    path('assignments/<int:pk>/remove/',
                               views.ShiftAssignmentView.as_view(),  name='assignment-remove'),

    # Policy
    path('policy/',            views.AttendancePolicyView.as_view(), name='attendance-policy'),

    # Daily views
    path('today/',             views.TodayAttendanceView.as_view(),  name='today-attendance'),
    path('summary/',           views.AttendanceSummaryView.as_view(), name='attendance-summary'),
    path('late-arrivals/',     views.LateArrivalsView.as_view(),     name='late-arrivals'),
    path('absent/',            views.AbsentListView.as_view(),       name='absent-list'),

    # Staff history
    path('staff/<int:user_id>/', views.StaffAttendanceDetailView.as_view(), name='staff-detail'),

    # Monthly report
    path('monthly/',           views.MonthlyReportView.as_view(),   name='monthly-report'),

    # Correction
    path('records/<int:record_id>/correct/',
                               views.CorrectionView.as_view(),      name='correct-record'),
]