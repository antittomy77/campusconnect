from django.urls import path

from apps.dashboard import views

app_name = 'dashboard'

urlpatterns = [
    path('', views.home_view, name='home'),
    path('no-role/', views.no_role_view, name='no_role'),
    path('main-admin/', views.main_admin_dashboard, name='main_admin'),
    path('dept-admin/', views.dept_admin_dashboard, name='dept_admin'),
    path('teacher/', views.teacher_dashboard, name='teacher'),
    path('teacher/<slug:module_slug>/', views.teacher_module_view, name='teacher_module'),
    path('student/', views.student_dashboard, name='student'),
    path('student/<slug:module_slug>/', views.student_module_view, name='student_module'),
]
