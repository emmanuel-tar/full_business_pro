from decimal import Decimal
from datetime import timedelta
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Sum, Count
from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone
from datetime import datetime
from apps.frontdesk.models import FolioEntry
from apps.rooms.models import Room
from .models import Expense, ExpenseCategory, CashierShift, NightAudit
from .forms import ExpenseForm, ExpenseCategoryForm, ShiftOpenForm

MANAGEMENT_ROLES = ('super_admin','manager','accountant')
def can_manage(user):
    return (
        user.is_superuser
        or getattr(user,'role','') in MANAGEMENT_ROLES
        or user.has_permission_code('finance.record_expense')
        or user.has_permission_code('finance.process_payment')
    )

def money_sum(queryset, field='amount'):
    return queryset.aggregate(total=Sum(field))['total'] or Decimal('0.00')

@login_required
def finance_dashboard(request):
    today = timezone.localdate(); month_start = today.replace(day=1)
    entries = FolioEntry.objects.filter(created_at__date=today)
    month_entries = FolioEntry.objects.filter(created_at__date__gte=month_start, created_at__date__lte=today)
    expenses_today = Expense.objects.filter(expense_date=today,status='approved')
    expenses_month = Expense.objects.filter(expense_date__gte=month_start,expense_date__lte=today,status='approved')
    charges_today = money_sum(entries.filter(entry_type='charge'))
    collections_today = money_sum(entries.filter(entry_type='payment'))
    month_charges = money_sum(month_entries.filter(entry_type='charge'))
    month_collections = money_sum(month_entries.filter(entry_type='payment'))
    context = {
        'today':today,'charges_today':charges_today,'collections_today':collections_today,
        'expenses_today':money_sum(expenses_today),'month_charges':month_charges,
        'month_collections':month_collections,'expenses_month':money_sum(expenses_month),
        'pending_expenses':Expense.objects.filter(status='pending').count(),
        'open_shifts':CashierShift.objects.filter(status='open').count(),
        'latest_audits':NightAudit.objects.order_by('-business_date')[:7],
        'net_today':collections_today-money_sum(expenses_today),
    }
    return render(request,'finance/dashboard.html',context)

@login_required
def expense_list(request):
    qs = Expense.objects.select_related('category','created_by','approved_by')
    status = request.GET.get('status','')
    if status in dict(Expense.STATUS): qs=qs.filter(status=status)
    return render(request,'finance/expenses.html',{'expenses':qs,'status':status,'can_manage':can_manage(request.user),'status_choices':Expense.STATUS})

@login_required
def expense_create(request):
    form=ExpenseForm(request.POST or None)
    if request.method=='POST' and form.is_valid():
        expense=form.save(commit=False); expense.created_by=request.user
        expense.status='approved' if can_manage(request.user) else 'pending'
        if expense.status=='approved': expense.approved_by=request.user; expense.approved_at=timezone.now()
        expense.save(); messages.success(request,'Expense recorded.' + (' Approved.' if expense.status=='approved' else ' Awaiting management approval.'))
        return redirect('expense_list')
    return render(request,'finance/expense_form.html',{'form':form})

@login_required
@transaction.atomic
def expense_approve(request,pk):
    if request.method!='POST' or not can_manage(request.user):
        messages.error(request,'You are not authorized to approve expenses.')
        return redirect('expense_list')
    expense=get_object_or_404(Expense.objects.select_for_update(),pk=pk)
    if expense.status!='pending': messages.warning(request,'Only pending expenses can be approved.')
    else:
        expense.status='approved'; expense.approved_by=request.user; expense.approved_at=timezone.now()
        expense.save(update_fields=['status','approved_by','approved_at'])
        messages.success(request,'Expense approved.')
    return redirect('expense_list')

@login_required
def cashier(request):
    shifts=CashierShift.objects.select_related('cashier').order_by('-opened_at')[:50]
    current=CashierShift.objects.filter(cashier=request.user,status='open').first()
    return render(request,'finance/cashier.html',{'shifts':shifts,'current':current})

@login_required
def shift_open(request):
    if CashierShift.objects.filter(cashier=request.user,status='open').exists():
        messages.warning(request,'You already have an open cashier shift.'); return redirect('cashier')
    form=ShiftOpenForm(request.POST or None)
    if request.method=='POST' and form.is_valid():
        shift=form.save(commit=False); shift.cashier=request.user; shift.save()
        messages.success(request,'Cashier shift opened.'); return redirect('cashier')
    return render(request,'finance/shift_open.html',{'form':form})

@login_required
@transaction.atomic
def shift_close(request,pk):
    shift=get_object_or_404(CashierShift.objects.select_for_update(),pk=pk)
    if request.method!='POST' or (shift.cashier_id!=request.user.id and not can_manage(request.user)):
        messages.error(request,'You cannot close this cashier shift.'); return redirect('cashier')
    if shift.status!='open': messages.warning(request,'This shift is already closed.'); return redirect('cashier')
    try: closing=Decimal(request.POST.get('closing_cash',''))
    except Exception: messages.error(request,'Enter a valid closing cash amount.'); return redirect('cashier')
    if closing<0: messages.error(request,'Closing cash cannot be negative.'); return redirect('cashier')
    payments=FolioEntry.objects.filter(entry_type='payment',payment_method='cash',created_at__gte=shift.opened_at,created_at__lte=timezone.now())
    refunds=FolioEntry.objects.filter(entry_type='refund',payment_method='cash',created_at__gte=shift.opened_at,created_at__lte=timezone.now())
    expected=shift.opening_float+money_sum(payments)-money_sum(refunds)
    shift.closing_cash=closing; shift.expected_cash=expected; shift.variance=closing-expected
    shift.status='closed'; shift.closed_at=timezone.now(); shift.save()
    messages.success(request,f'Shift closed. Cash variance: ₦{shift.variance:,.2f}.')
    return redirect('cashier')

@login_required
def night_audit(request):
    date_text=request.GET.get('date','')
    try: business_date=datetime.strptime(date_text,'%Y-%m-%d').date() if date_text else timezone.localdate()-timedelta(days=1)
    except ValueError: business_date=timezone.localdate()-timedelta(days=1)
    audit=NightAudit.objects.filter(business_date=business_date).first()
    entries=FolioEntry.objects.filter(created_at__date=business_date)
    room_revenue=money_sum(entries.filter(entry_type='charge',description__icontains='room'))
    total_charges=money_sum(entries.filter(entry_type='charge'))
    collections=money_sum(entries.filter(entry_type='payment'))
    expenses=money_sum(Expense.objects.filter(expense_date=business_date,status='approved'))
    occupied=Room.objects.filter(status='occupied',is_active=True).count()
    total_rooms=Room.objects.filter(is_active=True).count()
    if not audit:
        audit=NightAudit.objects.create(business_date=business_date,room_revenue=room_revenue,other_charges=total_charges-room_revenue,collections=collections,approved_expenses=expenses,occupied_rooms=occupied,total_active_rooms=total_rooms,prepared_by=request.user)
    elif audit.status=='open':
        audit.room_revenue=room_revenue; audit.other_charges=total_charges-room_revenue; audit.collections=collections
        audit.approved_expenses=expenses; audit.occupied_rooms=occupied; audit.total_active_rooms=total_rooms
        audit.save()
    return render(request,'finance/night_audit.html',{'audit':audit,'can_manage':can_manage(request.user)})

@login_required
@transaction.atomic
def night_audit_close(request,pk):
    audit=get_object_or_404(NightAudit.objects.select_for_update(),pk=pk)
    if request.method!='POST' or not can_manage(request.user):
        messages.error(request,'Only finance management can close a night audit.'); return redirect('night_audit')
    if audit.status=='closed': messages.warning(request,'This night audit is already closed.')
    else:
        audit.status='closed'; audit.closed_by=request.user; audit.closed_at=timezone.now()
        audit.closing_notes=request.POST.get('closing_notes','')[:2000]; audit.save()
        messages.success(request,'Night audit closed and snapshot locked.')
    return redirect('night_audit')
