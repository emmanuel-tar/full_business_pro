from django.urls import path

from . import views


urlpatterns = [
    path('', views.booking_dashboard, name='booking_dashboard'),
    path('all/', views.booking_list, name='booking_list'),
    path('new/', views.booking_create, name='booking_create'),
    path('availability/', views.booking_availability, name='booking_availability'),
    path('calendar/', views.booking_calendar, name='booking_calendar'),
    path('groups/', views.group_booking_list, name='group_booking_list'),
    path('groups/new/', views.group_booking_create, name='group_booking_create'),
    path('corporate/', views.corporate_customer_list, name='corporate_customer_list'),
    path('corporate/new/', views.corporate_customer_create, name='corporate_customer_create'),
    path('settings/', views.reservation_policy, name='reservation_policy'),
    path(
        'settings/payment-methods/',
        views.payment_method_manage,
        name='payment_method_manage',
    ),
    path(
        'settings/payment-methods/<int:pk>/',
        views.payment_method_manage,
        name='payment_method_edit',
    ),
    path(
        'corporate/<int:customer_pk>/rates/new/',
        views.corporate_rate_create,
        name='corporate_rate_create',
    ),
    path('<int:pk>/', views.booking_detail, name='booking_detail'),
    path('<int:pk>/edit/', views.booking_update, name='booking_update'),
    path('<int:pk>/confirm/', views.booking_confirm, name='booking_confirm'),
    path('<int:pk>/cancel/', views.booking_cancel, name='booking_cancel'),
    path('<int:pk>/no-show/', views.booking_no_show, name='booking_no_show'),
    path('<int:pk>/payments/', views.booking_payment, name='booking_payment'),
    path('<int:pk>/refunds/', views.booking_refund, name='booking_refund'),
    path(
        '<int:pk>/corporate-invoice/',
        views.corporate_invoice_issue,
        name='corporate_invoice_issue',
    ),
    path(
        '<int:pk>/corporate-invoice/payment/',
        views.corporate_invoice_payment,
        name='corporate_invoice_payment',
    ),
]
