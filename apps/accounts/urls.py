from django.urls import path

from apps.accounts import views

app_name = 'accounts'

urlpatterns = [
    path('login/', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),
    path('switch-role/', views.switch_role_view, name='switch_role'),
    path('change-password/', views.change_password_view, name='change_password'),
    path('activate/<uidb64>/<token>/', views.activate_account_view, name='activate'),
    path('manage/roles/', views.manage_roles_view, name='manage_roles'),
    path('manage/dept-admins/create/', views.create_dept_admin_view, name='create_dept_admin'),
    path('manage/roles/assign/', views.assign_staff_role_view, name='assign_staff_role'),
    path('manage/roles/<int:pk>/approve/', views.approve_role_view, name='approve_role'),
    path('manage/roles/<int:pk>/revoke/', views.revoke_role_view, name='revoke_role'),
    path('audit-logs/', views.audit_logs_view, name='audit_logs'),
]
