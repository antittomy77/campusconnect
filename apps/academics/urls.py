from django.urls import path

from apps.academics import views

app_name = 'academics'

urlpatterns = [
    path('departments/', views.department_list_view, name='department_list'),
    path('departments/create/', views.department_create_view, name='department_create'),
    path('departments/<int:pk>/edit/', views.department_edit_view, name='department_edit'),
    path('departments/<int:pk>/toggle/', views.department_toggle_status_view, name='department_toggle'),
]
