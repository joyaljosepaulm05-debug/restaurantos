from django.urls import path
from . import views

urlpatterns = [
    # Lookup (billing screen)
    path('lookup/',                   views.CardLookupView.as_view(),      name='member-lookup'),

    # CRUD
    path('',                          views.MemberListView.as_view(),      name='member-list'),
    path('<int:pk>/',                 views.MemberDetailView.as_view(),    name='member-detail'),

    # Credit operations
    path('<int:pk>/topup/',           views.TopUpView.as_view(),           name='member-topup'),
    path('<int:pk>/statement/',       views.MemberStatementView.as_view(), name='member-statement'),
    path('credit-payment/',           views.CreditPaymentView.as_view(),   name='credit-payment'),
    path('reversal/',                 views.ReversalView.as_view(),        name='credit-reversal'),
]