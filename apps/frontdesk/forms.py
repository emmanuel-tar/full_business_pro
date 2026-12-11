from django import forms
from apps.rooms.models import Room, MaintenanceIssue
from .models import FolioEntry, HousekeepingTask

class FolioEntryForm(forms.ModelForm):
    class Meta:
        model = FolioEntry
        fields = ['entry_type','description','amount','payment_method','reference']
        widgets = {'description': forms.TextInput(attrs={'class':'form-control'}), 'amount': forms.NumberInput(attrs={'class':'form-control','min':'0.01','step':'0.01'}), 'entry_type':forms.Select(attrs={'class':'form-select'}), 'payment_method':forms.Select(attrs={'class':'form-select'}), 'reference':forms.TextInput(attrs={'class':'form-control'})}

class RoomTransferForm(forms.Form):
    room = forms.ModelChoiceField(queryset=Room.objects.none(), widget=forms.Select(attrs={'class':'form-select'}))
    reason = forms.CharField(required=False, widget=forms.TextInput(attrs={'class':'form-control','placeholder':'Reason for room transfer'}))
    def __init__(self, *args, booking=None, **kwargs):
        super().__init__(*args, **kwargs)
        if booking:
            self.fields['room'].queryset = Room.objects.filter(is_active=True, status='available').exclude(pk=booking.room_id)

class HousekeepingTaskForm(forms.ModelForm):
    class Meta:
        model = HousekeepingTask
        fields = ['assigned_to','notes']
        widgets = {'assigned_to':forms.Select(attrs={'class':'form-select'}),'notes':forms.Textarea(attrs={'class':'form-control','rows':3})}

class MaintenanceIssueForm(forms.ModelForm):
    class Meta:
        model=MaintenanceIssue
        fields=['title','description','assigned_to']
        widgets={
            'title':forms.TextInput(attrs={'class':'form-control'}),
            'description':forms.Textarea(attrs={'class':'form-control','rows':4}),
            'assigned_to':forms.Select(attrs={'class':'form-select'}),
        }

class MaintenanceIssueUpdateForm(forms.ModelForm):
    class Meta:
        model=MaintenanceIssue
        fields=['status','assigned_to','resolution_notes']
        widgets={
            'status':forms.Select(attrs={'class':'form-select form-select-sm'}),
            'assigned_to':forms.Select(attrs={'class':'form-select form-select-sm'}),
            'resolution_notes':forms.Textarea(attrs={'class':'form-control form-control-sm','rows':2}),
        }

class StayExtensionForm(forms.Form):
    check_out=forms.DateField(widget=forms.DateInput(attrs={'type':'date','class':'form-control'}))
