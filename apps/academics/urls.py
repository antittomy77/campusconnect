from django.urls import path

from apps.academics import views

app_name = 'academics'

urlpatterns = [
    path('departments/', views.department_list_view, name='department_list'),
    path('departments/create/', views.department_create_view, name='department_create'),
    path('departments/<int:pk>/edit/', views.department_edit_view, name='department_edit'),
    path('departments/<int:pk>/toggle/', views.department_toggle_status_view, name='department_toggle'),
    path('students/', views.student_list_view, name='student_list'),
    path('students/create/', views.student_create_view, name='student_create'),
    path('students/<int:pk>/edit/', views.student_edit_view, name='student_edit'),
    path('students/<int:pk>/toggle/', views.student_toggle_status_view, name='student_toggle'),
    path('teachers/', views.teacher_list_view, name='teacher_list'),
    path('teachers/create/', views.teacher_create_view, name='teacher_create'),
    path('teachers/<int:pk>/edit/', views.teacher_edit_view, name='teacher_edit'),
    path('teachers/<int:pk>/toggle/', views.teacher_toggle_status_view, name='teacher_toggle'),
    path('subjects/', views.subject_list_view, name='subject_list'),
    path('subjects/create/', views.subject_create_view, name='subject_create'),
    path('subjects/<int:pk>/edit/', views.subject_edit_view, name='subject_edit'),
    path('assignments/', views.assignment_list_view, name='assignment_list'),
    path('assignments/create/', views.assignment_create_view, name='assignment_create'),
    path('assignments/<int:pk>/toggle/', views.assignment_toggle_view, name='assignment_toggle'),
]
