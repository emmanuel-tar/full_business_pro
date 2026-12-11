from django import forms
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.password_validation import validate_password

from apps.properties.models import Property

from .models import (
    AccessPolicy,
    ApprovalRequest,
    Department,
    Employee,
    EmployeeDocument,
    JobPosition,
    Permission,
    Role,
    User,
)


class BootstrapFormMixin:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            if isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs['class'] = 'form-check-input'
            elif isinstance(field.widget, forms.CheckboxSelectMultiple):
                field.widget.attrs['class'] = 'form-check-input'
            elif isinstance(field.widget, forms.Select):
                field.widget.attrs['class'] = 'form-select'
            else:
                field.widget.attrs['class'] = 'form-control'


class LoginForm(AuthenticationForm):
    username = forms.CharField(
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Username'})
    )
    password = forms.CharField(
        widget=forms.PasswordInput(attrs={'class': 'form-control', 'placeholder': 'Password'})
    )

    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if user.account_status != 'active':
            raise forms.ValidationError(
                'This account is pending activation, suspended or locked.',
                code='inactive',
            )


class EmployeeCreateForm(BootstrapFormMixin, forms.Form):
    username = forms.CharField(max_length=150)
    first_name = forms.CharField(max_length=150)
    middle_name = forms.CharField(max_length=80, required=False)
    last_name = forms.CharField(max_length=150)
    email = forms.EmailField()
    phone = forms.CharField(max_length=30)
    alternative_phone = forms.CharField(max_length=30, required=False)
    address = forms.CharField(widget=forms.Textarea(attrs={'rows': 3}), required=False)
    photograph = forms.ImageField(required=False)
    gender = forms.ChoiceField(choices=[('', 'Select gender')] + Employee.GENDER, required=False)
    date_of_birth = forms.DateField(required=False, widget=forms.DateInput(attrs={'type': 'date'}))
    emergency_contact_name = forms.CharField(max_length=100, required=False)
    emergency_contact_phone = forms.CharField(max_length=30, required=False)
    emergency_contact_relationship = forms.CharField(max_length=80, required=False)
    property = forms.ModelChoiceField(queryset=Property.objects.all())
    department = forms.ModelChoiceField(queryset=Department.objects.filter(is_active=True))
    position = forms.ModelChoiceField(queryset=JobPosition.objects.filter(is_active=True))
    reporting_manager = forms.ModelChoiceField(
        queryset=Employee.objects.select_related('user'),
        required=False,
    )
    employment_type = forms.ChoiceField(choices=Employee.EMPLOYMENT_TYPES)
    start_date = forms.DateField(widget=forms.DateInput(attrs={'type': 'date'}))
    end_date = forms.DateField(required=False, widget=forms.DateInput(attrs={'type': 'date'}))
    employment_status = forms.ChoiceField(choices=Employee.EMPLOYMENT_STATUS)
    work_location = forms.CharField(max_length=120, required=False)
    roles = forms.ModelMultipleChoiceField(
        queryset=Role.objects.filter(is_active=True),
        required=False,
        widget=forms.CheckboxSelectMultiple,
    )

    def clean_username(self):
        username = self.cleaned_data['username'].strip()
        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError('This username is already in use.')
        return username

    def clean_email(self):
        email = self.cleaned_data['email'].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError('This email is already in use.')
        return email

    def clean(self):
        cleaned = super().clean()
        property_obj = cleaned.get('property')
        department = cleaned.get('department')
        position = cleaned.get('position')
        if property_obj and department and department.property_id != property_obj.pk:
            self.add_error('department', 'The department belongs to another property.')
        if department and position and position.department_id != department.pk:
            self.add_error('position', 'The position belongs to another department.')
        return cleaned


class EmployeeEditForm(BootstrapFormMixin, forms.ModelForm):
    username = forms.CharField(max_length=150)
    first_name = forms.CharField(max_length=150)
    last_name = forms.CharField(max_length=150)
    email = forms.EmailField()
    phone = forms.CharField(max_length=30, required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance and self.instance.pk:
            self.fields['username'].initial = self.instance.user.username
            self.fields['first_name'].initial = self.instance.user.first_name
            self.fields['last_name'].initial = self.instance.user.last_name
            self.fields['email'].initial = self.instance.user.email
            self.fields['phone'].initial = self.instance.user.phone

    def clean_username(self):
        username = self.cleaned_data['username'].strip()
        if User.objects.filter(username__iexact=username).exclude(pk=self.instance.user_id).exists():
            raise forms.ValidationError('This username is already in use.')
        return username

    def clean_email(self):
        email = self.cleaned_data['email'].strip().lower()
        if User.objects.filter(email__iexact=email).exclude(pk=self.instance.user_id).exists():
            raise forms.ValidationError('This email is already in use.')
        return email

    def save(self, commit=True):
        employee = super().save(commit=commit)
        user = employee.user
        user.username = self.cleaned_data['username']
        user.first_name = self.cleaned_data['first_name']
        user.last_name = self.cleaned_data['last_name']
        user.email = self.cleaned_data['email']
        user.phone = self.cleaned_data['phone']
        if commit:
            user.save(update_fields=['username', 'first_name', 'last_name', 'email', 'phone'])
        return employee

    class Meta:
        model = Employee
        fields = [
            'username', 'first_name', 'last_name', 'email', 'phone',
            'middle_name', 'alternative_phone', 'address', 'photograph', 'gender',
            'date_of_birth', 'emergency_contact_name', 'emergency_contact_phone',
            'emergency_contact_relationship', 'property', 'department', 'position',
            'reporting_manager', 'employment_type', 'start_date', 'end_date',
            'employment_status', 'work_location',
        ]
        widgets = {
            'address': forms.Textarea(attrs={'rows': 3}),
            'date_of_birth': forms.DateInput(attrs={'type': 'date'}),
            'start_date': forms.DateInput(attrs={'type': 'date'}),
            'end_date': forms.DateInput(attrs={'type': 'date'}),
        }


class DepartmentForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Department
        fields = ['property', 'name', 'code', 'description', 'manager', 'is_active']
        widgets = {'description': forms.Textarea(attrs={'rows': 3})}

    def clean_code(self):
        return self.cleaned_data['code'].strip().upper()


class JobPositionForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = JobPosition
        fields = ['department', 'name', 'code', 'description', 'is_active']
        widgets = {'description': forms.Textarea(attrs={'rows': 3})}

    def clean_code(self):
        return self.cleaned_data['code'].strip().upper()


class RoleForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Role
        fields = ['property', 'name', 'code', 'description', 'scope', 'permissions', 'is_active']
        widgets = {
            'description': forms.Textarea(attrs={'rows': 3}),
            'permissions': forms.CheckboxSelectMultiple,
        }

    def clean_code(self):
        return self.cleaned_data['code'].strip().lower()


class EmployeeDocumentForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = EmployeeDocument
        fields = ['document_type', 'title', 'file', 'expiry_date', 'notes']
        widgets = {
            'expiry_date': forms.DateInput(attrs={'type': 'date'}),
            'notes': forms.Textarea(attrs={'rows': 3}),
        }


class ApprovalRequestForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = ApprovalRequest
        fields = ['request_type', 'property', 'details']


class AccessPolicyForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = AccessPolicy
        fields = ['name', 'property', 'role', 'scope', 'allowed_departments', 'is_active']
        widgets = {'allowed_departments': forms.CheckboxSelectMultiple}


class ApprovalDecisionForm(BootstrapFormMixin, forms.Form):
    decision = forms.ChoiceField(choices=[('approved', 'Approve'), ('rejected', 'Reject')])
    decision_notes = forms.CharField(widget=forms.Textarea(attrs={'rows': 3}), required=False)
