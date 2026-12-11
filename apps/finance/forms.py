from django import forms
from .models import Expense, ExpenseCategory, CashierShift

class ExpenseForm(forms.ModelForm):
    class Meta:
        model = Expense
        fields = ['category','description','amount','expense_date','payment_method','reference']
        widgets = {'expense_date': forms.DateInput(attrs={'type':'date'}), 'description': forms.TextInput(attrs={'placeholder':'e.g. Generator diesel'})}
    def clean_amount(self):
        amount = self.cleaned_data['amount']
        if amount <= 0: raise forms.ValidationError('Amount must be greater than zero.')
        return amount

class ExpenseCategoryForm(forms.ModelForm):
    class Meta:
        model = ExpenseCategory
        fields = ['name','description']

class ShiftOpenForm(forms.ModelForm):
    class Meta:
        model = CashierShift
        fields = ['opening_float','notes']
    def clean_opening_float(self):
        value = self.cleaned_data['opening_float']
        if value < 0: raise forms.ValidationError('Opening float cannot be negative.')
        return value
