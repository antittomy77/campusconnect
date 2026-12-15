from django.contrib import messages
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.academics.forms import DepartmentForm
from apps.academics.models import Department
from apps.accounts.audit import log_security_event
from apps.accounts.models import RoleAssignment
from apps.accounts.permissions import role_required


@role_required(RoleAssignment.Role.MAIN_ADMIN)
def department_list_view(request):
    departments = Department.objects.annotate(
        dept_admin_count=Count(
            'role_assignments',
            filter=Q(
                role_assignments__role=RoleAssignment.Role.DEPT_ADMIN,
                role_assignments__status=RoleAssignment.Status.APPROVED,
            ),
            distinct=True,
        )
    ).order_by('code')
    return render(request, 'academics/department_list.html', {'departments': departments})


@role_required(RoleAssignment.Role.MAIN_ADMIN)
def department_create_view(request):
    if request.method == 'POST':
        form = DepartmentForm(request.POST)
        if form.is_valid():
            department = form.save(commit=False)
            department.created_by = request.user
            department.save()
            log_security_event(
                actor=request.user,
                action='DEPARTMENT_CREATED',
                target_model='Department',
                target_id=department.pk,
                details={'code': department.code, 'name': department.name},
                request=request,
            )
            messages.success(request, f'Department "{department}" created.')
            return redirect('academics:department_list')
    else:
        form = DepartmentForm()
    return render(
        request,
        'academics/department_form.html',
        {'form': form, 'page_title': 'Create Department', 'submit_label': 'Create Department'},
    )


@role_required(RoleAssignment.Role.MAIN_ADMIN)
def department_edit_view(request, pk):
    department = get_object_or_404(Department, pk=pk)
    if request.method == 'POST':
        form = DepartmentForm(request.POST, instance=department)
        if form.is_valid():
            department = form.save()
            log_security_event(
                actor=request.user,
                action='DEPARTMENT_UPDATED',
                target_model='Department',
                target_id=department.pk,
                details={'code': department.code, 'name': department.name, 'is_active': department.is_active},
                request=request,
            )
            messages.success(request, f'Department "{department}" updated.')
            return redirect('academics:department_list')
    else:
        form = DepartmentForm(instance=department)
    return render(
        request,
        'academics/department_form.html',
        {
            'form': form,
            'department': department,
            'page_title': f'Edit Department: {department.code}',
            'submit_label': 'Save Changes',
        },
    )


@role_required(RoleAssignment.Role.MAIN_ADMIN)
@require_POST
def department_toggle_status_view(request, pk):
    department = get_object_or_404(Department, pk=pk)
    department.is_active = not department.is_active
    department.save()
    log_security_event(
        actor=request.user,
        action='DEPARTMENT_STATUS_TOGGLED',
        target_model='Department',
        target_id=department.pk,
        details={'code': department.code, 'is_active': department.is_active},
        request=request,
    )
    state_label = 'activated' if department.is_active else 'deactivated'
    messages.info(request, f'Department "{department.code}" has been {state_label}.')
    return redirect('academics:department_list')
