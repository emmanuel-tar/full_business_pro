from django.urls import path
from . import views
urlpatterns = [
 path('room-rack/', views.room_rack, name='room_rack'),
 path('room-rack/<int:pk>/detail/', views.room_detail, name='rack_room_detail'),
 path('room-rack/extend/<int:pk>/', views.extend_stay_action, name='extend_stay'),
 path('room-rack/<int:pk>/dirty/', views.mark_room_dirty, name='mark_room_dirty'),
 path('room-rack/<int:pk>/maintenance/', views.maintenance_issue_create, name='maintenance_issue_create'),
 path('room-rack/<int:pk>/maintenance/<int:issue_pk>/', views.maintenance_issue_update, name='maintenance_issue_update'),
 path('room-rack/<int:pk>/out-of-order/', views.mark_out_of_order, name='mark_out_of_order'),
 path('room-rack/<int:pk>/restore/', views.restore_room_action, name='restore_room'),
 path('check-in/<int:pk>/', views.check_in, name='check_in'),
 path('check-out/<int:pk>/', views.check_out, name='check_out'),
 path('folio/<int:pk>/', views.guest_folio, name='guest_folio'),
 path('transfer/<int:pk>/', views.room_transfer, name='room_transfer'),
 path('housekeeping/', views.housekeeping_list, name='housekeeping_list'),
 path('housekeeping/<int:pk>/update/', views.housekeeping_update, name='housekeeping_update'),
 path('housekeeping/<int:pk>/<str:action>/', views.housekeeping_action, name='housekeeping_action'),
 path('receipt/<int:entry_id>/', views.receipt, name='payment_receipt'),
]
