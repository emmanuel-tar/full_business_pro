from django import forms
from apps.accounts.services import authorized_property_ids
from apps.properties.models import Property
from apps.rooms.models import Floor, Room, RoomType

from .models import (
    CorporateCustomer,
    Guest,
    PaymentMethod,
    ReservationPolicy,
)
from .services import validate_room_availability


def _property_queryset(user):
    if user and (
        user.is_superuser or user.role in ('super_admin', 'manager')
        or user.has_permission_code('system.manage_users')
    ):
        return Property.objects.all()
    if user:
        return Property.objects.filter(pk__in=authorized_property_ids(user))
    return Property.objects.all()


class ReservationForm(forms.Form):
    property = forms.ModelChoiceField(queryset=Property.objects.none())
    existing_guest = forms.ModelChoiceField(
        queryset=Guest.objects.none(),
        required=False,
        label='Find an existing guest',
        empty_label='Create a new guest below',
    )
    first_name = forms.CharField(max_length=80, required=False)
    last_name = forms.CharField(max_length=80, required=False)
    email = forms.EmailField(required=False)
    phone = forms.CharField(max_length=40, required=False)
    alternative_phone = forms.CharField(max_length=40, required=False)
    nationality = forms.CharField(max_length=80, required=False)
    id_type = forms.CharField(max_length=40, required=False)
    id_number = forms.CharField(max_length=80, required=False)
    address = forms.CharField(required=False, widget=forms.Textarea(attrs={'rows': 2}))
    special_requests = forms.CharField(
        required=False, widget=forms.Textarea(attrs={'rows': 2})
    )
    check_in = forms.DateField(widget=forms.DateInput(attrs={'type': 'date'}))
    check_out = forms.DateField(widget=forms.DateInput(attrs={'type': 'date'}))
    room_type = forms.ModelChoiceField(
        queryset=RoomType.objects.none(), required=False
    )
    floor = forms.ModelChoiceField(queryset=Floor.objects.none(), required=False)
    room = forms.ModelChoiceField(queryset=Room.objects.none(), required=False)
    adults = forms.IntegerField(min_value=1, initial=1)
    children = forms.IntegerField(min_value=0, initial=0)
    status = forms.ChoiceField(
        choices=[('pending', 'Pending'), ('confirmed', 'Confirmed'),
                 ('waitlisted', 'Waitlisted')]
    )
    source = forms.ChoiceField(choices=[('', 'Select source')] + [
        ('direct', 'Direct'), ('phone', 'Phone'), ('walk_in', 'Walk-in'),
        ('corporate', 'Corporate'), ('ota', 'Online travel agency'),
        ('other', 'Other'),
    ])
    channel = forms.ChoiceField(choices=[
        ('front_desk', 'Front desk'), ('website', 'Website'), ('phone', 'Phone'),
        ('email', 'Email'), ('ota', 'Online travel agency'),
        ('corporate', 'Corporate'), ('other', 'Other'),
    ])
    reservation_type = forms.ChoiceField(choices=[
        ('individual', 'Individual'), ('corporate', 'Corporate'),
        ('group', 'Group allocation'), ('walk_in', 'Walk-in'),
    ])
    corporate_customer = forms.ModelChoiceField(
        queryset=CorporateCustomer.objects.none(), required=False
    )
    billing_to_corporate = forms.BooleanField(
        required=False,
        label='Bill this stay to the corporate account',
    )
    discount_amount = forms.DecimalField(
        max_digits=12, decimal_places=2, required=False, min_value=0,
        initial=0, label='Authorized discount',
    )
    notes = forms.CharField(
        required=False, widget=forms.Textarea(attrs={'rows': 2})
    )
    payment_amount = forms.DecimalField(
        max_digits=12, decimal_places=2, required=False, min_value=0
    )
    payment_method = forms.ChoiceField(
        choices=[
            ('', 'No payment recorded'),
            ('cash', 'Cash'),
            ('transfer', 'Bank transfer'),
            ('pos', 'POS'),
            ('card', 'Card'),
            ('online', 'Online'),
        ],
        required=False,
    )
    payment_reference = forms.CharField(max_length=80, required=False)

    def __init__(self, *args, user=None, initial=None, **kwargs):
        super().__init__(*args, initial=initial, **kwargs)
        self.fields['property'].queryset = _property_queryset(user)
        property_ids = self.fields['property'].queryset.values('pk')
        self.fields['existing_guest'].queryset = Guest.objects.filter(
            bookings__property_id__in=property_ids
        ).distinct()
        self.fields['corporate_customer'].queryset = CorporateCustomer.objects.filter(
            is_active=True,
            property_id__in=self.fields['property'].queryset.values('pk'),
        )

        property_id = self.data.get('property') or self.initial.get('property')
        if property_id and not self.fields['property'].queryset.filter(
            pk=property_id
        ).exists():
            property_id = None
        if not property_id and self.fields['property'].queryset.exists():
            property_id = self.fields['property'].queryset.first().pk
            self.initial.setdefault('property', property_id)
        if property_id:
            self.fields['existing_guest'].queryset = Guest.objects.filter(
                bookings__property_id=property_id
            ).distinct()

        rooms = Room.objects.filter(is_active=True)
        if property_id:
            rooms = rooms.filter(property_id=property_id)
            self.fields['room_type'].queryset = RoomType.objects.filter(
                property_id=property_id, is_active=True
            )
            self.fields['floor'].queryset = Floor.objects.filter(
                property_id=property_id, is_active=True
            )
            payment_methods = PaymentMethod.objects.filter(
                property_id=property_id,
                is_active=True,
            )
            self.fields['payment_method'].choices = [
                ('', 'No payment recorded'),
                *payment_methods.values_list('code', 'name'),
            ]
        else:
            rooms = rooms.none()
            self.fields['room_type'].queryset = RoomType.objects.none()
            self.fields['floor'].queryset = Floor.objects.none()
        self.fields['room'].queryset = rooms.select_related(
            'room_type', 'floor'
        ).order_by('floor__number', 'number')

        for field in self.fields.values():
            field.widget.attrs.setdefault('class', 'form-control')
        self.fields['existing_guest'].widget.attrs['class'] = 'form-select'
        self.fields['property'].widget.attrs['class'] = 'form-select'
        self.fields['room'].widget.attrs['class'] = 'form-select'
        self.fields['room_type'].widget.attrs['class'] = 'form-select'
        self.fields['floor'].widget.attrs['class'] = 'form-select'
        for name in ('status', 'source', 'channel', 'reservation_type',
                     'corporate_customer', 'payment_method'):
            self.fields[name].widget.attrs['class'] = 'form-select'

    def clean(self):
        cleaned = super().clean()
        check_in = cleaned.get('check_in')
        check_out = cleaned.get('check_out')
        property_obj = cleaned.get('property')
        room = cleaned.get('room')
        existing_guest = cleaned.get('existing_guest')
        if check_in and check_out and check_out <= check_in:
            self.add_error('check_out', 'Check-out must be after check-in.')
        if not existing_guest and not (
            cleaned.get('first_name') and cleaned.get('last_name')
            and cleaned.get('phone')
        ):
            self.add_error(
                'first_name',
                'Select an existing guest or provide the guest name and phone number.',
            )
        if room and property_obj and room.property_id != property_obj.pk:
            self.add_error('room', 'The selected room belongs to another property.')
        status = cleaned.get('status')
        room_type = cleaned.get('room_type')
        if room and room_type and room.room_type_id != room_type.pk:
            self.add_error('room_type', 'The selected room does not match this room type.')
        if room is None and status != 'waitlisted':
            self.add_error('room', 'Select a room or place this request on the waitlist.')
        if room is None and status == 'waitlisted' and room_type is None:
            self.add_error('room_type', 'Choose a room type for the waitlist.')
        if room and check_in and check_out and status != 'waitlisted':
            try:
                validate_room_availability(room, check_in, check_out)
            except ValueError as error:
                self.add_error('room', str(error))
        if room and check_in and check_out:
            adults = cleaned.get('adults') or 1
            children = cleaned.get('children') or 0
            if adults + children > room.effective_max_occupancy:
                self.add_error('room', 'Guest count exceeds the room capacity.')
            if adults > room.room_type.adult_capacity:
                self.add_error('adults', 'Adult count exceeds this room type capacity.')
            if children > room.room_type.children_capacity:
                self.add_error('children', 'Child count exceeds this room type capacity.')
        if cleaned.get('payment_amount') and not cleaned.get('payment_method'):
            self.add_error('payment_method', 'Choose the method for this payment.')
        if cleaned.get('corporate_customer') and property_obj:
            if cleaned['corporate_customer'].property_id != property_obj.pk:
                self.add_error('corporate_customer', 'Select a corporate account for this property.')
        if cleaned.get('billing_to_corporate'):
            if not cleaned.get('corporate_customer'):
                self.add_error(
                    'corporate_customer',
                    'Select a corporate account for direct billing.',
                )
            elif not cleaned['corporate_customer'].direct_billing_enabled:
                self.add_error(
                    'corporate_customer',
                    'Direct billing is not enabled for this corporate account.',
                )
        return cleaned


class BookingCancellationForm(forms.Form):
    reason = forms.CharField(widget=forms.Textarea(attrs={'rows': 3}))
    cancellation_fee = forms.DecimalField(
        max_digits=12, decimal_places=2, min_value=0, initial=0
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs['class'] = 'form-control'


class BookingPaymentForm(forms.Form):
    amount = forms.DecimalField(max_digits=12, decimal_places=2, min_value=0.01)
    method = forms.ChoiceField(choices=[])
    reference = forms.CharField(max_length=80, required=False)
    description = forms.CharField(max_length=180, initial='Reservation payment')

    def __init__(self, *args, property_obj=None, **kwargs):
        super().__init__(*args, **kwargs)
        methods = PaymentMethod.objects.filter(
            property=property_obj,
            is_active=True,
        ) if property_obj else PaymentMethod.objects.none()
        self.fields['method'].choices = methods.values_list('code', 'name')
        for field in self.fields.values():
            field.widget.attrs['class'] = 'form-control'
        self.fields['method'].widget.attrs['class'] = 'form-select'


class BookingRefundForm(forms.Form):
    amount = forms.DecimalField(max_digits=12, decimal_places=2, min_value=0.01)
    method = forms.ChoiceField(choices=[])
    reference = forms.CharField(max_length=80, required=False)

    def __init__(self, *args, property_obj=None, **kwargs):
        super().__init__(*args, **kwargs)
        methods = PaymentMethod.objects.filter(
            property=property_obj,
            is_active=True,
        ) if property_obj else PaymentMethod.objects.none()
        self.fields['method'].choices = methods.values_list('code', 'name')
        for field in self.fields.values():
            field.widget.attrs['class'] = 'form-control'
        self.fields['method'].widget.attrs['class'] = 'form-select'


class GroupBookingForm(forms.Form):
    property = forms.ModelChoiceField(queryset=Property.objects.none())
    name = forms.CharField(max_length=160, label='Group name')
    organization = forms.CharField(max_length=160, required=False)
    contact_name = forms.CharField(max_length=120)
    contact_phone = forms.CharField(max_length=40)
    contact_email = forms.EmailField(required=False)
    arrival_date = forms.DateField(widget=forms.DateInput(attrs={'type': 'date'}))
    departure_date = forms.DateField(widget=forms.DateInput(attrs={'type': 'date'}))
    rooms = forms.ModelMultipleChoiceField(queryset=Room.objects.none())
    deposit_amount = forms.DecimalField(
        max_digits=12,
        decimal_places=2,
        required=False,
        min_value=0,
        initial=0,
    )
    deposit_method = forms.ChoiceField(
        choices=[],
        required=False,
        label='Deposit payment method',
    )
    deposit_reference = forms.CharField(
        max_length=80,
        required=False,
        label='Deposit reference',
    )
    discount_amount = forms.DecimalField(
        max_digits=12,
        decimal_places=2,
        required=False,
        min_value=0,
        initial=0,
    )
    notes = forms.CharField(required=False, widget=forms.Textarea(attrs={'rows': 3}))

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['property'].queryset = _property_queryset(user)
        property_id = self.data.get('property')
        self.fields['rooms'].queryset = Room.objects.filter(
            property_id=property_id,
            is_active=True,
            maintenance_status='operational',
        ).exclude(status='out_of_order').select_related(
            'room_type', 'floor'
        ).order_by('floor__number', 'number') if property_id else Room.objects.none()
        methods = PaymentMethod.objects.filter(
            property_id=property_id,
            is_active=True,
        ) if property_id else PaymentMethod.objects.none()
        self.fields['deposit_method'].choices = methods.values_list('code', 'name')
        selected_rooms = list(self.fields['rooms'].queryset.filter(
            pk__in=self.data.getlist('rooms')
        ))
        for room in selected_rooms:
            prefix = f'guest_{room.pk}'
            self.fields[f'{prefix}_first_name'] = forms.CharField(
                max_length=80,
                label=f'Room {room.number} guest first name',
            )
            self.fields[f'{prefix}_last_name'] = forms.CharField(
                max_length=80,
                label=f'Room {room.number} guest last name',
            )
            self.fields[f'{prefix}_phone'] = forms.CharField(
                max_length=40,
                label=f'Room {room.number} guest phone',
            )
            self.fields[f'{prefix}_email'] = forms.EmailField(
                required=False,
                label=f'Room {room.number} guest email',
            )
        for field in self.fields.values():
            field.widget.attrs.setdefault('class', 'form-control')
        for name in ('property', 'rooms'):
            self.fields[name].widget.attrs['class'] = 'form-select'
        self.fields['deposit_method'].widget.attrs['class'] = 'form-select'
        self.fields['rooms'].widget.attrs['size'] = 8

    def clean(self):
        cleaned = super().clean()
        start = cleaned.get('arrival_date')
        end = cleaned.get('departure_date')
        if start and end and end <= start:
            self.add_error('departure_date', 'Departure must be after arrival.')
        if start and end:
            for room in cleaned.get('rooms', []):
                try:
                    validate_room_availability(room, start, end)
                except ValueError as error:
                    self.add_error('rooms', f'{room.number}: {error}')
        for room in cleaned.get('rooms', []):
            prefix = f'guest_{room.pk}'
            if not all(
                cleaned.get(f'{prefix}_{field}')
                for field in ('first_name', 'last_name', 'phone')
            ):
                self.add_error(
                    'rooms',
                    f'Enter guest name and phone for room {room.number}.',
                )
        if cleaned.get('deposit_amount') and not cleaned.get('deposit_method'):
            self.add_error(
                'deposit_method',
                'Choose the method used for the group deposit.',
            )
        return cleaned


class CorporateCustomerForm(forms.ModelForm):
    class Meta:
        model = CorporateCustomer
        fields = [
            'property', 'company_name', 'billing_address', 'billing_email',
            'contact_name', 'contact_phone', 'contact_email',
            'payment_terms_days', 'credit_limit', 'direct_billing_enabled',
            'is_active',
        ]
        widgets = {
            'billing_address': forms.Textarea(attrs={'rows': 2}),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['property'].queryset = _property_queryset(user)
        for field in self.fields.values():
            if isinstance(field.widget, forms.Select):
                field.widget.attrs['class'] = 'form-select'
            else:
                field.widget.attrs['class'] = 'form-control'


class ReservationPolicyForm(forms.ModelForm):
    class Meta:
        model = ReservationPolicy
        fields = [
            'tax_percent', 'service_charge_percent', 'pending_holds_inventory',
            'arrival_grace_hours', 'no_show_fee_percent',
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            if isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs['class'] = 'form-check-input'
            else:
                field.widget.attrs['class'] = 'form-control'


class PaymentMethodForm(forms.ModelForm):
    class Meta:
        model = PaymentMethod
        fields = ['code', 'name', 'is_active', 'is_default']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            if isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs['class'] = 'form-check-input'
            else:
                field.widget.attrs['class'] = 'form-control'

    def clean_code(self):
        return self.cleaned_data['code'].strip().lower().replace(' ', '_')
