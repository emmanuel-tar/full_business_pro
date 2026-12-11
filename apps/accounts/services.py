from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .models import AuditLog, Employee, PropertyAccess, Role


def record_audit(actor, action, module, *, affected_model='', affected_id=None,
                 previous=None, new=None, request=None, notes=''):
    ip_address = None
    if request is not None:
        forwarded = request.META.get('HTTP_X_FORWARDED_FOR')
        ip_address = forwarded.split(',')[0].strip() if forwarded else request.META.get('REMOTE_ADDR')
    AuditLog.objects.create(
        actor=actor,
        action=action,
        module=module,
        affected_model=affected_model,
        affected_id=affected_id,
        previous_values=previous or {},
        new_values=new or {},
        ip_address=ip_address,
        notes=notes,
    )


def require_permission(user, code):
    if not user.is_authenticated or not user.has_permission_code(code):
        raise PermissionDenied


def authorized_property_ids(user):
    if user.is_superuser:
        from apps.properties.models import Property
        return Property.objects.values_list('pk', flat=True)
    if user.has_permission_code('system.manage_users'):
        from apps.properties.models import Property
        return Property.objects.values_list('pk', flat=True)
    if hasattr(user, 'employee_profile'):
        return PropertyAccess.objects.filter(
            employee=user.employee_profile,
            is_active=True,
        ).values_list('property_id', flat=True)
    return []


def employee_scope_queryset(user, queryset=None):
    queryset = queryset if queryset is not None else Employee.objects.all()
    if user.is_superuser or user.has_permission_code('system.manage_users'):
        return queryset
    property_ids = authorized_property_ids(user)
    if not hasattr(user, 'employee_profile'):
        return queryset.none()
    employee = user.employee_profile
    scopes = set(
        user.custom_roles.filter(is_active=True).values_list('scope', flat=True)
    )
    conditions = Q(pk__in=[])
    if 'all_properties' in scopes:
        conditions |= Q(property_id__in=property_ids)
    if 'property' in scopes:
        conditions |= Q(property_id__in=property_ids)
    if 'department' in scopes:
        conditions |= Q(department_id=employee.department_id)
    if 'own' in scopes:
        conditions |= Q(pk=employee.pk)
    return queryset.filter(conditions).distinct()


@transaction.atomic
def assign_roles(actor, employee, roles, *, request=None):
    previous = list(employee.user.custom_roles.values_list('code', flat=True))
    employee.user.custom_roles.set(roles)
    record_audit(
        actor,
        'Role assignment changed',
        'employees',
        affected_model='Employee',
        affected_id=employee.pk,
        previous={'roles': previous},
        new={'roles': list(employee.user.custom_roles.values_list('code', flat=True))},
        request=request,
    )


def can_manage_role(user, role):
    if user.is_superuser or user.has_permission_code('system.manage_roles'):
        if role.property_id is None:
            return user.is_superuser or user.has_permission_code('system.manage_roles')
        return role.property_id in authorized_property_ids(user)
    return False


def terminate_session(user_session, actor, request=None):
    if user_session.terminated_at:
        return
    user_session.terminated_at = timezone.now()
    user_session.save(update_fields=['terminated_at'])
    from django.contrib.sessions.models import Session
    Session.objects.filter(session_key=user_session.session_key).delete()
    record_audit(
        actor,
        'Session terminated',
        'security',
        affected_model='UserSession',
        affected_id=user_session.pk,
        request=request,
    )
