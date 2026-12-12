# Full Business Pro – Hotel Booking & Management System

Django + SQLite starter implementation with a custom hotel operations interface. Django Admin is retained only as an optional developer maintenance endpoint; day-to-day operations use the custom dashboard.

## Included in this build
- Custom staff login and role field on the user model
- Custom dashboard with live room and reservation counts
- Room categories and room inventory
- Guest and reservation creation with date-overlap checks
- Front desk check-in/check-out actions
- Public hotel landing page
- Responsive Bootstrap 5 interface

## Setup (Windows PowerShell)
```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```
Open http://127.0.0.1:8000/ for the public website and http://127.0.0.1:8000/accounts/login/ for staff sign-in.

After signing in, create room categories at `/rooms/categories/`, add rooms at `/rooms/new/`, and create reservations at `/bookings/new/`.

## Important production notes
- SQLite is appropriate for development and prototypes, but it does not provide effective row-level locking for concurrent reservation operations. Availability checks and transactions reduce errors but cannot guarantee race-free bookings under simultaneous writes. Use PostgreSQL (or another database with effective row locking) for production.
- Online payment collection is not integrated. Do not mark a booking paid based on a selected payment method; integrate and verify a payment provider webhook before confirming payment.
- Verify RBAC configuration, backups, email delivery, HTTPS and deployment hardening before live use.
- Set a strong `DJANGO_SECRET_KEY`, `DJANGO_DEBUG=False`, and explicit `DJANGO_ALLOWED_HOSTS` in production.

## Reservation Management

The custom reservation interface is available under `/bookings/`. It includes property-scoped reservation search and detail pages, date-based availability, daily/weekly/monthly calendars, waitlists, group allocations with per-room guests and deposit/discount handling, corporate customers and negotiated rates, direct-billing invoices and credit-limit checks, configurable reservation policies and payment methods, folio payments/refunds, and audit records. Reservation prices are snapshotted when created; changing a room rate does not rewrite existing reservations. Date overlap uses checkout-exclusive ranges, so one guest may check out on the date another checks in.

Apply existing schema migrations with `python manage.py migrate`; do not recreate or reset migrations or the development database.

## Front Desk Operations (implemented)

The front-desk module includes a visual room rack, check-in/check-out workflow, guest folios, payments and charges, printable payment receipts, room transfers, room status history, and housekeeping tasks automatically created at checkout.

After updating the project, apply migrations and run the server:

```bash
python manage.py migrate
python manage.py runserver
```

Staff routes: `/frontdesk/room-rack/`, `/frontdesk/housekeeping/`, `/frontdesk/folio/<booking-id>/`.

Note: this is an operational implementation. Before production deployment, add a manager-authorized checkout override, formal refund approval, comprehensive audit review, payment gateway verification, and concurrency testing on the target database.
