from django.urls import path

from apps.accounts import views

app_name = 'accounts'

urlpatterns = [
    path('login/', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),
    path('switch-role/', views.switch_role_view, name='switch_role'),
    path('change-password/', views.change_password_view, name='change_password'),
    path('activate/<uidb64>/<token>/', views.activate_account_view, name='activate'),
    path('register/teacher/', views.register_teacher_view, name='register_teacher'),
    path('register/dept-admin/', views.register_dept_admin_view, name='register_dept_admin'),
    path('request-role/', views.request_staff_role_view, name='request_staff_role'),
    path('dept/teacher-requests/', views.dept_teacher_requests_view, name='dept_teacher_requests'),
    path('dept/teacher-requests/<int:pk>/approve/', views.dept_approve_teacher_request_view, name='dept_approve_teacher_request'),
    path('dept/teacher-requests/<int:pk>/reject/', views.dept_reject_teacher_request_view, name='dept_reject_teacher_request'),
    path('manage/roles/', views.manage_roles_view, name='manage_roles'),
    path('manage/dept-admins/', views.dept_admin_list_view, name='dept_admin_list'),
    path('manage/dept-admins/create/', views.create_dept_admin_view, name='create_dept_admin'),
    path('manage/dept-admins/<int:user_id>/edit/', views.edit_dept_admin_view, name='edit_dept_admin'),
    path('manage/dept-admins/<int:user_id>/toggle/', views.toggle_dept_admin_status_view, name='toggle_dept_admin'),
    path('manage/roles/assign/', views.assign_staff_role_view, name='assign_staff_role'),
    path('manage/roles/<int:pk>/approve/', views.approve_role_view, name='approve_role'),
    path('manage/roles/<int:pk>/reject/', views.reject_role_view, name='reject_role'),
    path('manage/roles/<int:pk>/revoke/', views.revoke_role_view, name='revoke_role'),
    path('audit-logs/', views.audit_logs_view, name='audit_logs'),
]
