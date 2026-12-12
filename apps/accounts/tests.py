from datetime import timedelta

from django.core import mail
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.properties.models import Property

from .models import (
    ApprovalRequest,
    AuditLog,
    Department,
    Employee,
    JobPosition,
    Permission,
    PropertyAccess,
    Role,
    User,
    UserSession,
    LoginAttempt,
)
from .services import employee_scope_queryset, record_audit


class EmployeeManagementTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            username='admin',
            email='admin@example.com',
            password='test-password',
        )
        self.property = Property.objects.create(name='Main Hotel')
        self.other_property = Property.objects.create(name='Other Hotel')
        self.department = Department.objects.create(
            property=self.property,
            name='Front Office',
            code='FO',
        )
        self.other_department = Department.objects.create(
            property=self.property,
            name='Finance',
            code='FIN',
        )
        self.position = JobPosition.objects.create(
            department=self.department,
            name='Receptionist',
            code='REC',
        )
        self.other_position = JobPosition.objects.create(
            department=self.other_department,
            name='Accountant',
            code='ACC',
        )
        self.employee = self._create_employee(
            username='employee',
            employee_id='EMP-000001',
            department=self.department,
            position=self.position,
            property_obj=self.property,
        )
        self.client.force_login(self.admin)

    def _create_employee(
        self,
        *,
        username,
        employee_id,
        department,
        position,
        property_obj,
        status='active',
    ):
        user = User.objects.create_user(
            username=username,
            email=f'{username}@example.com',
            password='test-password',
            first_name=username.title(),
            last_name='Employee',
            account_status='active',
        )
        employee = Employee.objects.create(
            user=user,
            employee_id=employee_id,
            department=department,
            position=position,
            property=property_obj,
            employment_status=status,
            start_date=timezone.localdate(),
            created_by=self.admin,
        )
        PropertyAccess.objects.create(employee=employee, property=property_obj)
        return employee

    def _role(self, code, scope='property', permission_code='employees.view'):
        role = Role.objects.create(
            property=self.property,
            name=code.title(),
            code=code,
            scope=scope,
            created_by=self.admin,
        )
        role.permissions.add(Permission.objects.get(code=permission_code))
        return role

    def test_employee_creation(self):
        response = self.client.post(
            reverse('employee_create'),
            {
                'username': 'new.employee',
                'first_name': 'New',
                'middle_name': '',
                'last_name': 'Employee',
                'email': 'new.employee@example.com',
                'phone': '08000000000',
                'alternative_phone': '',
                'address': '',
                'gender': '',
                'emergency_contact_name': '',
                'emergency_contact_phone': '',
                'emergency_contact_relationship': '',
                'property': self.property.pk,
                'department': self.department.pk,
                'position': self.position.pk,
                'employment_type': 'full_time',
                'start_date': timezone.localdate(),
                'employment_status': 'active',
                'work_location': 'Main Hotel',
                'roles': [],
            },
        )
        self.assertEqual(response.status_code, 302)
        created = Employee.objects.get(user__username='new.employee')
        self.assertEqual(created.user.account_status, 'pending')
        self.assertTrue(created.user.has_usable_password() is False)

    def test_employee_editing(self):
        response = self.client.post(
            reverse('employee_update', args=[self.employee.pk]),
            {
                'username': 'employee',
                'first_name': 'Updated',
                'last_name': 'Employee',
                'email': 'employee@example.com',
                'phone': '08011111111',
                'middle_name': '',
                'alternative_phone': '',
                'address': 'New address',
                'gender': '',
                'property': self.property.pk,
                'department': self.department.pk,
                'position': self.position.pk,
                'employment_type': 'full_time',
                'start_date': timezone.localdate(),
                'employment_status': 'active',
                'work_location': 'Main Hotel',
            },
        )
        self.assertEqual(response.status_code, 302)
        self.employee.refresh_from_db()
        self.employee.user.refresh_from_db()
        self.assertEqual(self.employee.user.first_name, 'Updated')
        self.assertEqual(self.employee.address, 'New address')

    def test_department_creation(self):
        response = self.client.post(
            reverse('department_create'),
            {
                'property': self.property.pk,
                'name': 'Security',
                'code': 'SEC',
                'description': 'Security department',
                'is_active': 'on',
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(Department.objects.filter(code='SEC').exists())

    def test_job_position_creation(self):
        response = self.client.post(
            reverse('position_create'),
            {
                'department': self.department.pk,
                'name': 'Front Office Manager',
                'code': 'FOM',
                'description': 'Manages front office',
                'is_active': 'on',
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(JobPosition.objects.filter(code='FOM').exists())

    def test_account_activation_and_suspension(self):
        self.employee.user.account_status = 'pending'
        self.employee.user.is_active = False
        self.employee.user.save(update_fields=['account_status', 'is_active'])
        response = self.client.post(
            reverse('employee_account_status', args=[self.employee.pk, 'active'])
        )
        self.assertEqual(response.status_code, 302)
        self.employee.user.refresh_from_db()
        self.assertTrue(self.employee.user.is_active)
        response = self.client.post(
            reverse('employee_account_status', args=[self.employee.pk, 'suspended'])
        )
        self.assertEqual(response.status_code, 302)
        self.employee.user.refresh_from_db()
        self.assertEqual(self.employee.user.account_status, 'suspended')

    def test_role_creation_and_permission_assignment(self):
        response = self.client.post(
            reverse('role_create'),
            {
                'property': self.property.pk,
                'name': 'Custom Reception',
                'code': 'custom-reception',
                'description': 'Custom front desk role',
                'scope': 'property',
                'permissions': [Permission.objects.get(code='reservations.view').pk],
                'is_active': 'on',
            },
        )
        self.assertEqual(response.status_code, 302)
        role = Role.objects.get(code='custom-reception')
        self.assertTrue(role.permissions.filter(code='reservations.view').exists())

    def test_role_permission_aggregation(self):
        role_one = self._role('role-one', permission_code='employees.view')
        role_two = self._role('role-two', permission_code='employees.edit')
        self.employee.user.custom_roles.add(role_one, role_two)
        self.assertTrue(self.employee.user.has_permission_code('employees.view'))
        self.assertTrue(self.employee.user.has_permission_code('employees.edit'))

    def test_role_assignment_view(self):
        role = self._role('assigned-role')
        response = self.client.post(
            reverse('role_assignments'),
            {
                'employee': self.employee.pk,
                'roles': [role.pk],
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(self.employee.user.custom_roles.filter(pk=role.pk).exists())

    def test_unauthorized_employee_cannot_access_protected_urls(self):
        self.client.force_login(self.employee.user)
        response = self.client.get(reverse('employee_create'))
        self.assertEqual(response.status_code, 403)
        response = self.client.post(reverse('role_create'), {})
        self.assertEqual(response.status_code, 403)
        for method in ('put', 'patch', 'delete'):
            response = getattr(self.client, method)(reverse('role_create'), {})
            self.assertEqual(response.status_code, 403)

    def test_property_level_access_restrictions(self):
        other_employee = self._create_employee(
            username='other',
            employee_id='EMP-000002',
            department=Department.objects.create(
                property=self.other_property,
                name='Other Department',
                code='OD',
            ),
            position=JobPosition.objects.create(
                department=Department.objects.create(
                    property=self.other_property,
                    name='Other Position Department',
                    code='OPD',
                ),
                name='Other Position',
                code='OP',
            ),
            property_obj=self.other_property,
        )
        role = self._role('property-user', scope='property')
        self.employee.user.custom_roles.add(role)
        scoped = employee_scope_queryset(self.employee.user)
        self.assertIn(self.employee, scoped)
        self.assertNotIn(other_employee, scoped)

    def test_department_level_access_restrictions(self):
        same_department = self._create_employee(
            username='same-department',
            employee_id='EMP-000003',
            department=self.department,
            position=self.position,
            property_obj=self.property,
        )
        other_employee = self._create_employee(
            username='other-department',
            employee_id='EMP-000004',
            department=self.other_department,
            position=self.other_position,
            property_obj=self.property,
        )
        role = self._role('department-user', scope='department')
        self.employee.user.custom_roles.add(role)
        scoped = employee_scope_queryset(self.employee.user)
        self.assertIn(same_department, scoped)
        self.assertNotIn(other_employee, scoped)

    def test_employee_deactivation(self):
        response = self.client.post(reverse('employee_toggle', args=[self.employee.pk]))
        self.assertEqual(response.status_code, 302)
        self.employee.refresh_from_db()
        self.assertEqual(self.employee.employment_status, 'inactive')

    @override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
    def test_password_reset_workflow(self):
        response = self.client.get(reverse('password_reset'))
        self.assertEqual(response.status_code, 200)
        response = self.client.post(
            reverse('password_reset'),
            {'email': self.employee.user.email},
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(len(mail.outbox), 1)

    def test_audit_log_generation_and_immutability(self):
        record_audit(
            self.admin,
            'Test action',
            'employees',
            affected_model='Employee',
            affected_id=self.employee.pk,
        )
        log = AuditLog.objects.get(action='Test action')
        self.assertEqual(log.actor, self.admin)
        with self.assertRaises(ValueError):
            log.notes = 'Attempted change'
            log.save()
        with self.assertRaises(ValueError):
            log.delete()

    def test_approval_workflow_and_separation_of_duties(self):
        request = ApprovalRequest.objects.create(
            request_type='Refund',
            requester=self.employee.user,
            property=self.property,
            details={'amount': '5000'},
        )
        self.client.force_login(self.employee.user)
        response = self.client.post(
            reverse('approval_decision', args=[request.pk]),
            {'decision': 'approved', 'decision_notes': 'Self approval'},
        )
        self.assertEqual(response.status_code, 403)
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse('approval_decision', args=[request.pk]),
            {'decision': 'approved', 'decision_notes': 'Approved'},
        )
        self.assertEqual(response.status_code, 302)
        request.refresh_from_db()
        self.assertEqual(request.status, 'approved')
        self.assertEqual(request.approver, self.admin)

    def test_session_termination(self):
        session = UserSession.objects.create(
            user=self.employee.user,
            session_key='test-session-key',
            expires_at=timezone.now() + timedelta(hours=1),
        )
        response = self.client.post(
            reverse('terminate_user_session', args=[session.pk])
        )
        self.assertEqual(response.status_code, 302)
        session.refresh_from_db()
        self.assertIsNotNone(session.terminated_at)

    def test_failed_login_tracking_and_account_lock(self):
        self.client.logout()
        for _ in range(5):
            response = self.client.post(
                reverse('login'),
                {'username': self.employee.user.username, 'password': 'wrong-password'},
            )
            self.assertEqual(response.status_code, 200)
        self.employee.user.refresh_from_db()
        self.assertEqual(self.employee.user.failed_login_attempts, 5)
        self.assertEqual(self.employee.user.account_status, 'locked')
        self.assertEqual(
            LoginAttempt.objects.filter(
                username=self.employee.user.username,
                successful=False,
            ).count(),
            5,
        )

    def test_stale_login_csrf_redirects_to_fresh_login(self):
        client = Client(enforce_csrf_checks=True)
        response = client.post(
            reverse('login'),
            {'username': self.employee.user.username, 'password': 'test-password'},
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, '/accounts/login/?csrf_expired=1')
        self.assertEqual(response.cookies['csrftoken']['max-age'], 0)

        login_page = client.get(response.url)
        self.assertEqual(login_page.status_code, 200)
        self.assertContains(login_page, 'Your sign-in session expired')
        self.assertIn('csrftoken', login_page.cookies)

        retry = client.post(
            reverse('login'),
            {
                'username': self.employee.user.username,
                'password': 'test-password',
                'csrfmiddlewaretoken': login_page.context['csrf_token'],
            },
        )
        self.assertEqual(retry.status_code, 302)
        self.assertEqual(retry.url, '/dashboard/')
