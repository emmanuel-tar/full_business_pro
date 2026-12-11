from django import forms
from .models import Guest,Booking
from .services import validate_room_availability
class BookingForm(forms.Form):
 first_name=forms.CharField(max_length=80); last_name=forms.CharField(max_length=80); email=forms.EmailField(required=False)
 phone=forms.CharField(max_length=40); room=forms.ModelChoiceField(queryset=None); check_in=forms.DateField(widget=forms.DateInput(attrs={'type':'date'})); check_out=forms.DateField(widget=forms.DateInput(attrs={'type':'date'}))
 adults=forms.IntegerField(min_value=1,initial=1); children=forms.IntegerField(min_value=0,initial=0); notes=forms.CharField(required=False,widget=forms.Textarea(attrs={'rows':2}))
 def __init__(self,*args,**kwargs):
  from apps.rooms.models import Room
  super().__init__(*args,**kwargs); self.fields['room'].queryset=Room.objects.filter(is_active=True).exclude(status='out_of_order')
  for field in self.fields.values(): field.widget.attrs.update({'class':'form-control'})
 def clean(self):
  data=super().clean(); start=data.get('check_in'); end=data.get('check_out'); room=data.get('room')
  if start and end and end<=start: self.add_error('check_out','Check-out must be after check-in.')
  if start and end and room:
   try:
    validate_room_availability(room,start,end)
   except ValueError as error:
    self.add_error('room',str(error))
  return data
