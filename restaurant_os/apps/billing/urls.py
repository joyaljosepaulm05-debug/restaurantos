from django.urls import path
from . import views

urlpatterns = [
    path('',                         views.SaleListView.as_view(),     name='sale-list'),
    path('create/',                  views.CreateSaleView.as_view(),   name='sale-create'),
    path('<int:pk>/',                views.SaleDetailView.as_view(),   name='sale-detail'),
    path('<int:pk>/pay/',            views.ProcessPaymentView.as_view(), name='sale-pay'),
    path('<int:pk>/void/',           views.VoidSaleView.as_view(),     name='sale-void'),
    path('<int:pk>/receipt/',        views.PrintReceiptView.as_view(), name='sale-receipt'),
]