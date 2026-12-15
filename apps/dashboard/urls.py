from django.urls import path

from apps.dashboard import views

app_name = 'dashboard'

urlpatterns = [
    path('', views.home_view, name='home'),
    path('no-role/', views.no_role_view, name='no_role'),
    path('main-admin/', views.main_admin_dashboard, name='main_admin'),
    path('dept-admin/', views.dept_admin_dashboard, name='dept_admin'),
    path('teacher/', views.teacher_dashboard, name='teacher'),
    path('student/', views.student_dashboard, name='student'),
]
