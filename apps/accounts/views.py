import csv
from datetime import timedelta
from typing import cast
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView
from django.contrib.auth.views import LogoutView
from django.contrib.auth.views import PasswordChangeView
from django.contrib.sessions.models import Session
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.properties.models import Property

from .forms import (
    ApprovalDecisionForm,
    ApprovalRequestForm,
    AccessPolicyForm,
    DepartmentForm,
    EmployeeCreateForm,
    EmployeeDocumentForm,
    EmployeeEditForm,
    JobPositionForm,
    LoginForm,
    RoleForm,
)
from .models import (
    ApprovalRequest,
    AccessPolicy,
    AuditLog,
    Department,
    Employee,
    EmployeeDocument,
    EmployeeInvitation,
    JobPosition,
    LoginAttempt,
    Permission,
    PropertyAccess,
    Role,
    User,
    UserSession,
)
from .services import (
    assign_roles,
    authorized_property_ids,
    employee_scope_queryset,
    record_audit,
    require_permission,
    terminate_session,
)


def csrf_failure(request, reason=''):
    if request.path == '/accounts/login/':
        response = redirect('login')
        response.delete_cookie('csrftoken')
        query = {'csrf_expired': '1'}
        if request.POST.get('next'):
            query['next'] = request.POST['next']
        response['Location'] = f"{response['Location']}?{urlencode(query)}"
        return response
    from django.views.csrf import csrf_failure as default_csrf_failure
    return default_csrf_failure(request, reason)


def _client_ip(request):
    forwarded = request.META.get('HTTP_X_FORWARDED_FOR')
    return forwarded.split(',')[0].strip() if forwarded else request.META.get('REMOTE_ADDR')


def _paginate(request, queryset, per_page=20):
    return Paginator(queryset, per_page).get_page(request.GET.get('page'))


def _employee_id():
    while True:
        latest = Employee.objects.order_by('-pk').values_list('pk', flat=True).first() or 0
        candidate = f'EMP-{latest + 1:06d}'
        if not Employee.objects.filter(employee_id=candidate).exists():
            return candidate


class CustomLoginView(LoginView):
    template_name = 'accounts/login.html'
    authentication_form = LoginForm

    def form_invalid(self, form):
        username = form.data.get('username', '')
        user = User.objects.filter(username__iexact=username).first()
        if user:
            user.failed_login_attempts += 1
            if user.failed_login_attempts >= 5:
                user.account_status = 'locked'
                user.locked_until = timezone.now() + timedelta(minutes=15)
            user.save(update_fields=['failed_login_attempts', 'account_status', 'locked_until'])
        LoginAttempt.objects.create(
            username=username,
            user=user,
            successful=False,
            ip_address=_client_ip(self.request),
            user_agent=self.request.META.get('HTTP_USER_AGENT', ''),
        )
        if user:
            record_audit(
                user,
                'Failed login attempt',
                'security',
                request=self.request,
                notes=f'Attempt {user.failed_login_attempts}',
            )
        return super().form_invalid(form)

    def form_valid(self, form):
        user = form.get_user()
        if user.is_account_locked:
            form.add_error(None, 'This account is suspended or locked.')
            return self.form_invalid(form)
        user.failed_login_attempts = 0
        user.locked_until = None
        user.save(update_fields=['failed_login_attempts', 'locked_until'])
        LoginAttempt.objects.create(
            username=user.username,
            user=user,
            successful=True,
            ip_address=_client_ip(self.request),
            user_agent=self.request.META.get('HTTP_USER_AGENT', ''),
        )
        record_audit(user, 'Successful login', 'security', request=self.request)
        response = super().form_valid(form)
        UserSession.objects.update_or_create(
            session_key=self.request.session.session_key,
            defaults={
                'user': user,
                'ip_address': _client_ip(self.request),
                'user_agent': self.request.META.get('HTTP_USER_AGENT', ''),
                'expires_at': timezone.now() + timedelta(seconds=28800),
            },
        )
        return response


class CustomLogoutView(LogoutView):
    def dispatch(self, request, *args, **kwargs):
        session_key = request.session.session_key
        user = request.user if request.user.is_authenticated else None
        response = super().dispatch(request, *args, **kwargs)
        if session_key:
            UserSession.objects.filter(session_key=session_key).update(
                terminated_at=timezone.now()
            )
        if user:
            record_audit(user, 'Logout', 'security', request=request)
        return response


class CustomPasswordChangeView(PasswordChangeView):
    template_name = 'accounts/password_change.html'

    def form_valid(self, form):
        response = super().form_valid(form)
        user = cast(User, self.request.user)
        user.must_change_password = False
        user.save(update_fields=['must_change_password'])
        record_audit(
            user,
            'Password changed',
            'security',
            request=self.request,
        )
        return response


@login_required
def employee_dashboard(request):
    require_permission(request.user, 'employees.view')
    employees = employee_scope_queryset(request.user)
    property_ids = authorized_property_ids(request.user)
    context = {
        'total': employees.count(),
        'active': employees.filter(employment_status='active').count(),
        'inactive': employees.filter(employment_status='inactive').count(),
        'suspended': employees.filter(user__account_status='suspended').count(),
        'pending': employees.filter(user__account_status='pending').count(),
        'departments': Department.objects.filter(
            property_id__in=property_ids,
            is_active=True,
        ).annotate(employee_count=Count('employees')).order_by('name'),
        'roles': Role.objects.filter(
            Q(property_id__in=property_ids) | Q(property__isnull=True),
            is_active=True,
        ).annotate(employee_count=Count('users')).order_by('name'),
        'recent': employees.select_related(
            'user', 'department', 'position'
        ).order_by('-created_at')[:8],
    }
    return render(request, 'accounts/dashboard.html', context)


@login_required
def employee_list(request):
    require_permission(request.user, 'employees.view')
    queryset = employee_scope_queryset(
        request.user,
        Employee.objects.select_related(
            'user', 'department', 'position', 'property'
        ),
    )
    query = request.GET.get('q', '').strip()
    if query:
        queryset = queryset.filter(
            Q(employee_id__icontains=query)
            | Q(user__first_name__icontains=query)
            | Q(user__last_name__icontains=query)
            | Q(user__email__icontains=query)
        )
    if request.GET.get('department'):
        queryset = queryset.filter(department_id=request.GET['department'])
    if request.GET.get('status'):
        queryset = queryset.filter(employment_status=request.GET['status'])
    if request.GET.get('account_status'):
        queryset = queryset.filter(user__account_status=request.GET['account_status'])
    return render(
        request,
        'accounts/employees.html',
        {
            'employees': _paginate(request, queryset.order_by('user__first_name')),
            'departments': Department.objects.filter(
                property_id__in=authorized_property_ids(request.user)
            ),
            'filters': request.GET,
            'employment_statuses': Employee.EMPLOYMENT_STATUS,
            'account_statuses': User.ACCOUNT_STATUS,
            'can_manage': request.user.has_permission_code('employees.create'),
        },
    )


@login_required
@transaction.atomic
def employee_create(request):
    require_permission(request.user, 'employees.create')
    form = EmployeeCreateForm(request.POST or None, request.FILES or None)
    if request.method == 'POST' and form.is_valid():
        data = form.cleaned_data
        if data['property'].pk not in authorized_property_ids(request.user):
            raise PermissionDenied
        user = User.objects.create(
            username=data['username'],
            first_name=data['first_name'],
            last_name=data['last_name'],
            email=data['email'],
            phone=data['phone'],
            account_status='pending',
            must_change_password=True,
        )
        user.set_unusable_password()
        user.save(update_fields=['password'])
        employee = Employee.objects.create(
            user=user,
            employee_id=_employee_id(),
            middle_name=data['middle_name'],
            alternative_phone=data['alternative_phone'],
            address=data['address'],
            photograph=data['photograph'],
            gender=data['gender'],
            date_of_birth=data['date_of_birth'],
            emergency_contact_name=data['emergency_contact_name'],
            emergency_contact_phone=data['emergency_contact_phone'],
            emergency_contact_relationship=data['emergency_contact_relationship'],
            department=data['department'],
            position=data['position'],
            reporting_manager=data['reporting_manager'],
            property=data['property'],
            employment_type=data['employment_type'],
            start_date=data['start_date'],
            end_date=data['end_date'],
            employment_status=data['employment_status'],
            work_location=data['work_location'],
            created_by=request.user,
        )
        PropertyAccess.objects.create(employee=employee, property=data['property'])
        assign_roles(request.user, employee, data['roles'], request=request)
        invitation = EmployeeInvitation.objects.create(
            employee=employee,
            created_by=request.user,
            expires_at=timezone.now() + timedelta(days=3),
        )
        record_audit(
            request.user,
            'Employee created',
            'employees',
            affected_model='Employee',
            affected_id=employee.pk,
            new={'employee_id': employee.employee_id, 'status': employee.employment_status},
            request=request,
        )
        messages.success(
            request,
            f'Employee created. Secure invitation link: {request.build_absolute_uri("/accounts/invitations/" + str(invitation.token) + "/")}',
        )
        return redirect('employee_detail', pk=employee.pk)
    return render(request, 'accounts/employee_form.html', {'form': form, 'title': 'Add employee'})


@login_required
def employee_detail(request, pk):
    require_permission(request.user, 'employees.view')
    employee = get_object_or_404(
        employee_scope_queryset(
            request.user,
            Employee.objects.select_related(
                'user', 'department', 'position', 'property', 'reporting_manager__user'
            ).prefetch_related('documents', 'property_access__property'),
        ),
        pk=pk,
    )
    return render(
        request,
        'accounts/employee_detail.html',
        {
            'employee': employee,
            'roles': employee.user.custom_roles.all(),  # type: ignore[attr-defined]
            'can_edit': request.user.has_permission_code('employees.edit'),
            'can_deactivate': request.user.has_permission_code('employees.deactivate'),
            'can_assign_roles': request.user.has_permission_code('employees.assign_roles'),
            'document_form': EmployeeDocumentForm(),
        },
    )


@login_required
@require_POST
def employee_document_create(request, pk):
    require_permission(request.user, 'employees.edit')
    employee = get_object_or_404(employee_scope_queryset(request.user), pk=pk)
    form = EmployeeDocumentForm(request.POST, request.FILES)
    if not form.is_valid():
        messages.error(request, 'Complete the employee document details.')
        return redirect('employee_detail', pk=employee.pk)
    document = form.save(commit=False)
    document.employee = employee
    document.uploaded_by = request.user
    document.save()
    record_audit(
        request.user,
        'Employee document uploaded',
        'employees',
        affected_model='EmployeeDocument',
        affected_id=document.pk,
        request=request,
    )
    messages.success(request, 'Employee document uploaded.')
    return redirect('employee_detail', pk=employee.pk)


@login_required
@transaction.atomic
def employee_update(request, pk):
    require_permission(request.user, 'employees.edit')
    employee = get_object_or_404(
        employee_scope_queryset(request.user),
        pk=pk,
    )
    previous = {
        'department_id': employee.department_id,
        'position_id': employee.position_id,
        'status': employee.employment_status,
    }
    form = EmployeeEditForm(request.POST or None, request.FILES or None, instance=employee)
    if request.method == 'POST' and form.is_valid():
        if form.cleaned_data['property'].pk not in authorized_property_ids(request.user):
            raise PermissionDenied
        employee = form.save()
        record_audit(
            request.user,
            'Employee updated',
            'employees',
            affected_model='Employee',
            affected_id=employee.pk,
            previous=previous,
            new={
                'department_id': employee.department_id,
                'position_id': employee.position_id,
                'status': employee.employment_status,
            },
            request=request,
        )
        messages.success(request, 'Employee profile updated.')
        return redirect('employee_detail', pk=employee.pk)
    return render(
        request,
        'accounts/employee_form.html',
        {'form': form, 'title': f'Edit {employee.user.get_full_name()}', 'employee': employee},
    )


@login_required
@require_POST
def employee_toggle(request, pk):
    require_permission(request.user, 'employees.deactivate')
    employee = get_object_or_404(employee_scope_queryset(request.user), pk=pk)
    old_status = employee.employment_status
    employee.employment_status = 'inactive' if old_status != 'inactive' else 'active'
    employee.save(update_fields=['employment_status'])
    record_audit(
        request.user,
        'Employee status changed',
        'employees',
        affected_model='Employee',
        affected_id=employee.pk,
        previous={'employment_status': old_status},
        new={'employment_status': employee.employment_status},
        request=request,
    )
    messages.success(request, 'Employee status updated.')
    return redirect('employee_detail', pk=employee.pk)


@login_required
@require_POST
def employee_account_status(request, pk, status):
    require_permission(request.user, 'employees.deactivate')
    if status not in ('active', 'suspended'):
        raise PermissionDenied
    employee = get_object_or_404(employee_scope_queryset(request.user), pk=pk)
    old_status = employee.user.account_status
    employee.user.account_status = status
    employee.user.is_active = status == 'active'
    employee.user.save(update_fields=['account_status', 'is_active'])
    if status == 'suspended':
        UserSession.objects.filter(user=employee.user, terminated_at__isnull=True).update(
            terminated_at=timezone.now()
        )
        Session.objects.filter(session_key__in=employee.user.sessions.values_list(
            'session_key', flat=True
        )).delete()
    record_audit(
        request.user,
        'Account status changed',
        'security',
        affected_model='Employee',
        affected_id=employee.pk,
        previous={'account_status': old_status},
        new={'account_status': status},
        request=request,
    )
    messages.success(request, f'Account {status}.')
    return redirect('employee_detail', pk=employee.pk)


@login_required
def employee_export(request):
    require_permission(request.user, 'employees.view')
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = 'attachment; filename="employees.csv"'
    writer = csv.writer(response)
    writer.writerow(['Employee ID', 'Name', 'Email', 'Department', 'Position', 'Status', 'Account Status'])
    for employee in employee_scope_queryset(
        request.user,
        Employee.objects.select_related('user', 'department', 'position'),
    ):
        writer.writerow([
            employee.employee_id,
            employee.user.get_full_name(),
            employee.user.email,
            employee.department.name,
            employee.position.name,
            employee.employment_status,
            employee.user.account_status,
        ])
    return response


@login_required
def departments(request):
    require_permission(request.user, 'employees.manage_departments')
    queryset = Department.objects.filter(
        property_id__in=authorized_property_ids(request.user)
    ).select_related('property', 'manager__user').annotate(
        employee_count=Count('employees')
    ).order_by('property__name', 'name')
    return render(
        request,
        'accounts/departments.html',
        {'departments': _paginate(request, queryset), 'properties': Property.objects.filter(pk__in=authorized_property_ids(request.user))},
    )


@login_required
def department_create(request):
    require_permission(request.user, 'employees.manage_departments')
    form = DepartmentForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        if form.cleaned_data['property'].pk not in authorized_property_ids(request.user):
            raise PermissionDenied
        department = form.save()
        record_audit(
            request.user,
            'Department created',
            'employees',
            affected_model='Department',
            affected_id=department.pk,
            request=request,
        )
        messages.success(request, 'Department created.')
        return redirect('departments')
    return render(request, 'accounts/organization_form.html', {'form': form, 'title': 'Create department'})


@login_required
def department_update(request, pk):
    require_permission(request.user, 'employees.manage_departments')
    department = get_object_or_404(
        Department.objects.filter(property_id__in=authorized_property_ids(request.user)),
        pk=pk,
    )
    form = DepartmentForm(request.POST or None, instance=department)
    if request.method == 'POST' and form.is_valid():
        if form.cleaned_data['property'].pk not in authorized_property_ids(request.user):
            raise PermissionDenied
        form.save()
        record_audit(
            request.user,
            'Department updated',
            'employees',
            affected_model='Department',
            affected_id=department.pk,
            request=request,
        )
        messages.success(request, 'Department updated.')
        return redirect('departments')
    return render(request, 'accounts/organization_form.html', {'form': form, 'title': 'Edit department'})


@login_required
def positions(request):
    require_permission(request.user, 'employees.manage_positions')
    queryset = JobPosition.objects.filter(
        department__property_id__in=authorized_property_ids(request.user)
    ).select_related('department__property')
    return render(request, 'accounts/positions.html', {'positions': _paginate(request, queryset)})


@login_required
def position_create(request):
    require_permission(request.user, 'employees.manage_positions')
    form = JobPositionForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        if form.cleaned_data['department'].property_id not in authorized_property_ids(request.user):
            raise PermissionDenied
        position = form.save()
        record_audit(
            request.user,
            'Job position created',
            'employees',
            affected_model='JobPosition',
            affected_id=position.pk,
            request=request,
        )
        messages.success(request, 'Job position created.')
        return redirect('positions')
    return render(request, 'accounts/organization_form.html', {'form': form, 'title': 'Create job position'})


@login_required
def reporting_structure(request):
    require_permission(request.user, 'employees.view')
    employees = employee_scope_queryset(
        request.user,
        Employee.objects.select_related(
            'user', 'department', 'position', 'reporting_manager__user'
        ),
    ).filter(reporting_manager__isnull=False)
    return render(
        request,
        'accounts/reporting_structure.html',
        {'employees': employees},
    )


@login_required
def role_list(request):
    require_permission(request.user, 'system.manage_roles')
    roles = Role.objects.filter(
        Q(property_id__in=authorized_property_ids(request.user)) | Q(property__isnull=True)
    ).annotate(employee_count=Count('users')).select_related('property').order_by('name')
    return render(request, 'accounts/roles.html', {'roles': _paginate(request, roles)})


@login_required
def role_create(request):
    require_permission(request.user, 'system.manage_roles')
    form = RoleForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        role = form.save(commit=False)
        if role.property_id and role.property_id not in authorized_property_ids(request.user):
            raise PermissionDenied
        if role.property_id is None and not request.user.is_superuser:
            raise PermissionDenied
        role.created_by = request.user
        role.save()
        form.save_m2m()
        record_audit(
            request.user,
            'Role created',
            'employees',
            affected_model='Role',
            affected_id=role.pk,
            new={'role': role.code},
            request=request,
        )
        messages.success(request, 'Role created.')
        return redirect('role_list')
    permission_groups = {}
    for permission in Permission.objects.all().order_by('module', 'name'):
        permission_groups.setdefault(permission.get_module_display(), []).append(permission)
    return render(
        request,
        'accounts/role_form.html',
        {'form': form, 'title': 'Create role', 'permission_groups': permission_groups},
    )


@login_required
def role_update(request, pk):
    require_permission(request.user, 'system.manage_roles')
    role = get_object_or_404(Role, pk=pk)
    if role.property_id and role.property_id not in authorized_property_ids(request.user):
        raise PermissionDenied
    previous = list(role.permissions.values_list('code', flat=True))
    form = RoleForm(request.POST or None, instance=role)
    if request.method == 'POST' and form.is_valid():
        if form.cleaned_data['property'] and form.cleaned_data['property'].pk not in authorized_property_ids(request.user):
            raise PermissionDenied
        if form.cleaned_data['property'] is None and not request.user.is_superuser:
            raise PermissionDenied
        role = form.save()
        record_audit(
            request.user,
            'Role permissions changed',
            'employees',
            affected_model='Role',
            affected_id=role.pk,
            previous={'permissions': previous},
            new={'permissions': list(role.permissions.values_list('code', flat=True))},
            request=request,
        )
        messages.success(request, 'Role updated.')
        return redirect('role_list')
    permission_groups = {}
    for permission in Permission.objects.all().order_by('module', 'name'):
        permission_groups.setdefault(permission.get_module_display(), []).append(permission)
    return render(
        request,
        'accounts/role_form.html',
        {'form': form, 'title': f'Edit {role.name}', 'role': role, 'permission_groups': permission_groups},
    )


@login_required
@require_POST
def role_duplicate(request, pk):
    require_permission(request.user, 'system.manage_roles')
    original = get_object_or_404(Role, pk=pk)
    role = Role.objects.create(
        property=original.property,
        name=f'{original.name} Copy',
        code=f'{original.code}-copy-{Role.objects.count() + 1}',
        description=original.description,
        scope=original.scope,
        is_active=False,
        is_template=False,
        created_by=request.user,
    )
    role.permissions.set(original.permissions.all())
    record_audit(
        request.user,
        'Role duplicated',
        'employees',
        affected_model='Role',
        affected_id=role.pk,
        request=request,
    )
    messages.success(request, 'Role duplicated.')
    return redirect('role_update', pk=role.pk)


@login_required
@require_POST
def role_toggle(request, pk):
    require_permission(request.user, 'system.manage_roles')
    role = get_object_or_404(Role, pk=pk)
    role.is_active = not role.is_active
    role.save(update_fields=['is_active'])
    record_audit(
        request.user,
        'Role status changed',
        'employees',
        affected_model='Role',
        affected_id=role.pk,
        new={'is_active': role.is_active},
        request=request,
    )
    messages.success(request, 'Role status updated.')
    return redirect('role_list')


@login_required
def permissions_list(request):
    require_permission(request.user, 'system.manage_roles')
    permissions = Permission.objects.all().order_by('module', 'name')
    grouped = {}
    for permission in permissions:
        grouped.setdefault(permission.get_module_display(), []).append(permission)
    return render(request, 'accounts/permissions.html', {'permission_groups': grouped})


@login_required
def role_assignments(request):
    require_permission(request.user, 'employees.assign_roles')
    employees = employee_scope_queryset(
        request.user,
        Employee.objects.select_related('user', 'department', 'property'),
    )
    if request.method == 'POST':
        employee = get_object_or_404(employees, pk=request.POST.get('employee'))
        roles = Role.objects.filter(
            pk__in=request.POST.getlist('roles')
        ).filter(
            Q(property_id__in=authorized_property_ids(request.user)) | Q(property__isnull=True)
        )
        assign_roles(request.user, employee, roles, request=request)
        messages.success(request, 'Roles updated.')
        return redirect('role_assignments')
    return render(
        request,
        'accounts/role_assignments.html',
        {
            'employees': _paginate(request, employees),
            'roles': Role.objects.filter(is_active=True),
        },
    )


@login_required
def security_dashboard(request):
    require_permission(request.user, 'system.manage_users')
    return render(
        request,
        'accounts/security.html',
        {
            'login_history': LoginAttempt.objects.select_related('user')[:100],
            'sessions': UserSession.objects.select_related('user').filter(
                terminated_at__isnull=True,
                expires_at__gt=timezone.now(),
            )[:100],
            'failed_attempts': LoginAttempt.objects.filter(successful=False)[:100],
        },
    )


@login_required
def access_policies(request):
    require_permission(request.user, 'system.manage_roles')
    policies = AccessPolicy.objects.filter(
        property_id__in=authorized_property_ids(request.user)
    ).select_related('property', 'role').order_by('property__name', 'name')
    form = AccessPolicyForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        policy = form.save(commit=False)
        if policy.property_id not in authorized_property_ids(request.user):
            raise PermissionDenied
        policy.save()
        form.save_m2m()
        record_audit(
            request.user,
            'Access policy created',
            'employees',
            affected_model='AccessPolicy',
            affected_id=policy.pk,
            request=request,
        )
        messages.success(request, 'Access policy created.')
        return redirect('access_policies')
    return render(
        request,
        'accounts/access_policies.html',
        {'policies': policies, 'form': form},
    )


@login_required
@require_POST
def terminate_user_session(request, pk):
    require_permission(request.user, 'system.manage_users')
    user_session = get_object_or_404(UserSession, pk=pk)
    terminate_session(user_session, request.user, request=request)
    messages.success(request, 'Session terminated.')
    return redirect('security_dashboard')


@login_required
def audit_logs(request):
    require_permission(request.user, 'reports.audit')
    queryset = AuditLog.objects.select_related('actor')
    if request.GET.get('module'):
        queryset = queryset.filter(module=request.GET['module'])
    if request.GET.get('q'):
        queryset = queryset.filter(
            Q(action__icontains=request.GET['q'])
            | Q(notes__icontains=request.GET['q'])
        )
    return render(
        request,
        'accounts/audit.html',
        {'logs': _paginate(request, queryset, 50), 'modules': AuditLog.objects.values_list('module', flat=True).distinct()},
    )


@login_required
def approvals(request):
    require_permission(request.user, 'system.manage_users')
    pending = ApprovalRequest.objects.filter(status='pending').select_related(
        'requester', 'property'
    )
    form = ApprovalRequestForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        approval = form.save(commit=False)
        approval.requester = request.user
        approval.save()
        record_audit(
            request.user,
            'Approval requested',
            'employees',
            affected_model='ApprovalRequest',
            affected_id=approval.pk,
            request=request,
        )
        messages.success(request, 'Approval request submitted.')
        return redirect('approvals')
    return render(
        request,
        'accounts/approvals.html',
        {'requests': pending, 'form': form},
    )


@login_required
@require_POST
def approval_decision(request, pk):
    require_permission(request.user, 'system.manage_users')
    approval = get_object_or_404(ApprovalRequest.objects.select_for_update(), pk=pk)
    if approval.requester_id == request.user.pk:
        raise PermissionDenied
    form = ApprovalDecisionForm(request.POST)
    if not form.is_valid():
        messages.error(request, 'Enter a valid decision.')
        return redirect('approvals')
    approval.status = form.cleaned_data['decision']
    approval.approver = request.user
    approval.decision_notes = form.cleaned_data['decision_notes']
    approval.decided_at = timezone.now()
    approval.save(update_fields=['status', 'approver', 'decision_notes', 'decided_at'])
    record_audit(
        request.user,
        'Approval decision recorded',
        'employees',
        affected_model='ApprovalRequest',
        affected_id=approval.pk,
        new={'status': approval.status},
        request=request,
    )
    messages.success(request, 'Approval decision recorded.')
    return redirect('approvals')


def invitation_accept(request, token):
    invitation = get_object_or_404(EmployeeInvitation, token=token)
    if not invitation.is_valid:
        return render(request, 'accounts/invitation_invalid.html', status=410)
    if request.method == 'POST':
        password = request.POST.get('password', '')
        confirmation = request.POST.get('confirmation', '')
        if password != confirmation or len(password) < 8:
            messages.error(request, 'Enter matching passwords of at least 8 characters.')
        else:
            invitation.employee.user.set_password(password)
            invitation.employee.user.account_status = 'active'
            invitation.employee.user.is_active = True
            invitation.employee.user.must_change_password = False
            invitation.employee.user.save(
                update_fields=['password', 'account_status', 'is_active', 'must_change_password']
            )
            invitation.accepted_at = timezone.now()
            invitation.save(update_fields=['accepted_at'])
            record_audit(
                invitation.employee.user,
                'Invitation accepted',
                'security',
                affected_model='Employee',
                affected_id=invitation.employee_id,
            )
            login(request, invitation.employee.user)
            return redirect('dashboard')
    return render(request, 'accounts/invitation_accept.html', {'invitation': invitation})
