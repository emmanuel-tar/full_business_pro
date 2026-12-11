from django.urls import path
from . import views
urlpatterns = [
    path('', views.finance_dashboard, name='finance_dashboard'),
    path('expenses/', views.expense_list, name='expense_list'),
    path('expenses/new/', views.expense_create, name='expense_create'),
    path('expenses/<int:pk>/approve/', views.expense_approve, name='expense_approve'),
    path('cashier/', views.cashier, name='cashier'),
    path('cashier/open/', views.shift_open, name='shift_open'),
    path('cashier/<int:pk>/close/', views.shift_close, name='shift_close'),
    path('night-audit/', views.night_audit, name='night_audit'),
    path('night-audit/<int:pk>/close/', views.night_audit_close, name='night_audit_close'),
]
