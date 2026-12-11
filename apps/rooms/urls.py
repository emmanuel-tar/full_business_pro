from django.urls import path

from . import views


urlpatterns = [
    path('', views.room_overview, name='room_overview'),
    path('overview/', views.room_overview, name='room_overview_alias'),
    path('types/', views.room_types, name='room_types'),
    path('types/new/', views.room_type_create, name='room_type_create'),
    path('types/<int:pk>/', views.room_type_detail, name='room_type_detail'),
    path('types/<int:pk>/edit/', views.room_type_update, name='room_type_update'),
    path('types/<int:pk>/toggle/', views.room_type_toggle, name='room_type_toggle'),
    path('floors/', views.floors, name='floors'),
    path('floors/new/', views.floor_create, name='floor_create'),
    path('floors/<int:pk>/', views.floor_detail, name='floor_detail'),
    path('floors/<int:pk>/edit/', views.floor_update, name='floor_update'),
    path('floors/<int:pk>/toggle/', views.floor_toggle, name='floor_toggle'),
    path('all/', views.room_list, name='room_list'),
    path('all/new/', views.room_create, name='room_create'),
    path('all/<int:pk>/', views.room_detail, name='room_detail'),
    path('all/<int:pk>/edit/', views.room_update, name='room_update'),
    path('all/<int:pk>/toggle/', views.room_toggle, name='room_toggle'),
    path('bulk-create/', views.bulk_room_create, name='bulk_room_create'),
    path('categories/', views.room_types, name='room_categories'),
]
