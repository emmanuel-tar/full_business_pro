import re

from django import forms

from apps.properties.models import Property

from .models import Amenity, Floor, Room, RoomType


class BootstrapModelForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            existing = field.widget.attrs.get('class', '')
            field.widget.attrs['class'] = (
                f'{existing} form-check-input'
                if isinstance(field.widget, forms.CheckboxInput)
                else f'{existing} form-control'
            ).strip()
            if isinstance(field.widget, forms.SelectMultiple):
                field.widget.attrs['class'] = f'{existing} form-select'.strip()
            elif isinstance(field.widget, forms.Select):
                field.widget.attrs['class'] = f'{existing} form-select'.strip()


class RoomTypeForm(BootstrapModelForm):
    class Meta:
        model = RoomType
        fields = [
            'property', 'name', 'code', 'short_description', 'description',
            'base_rate', 'currency', 'max_occupancy', 'adult_capacity',
            'children_capacity', 'bed_type', 'number_of_beds', 'room_size',
            'bathroom_configuration', 'smoking_policy', 'view_type', 'image',
            'additional_guest_charge', 'extra_bed_available', 'amenities',
            'is_active',
        ]
        widgets = {
            'description': forms.Textarea(attrs={'rows': 4}),
            'short_description': forms.Textarea(attrs={'rows': 2}),
            'amenities': forms.CheckboxSelectMultiple(),
        }

    def clean_code(self):
        return self.cleaned_data['code'].strip().upper()

    def clean(self):
        cleaned = super().clean()
        maximum = cleaned.get('max_occupancy')
        adults = cleaned.get('adult_capacity')
        children = cleaned.get('children_capacity')
        if maximum and adults is not None and children is not None:
            if adults + children > maximum:
                self.add_error(
                    'max_occupancy',
                    'Maximum occupancy cannot be lower than adult and children capacity.',
                )
        return cleaned


class FloorForm(BootstrapModelForm):
    class Meta:
        model = Floor
        fields = [
            'property', 'name', 'code', 'number', 'description', 'manager',
            'is_active',
        ]
        widgets = {'description': forms.Textarea(attrs={'rows': 3})}

    def clean_code(self):
        return self.cleaned_data['code'].strip().upper()


class RoomForm(BootstrapModelForm):
    class Meta:
        model = Room
        fields = [
            'property', 'number', 'name', 'room_type', 'floor', 'description',
            'image', 'rate_override', 'currency', 'additional_guest_charge',
            'max_occupancy', 'bed_configuration', 'room_size', 'amenities',
            'status', 'housekeeping_status', 'maintenance_status',
            'smoking_policy', 'is_active', 'notes',
        ]
        widgets = {
            'description': forms.Textarea(attrs={'rows': 3}),
            'notes': forms.Textarea(attrs={'rows': 3}),
            'amenities': forms.CheckboxSelectMultiple(),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['room_type'].queryset = RoomType.objects.select_related(
            'property'
        ).order_by('property__name', 'name')
        self.fields['floor'].queryset = Floor.objects.select_related(
            'property'
        ).order_by('property__name', 'number')
        self.fields['amenities'].queryset = Amenity.objects.filter(is_active=True)

    def clean_number(self):
        return self.cleaned_data['number'].strip()

    def clean(self):
        cleaned = super().clean()
        property_obj = cleaned.get('property')
        floor = cleaned.get('floor')
        room_type = cleaned.get('room_type')
        if property_obj and floor and floor.property_id != property_obj.pk:
            self.add_error('floor', 'The selected floor belongs to another property.')
        if property_obj and room_type and room_type.property_id != property_obj.pk:
            self.add_error('room_type', 'The selected room type belongs to another property.')
        if floor and not floor.is_active:
            self.add_error('floor', 'The selected floor is inactive.')
        if room_type and not room_type.is_active:
            self.add_error('room_type', 'The selected room type is inactive.')
        return cleaned


class BulkRoomCreateForm(forms.Form):
    property = forms.ModelChoiceField(
        queryset=Property.objects.all().order_by('name'),
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    floor = forms.ModelChoiceField(
        queryset=Floor.objects.select_related('property').filter(is_active=True).order_by(
            'property__name', 'number'
        ),
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    room_type = forms.ModelChoiceField(
        queryset=RoomType.objects.select_related('property').filter(is_active=True).order_by(
            'property__name', 'name'
        ),
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    starting_number = forms.CharField(
        max_length=20,
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': '101'}),
    )
    ending_number = forms.CharField(
        max_length=20,
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': '110'}),
    )
    number_pattern = forms.CharField(
        required=False,
        max_length=40,
        help_text='Optional. Use # as the number placeholder, for example 10#.',
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': '10#'}),
    )

    def clean(self):
        cleaned = super().clean()
        property_obj = cleaned.get('property')
        floor = cleaned.get('floor')
        room_type = cleaned.get('room_type')
        if property_obj and floor and floor.property_id != property_obj.pk:
            self.add_error('floor', 'The selected floor belongs to another property.')
        if property_obj and room_type and room_type.property_id != property_obj.pk:
            self.add_error('room_type', 'The selected room type belongs to another property.')
        if not all(
            cleaned.get(field)
            for field in ('starting_number', 'ending_number')
        ):
            return cleaned
        try:
            start = int(cleaned['starting_number'])
            end = int(cleaned['ending_number'])
        except ValueError:
            self.add_error('starting_number', 'Starting and ending numbers must be integers.')
            return cleaned
        if end < start:
            self.add_error('ending_number', 'Ending number must be greater than or equal to starting number.')
        if end - start + 1 > 500:
            self.add_error('ending_number', 'A maximum of 500 rooms can be created at once.')
        pattern = cleaned.get('number_pattern', '').strip()
        if pattern and pattern.count('#') == 0:
            self.add_error('number_pattern', 'The pattern must contain at least one # placeholder.')
        if pattern and pattern.count('#') > 10:
            self.add_error('number_pattern', 'A maximum of 10 # placeholders is supported.')
        return cleaned

    def generated_numbers(self):
        if not self.is_valid():
            return []
        start = int(self.cleaned_data['starting_number'])
        end = int(self.cleaned_data['ending_number'])
        pattern = self.cleaned_data.get('number_pattern', '').strip()
        numbers = []
        for value in range(start, end + 1):
            if pattern:
                marker_count = pattern.count('#')
                if marker_count == 1:
                    numbers.append(pattern.replace('#', str(value)))
                else:
                    numbers.append(
                        re.sub(
                            r'#+',
                            lambda match: str(value).zfill(len(match.group())),
                            pattern,
                        )
                    )
            else:
                numbers.append(str(value))
        return numbers
