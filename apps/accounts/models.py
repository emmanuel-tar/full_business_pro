import uuid

from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils import timezone


class User(AbstractUser):
    ROLE_CHOICES = [
        ('super_admin', 'Super Administrator'),
        ('manager', 'Hotel Manager'),
        ('front_desk_manager', 'Front Desk Manager'),
        ('receptionist', 'Receptionist'),
        ('accountant', 'Accountant'),
        ('housekeeping', 'Housekeeping'),
        ('housekeeping_supervisor', 'Housekeeping Supervisor'),
        ('maintenance', 'Maintenance'),
        ('staff', 'Staff'),
    ]
    ACCOUNT_STATUS = [
        ('pending', 'Pending activation'),
        ('active', 'Active'),
        ('suspended', 'Suspended'),
        ('locked', 'Locked'),
    ]

    role = models.CharField(max_length=30, choices=ROLE_CHOICES, default='staff')
    phone = models.CharField(max_length=30, blank=True)
    department = models.CharField(max_length=80, blank=True)
    account_status = models.CharField(
        max_length=20, choices=ACCOUNT_STATUS, default='active'
    )
    failed_login_attempts = models.PositiveSmallIntegerField(default=0)
    locked_until = models.DateTimeField(null=True, blank=True)
    must_change_password = models.BooleanField(default=False)
    two_factor_enabled = models.BooleanField(default=False)
    two_factor_secret = models.CharField(max_length=64, blank=True)

    @property
    def can_manage(self):
        return self.is_superuser or self.role in ('super_admin', 'manager')

    @property
    def is_account_locked(self):
        return self.account_status in ('suspended', 'locked') or (
            self.locked_until and self.locked_until > timezone.now()
        )

    def has_permission_code(self, code):
        if self.is_superuser or self.role in ('super_admin', 'manager'):
            return True
        return self.custom_roles.filter(
            is_active=True,
            permissions__code=code,
        ).exists()


class Department(models.Model):
    property = models.ForeignKey(
        'properties.Property',
        on_delete=models.PROTECT,
        related_name='departments',
    )
    name = models.CharField(max_length=100)
    code = models.CharField(max_length=20)
    description = models.TextField(blank=True)
    manager = models.ForeignKey(
        'accounts.Employee',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='managed_departments',
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['property', 'name']
        constraints = [
            models.UniqueConstraint(
                fields=['property', 'code'],
                name='unique_department_code_per_property',
            ),
            models.UniqueConstraint(
                fields=['property', 'name'],
                name='unique_department_name_per_property',
            ),
        ]

    def __str__(self):
        return f'{self.name} ({self.code})'


class JobPosition(models.Model):
    department = models.ForeignKey(
        Department,
        on_delete=models.PROTECT,
        related_name='positions',
    )
    name = models.CharField(max_length=100)
    code = models.CharField(max_length=20)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['department', 'name']
        constraints = [
            models.UniqueConstraint(
                fields=['department', 'code'],
                name='unique_position_code_per_department',
            ),
            models.UniqueConstraint(
                fields=['department', 'name'],
                name='unique_position_name_per_department',
            ),
        ]

    def __str__(self):
        return f'{self.name} ({self.code})'


class Employee(models.Model):
    EMPLOYMENT_TYPES = [
        ('full_time', 'Full-time'),
        ('part_time', 'Part-time'),
        ('contract', 'Contract'),
        ('temporary', 'Temporary'),
        ('casual', 'Casual'),
    ]
    EMPLOYMENT_STATUS = [
        ('active', 'Active'),
        ('inactive', 'Inactive'),
        ('on_leave', 'On leave'),
        ('terminated', 'Terminated'),
    ]
    GENDER = [
        ('female', 'Female'),
        ('male', 'Male'),
        ('other', 'Other'),
        ('prefer_not_to_say', 'Prefer not to say'),
    ]

    user = models.OneToOneField(
        User,
        on_delete=models.PROTECT,
        related_name='employee_profile',
    )
    employee_id = models.CharField(max_length=30, unique=True)
    middle_name = models.CharField(max_length=80, blank=True)
    alternative_phone = models.CharField(max_length=30, blank=True)
    address = models.TextField(blank=True)
    photograph = models.ImageField(upload_to='employees/', blank=True)
    gender = models.CharField(max_length=20, choices=GENDER, blank=True)
    date_of_birth = models.DateField(null=True, blank=True)
    emergency_contact_name = models.CharField(max_length=100, blank=True)
    emergency_contact_phone = models.CharField(max_length=30, blank=True)
    emergency_contact_relationship = models.CharField(max_length=80, blank=True)
    department = models.ForeignKey(
        Department,
        on_delete=models.PROTECT,
        related_name='employees',
    )
    position = models.ForeignKey(
        JobPosition,
        on_delete=models.PROTECT,
        related_name='employees',
    )
    reporting_manager = models.ForeignKey(
        'self',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='direct_reports',
    )
    property = models.ForeignKey(
        'properties.Property',
        on_delete=models.PROTECT,
        related_name='employees',
    )
    employment_type = models.CharField(
        max_length=20, choices=EMPLOYMENT_TYPES, default='full_time'
    )
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    employment_status = models.CharField(
        max_length=20, choices=EMPLOYMENT_STATUS, default='active'
    )
    work_location = models.CharField(max_length=120, blank=True)
    created_by = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        related_name='created_employee_profiles',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['user__first_name', 'user__last_name']
        indexes = [
            models.Index(fields=['property', 'department'], name='employee_property_dept_idx'),
            models.Index(fields=['employment_status'], name='employee_status_idx'),
        ]

    def __str__(self):
        return f'{self.employee_id} - {self.user.get_full_name() or self.user.username}'


class EmployeeDocument(models.Model):
    DOCUMENT_TYPES = [
        ('identity', 'Identity document'),
        ('contract', 'Employment contract'),
        ('qualification', 'Qualification'),
        ('certificate', 'Certificate'),
        ('other', 'Other'),
    ]
    employee = models.ForeignKey(
        Employee, on_delete=models.CASCADE, related_name='documents'
    )
    document_type = models.CharField(max_length=20, choices=DOCUMENT_TYPES)
    title = models.CharField(max_length=120)
    file = models.FileField(upload_to='employee-documents/')
    expiry_date = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True)
    uploaded_by = models.ForeignKey(
        User, on_delete=models.PROTECT, related_name='uploaded_employee_documents'
    )
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-uploaded_at']


class Permission(models.Model):
    MODULES = [
        ('rooms', 'Room management'),
        ('room_rack', 'Room rack'),
        ('reservations', 'Reservations'),
        ('front_desk', 'Front desk'),
        ('housekeeping', 'Housekeeping'),
        ('finance', 'Finance'),
        ('inventory', 'Inventory'),
        ('employees', 'Employee management'),
        ('reports', 'Reports'),
        ('system', 'System configuration'),
    ]
    module = models.CharField(max_length=30, choices=MODULES)
    code = models.CharField(max_length=80, unique=True)
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True)

    class Meta:
        ordering = ['module', 'name']

    def __str__(self):
        return self.name


class Role(models.Model):
    SCOPE_CHOICES = [
        ('own', 'Own records'),
        ('department', 'Department records'),
        ('property', 'Assigned property records'),
        ('all_properties', 'All authorized properties'),
    ]
    property = models.ForeignKey(
        'properties.Property',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='roles',
    )
    name = models.CharField(max_length=100)
    code = models.CharField(max_length=40)
    description = models.TextField(blank=True)
    scope = models.CharField(max_length=20, choices=SCOPE_CHOICES, default='property')
    permissions = models.ManyToManyField(Permission, blank=True, related_name='roles')
    is_active = models.BooleanField(default=True)
    is_template = models.BooleanField(default=False)
    created_by = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        related_name='created_roles',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['property', 'code'],
                name='unique_role_code_per_property',
            )
        ]
        ordering = ['name']

    def __str__(self):
        return self.name


User.add_to_class(
    'custom_roles',
    models.ManyToManyField(Role, blank=True, related_name='users'),
)


class PropertyAccess(models.Model):
    employee = models.ForeignKey(
        Employee, on_delete=models.CASCADE, related_name='property_access'
    )
    property = models.ForeignKey(
        'properties.Property',
        on_delete=models.CASCADE,
        related_name='employee_access',
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['employee', 'property'],
                name='unique_employee_property_access',
            )
        ]


class AccessPolicy(models.Model):
    name = models.CharField(max_length=100)
    property = models.ForeignKey(
        'properties.Property',
        on_delete=models.PROTECT,
        related_name='access_policies',
    )
    role = models.ForeignKey(
        Role,
        on_delete=models.CASCADE,
        related_name='access_policies',
    )
    scope = models.CharField(
        max_length=20,
        choices=Role.SCOPE_CHOICES,
        default='property',
    )
    allowed_departments = models.ManyToManyField(
        Department, blank=True, related_name='access_policies'
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['property', 'name']


class LoginAttempt(models.Model):
    username = models.CharField(max_length=150)
    user = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='login_attempts',
    )
    successful = models.BooleanField(default=False)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']


class UserSession(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='sessions')
    session_key = models.CharField(max_length=40, unique=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    last_seen = models.DateTimeField(auto_now=True)
    expires_at = models.DateTimeField()
    terminated_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-last_seen']

    @property
    def is_active(self):
        return self.terminated_at is None and self.expires_at > timezone.now()


class EmployeeInvitation(models.Model):
    employee = models.OneToOneField(
        Employee,
        on_delete=models.CASCADE,
        related_name='invitation',
    )
    token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    created_by = models.ForeignKey(
        User, on_delete=models.PROTECT, related_name='created_invitations'
    )
    expires_at = models.DateTimeField()
    accepted_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    @property
    def is_valid(self):
        return self.accepted_at is None and self.expires_at > timezone.now()


class ApprovalRequest(models.Model):
    STATUS = [
        ('pending', 'Pending'),
        ('approved', 'Approved'),
        ('rejected', 'Rejected'),
        ('cancelled', 'Cancelled'),
    ]
    request_type = models.CharField(max_length=80)
    requester = models.ForeignKey(
        User, on_delete=models.PROTECT, related_name='approval_requests'
    )
    approver = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='approval_decisions',
    )
    property = models.ForeignKey(
        'properties.Property',
        on_delete=models.PROTECT,
        related_name='approval_requests',
    )
    details = models.JSONField(default=dict)
    status = models.CharField(max_length=20, choices=STATUS, default='pending')
    decision_notes = models.TextField(blank=True)
    requested_at = models.DateTimeField(auto_now_add=True)
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-requested_at']


class AuditLog(models.Model):
    actor = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        related_name='audit_logs',
    )
    action = models.CharField(max_length=100)
    module = models.CharField(max_length=40)
    affected_model = models.CharField(max_length=80, blank=True)
    affected_id = models.PositiveIntegerField(null=True, blank=True)
    previous_values = models.JSONField(default=dict, blank=True)
    new_values = models.JSONField(default=dict, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['module', 'created_at'], name='audit_module_time_idx'),
            models.Index(fields=['actor', 'created_at'], name='audit_actor_time_idx'),
        ]

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValueError('Audit logs are immutable.')
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError('Audit logs cannot be deleted.')
