from django.urls import path
from . import views

urlpatterns = [
    # PLU + Menu
    path('plu/',                views.PLULookupView.as_view(),       name='plu-lookup'),
    path('menu/',               views.BillingMenuView.as_view(),     name='billing-menu'),

    # Categories
    path('categories/',         views.CategoryListView.as_view(),    name='category-list'),

    # Menu items
    path('items/',              views.MenuItemListView.as_view(),    name='item-list'),
    path('items/<int:pk>/',     views.MenuItemDetailView.as_view(),  name='item-detail'),

    # Stock views
    path('stock/',              views.BranchStockView.as_view(),     name='branch-stock'),
    path('stock/add/',          views.StockAddView.as_view(),        name='stock-add'),
    path('stock/deduct/',       views.StockDeductView.as_view(),     name='stock-deduct'),
    path('stock/transfer/',     views.StockTransferView.as_view(),   name='stock-transfer'),
    path('stock/history/',      views.StockHistoryView.as_view(),    name='stock-history'),

    # Alerts
    path('alerts/low-stock/',   views.LowStockAlertView.as_view(),  name='low-stock-alerts'),

    # Price override
    path('items/<int:item_id>/branches/<int:branch_id>/price/',
         views.BranchPriceOverrideView.as_view(), name='price-override'),
]