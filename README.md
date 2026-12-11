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
python manage.py makemigrations accounts properties rooms bookings
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```
Open http://127.0.0.1:8000/ for the public website and http://127.0.0.1:8000/accounts/login/ for staff sign-in.

After signing in, create room categories at `/rooms/categories/`, add rooms at `/rooms/new/`, and create reservations at `/bookings/new/`.

## Important production notes
- SQLite is appropriate for development, prototypes and low-concurrency deployments. For a busy property with simultaneous front desk, restaurant and finance transactions, migrate to PostgreSQL before production.
- Online payment collection is not integrated. Do not mark a booking paid based on a selected payment method; integrate and verify a payment provider webhook before confirming payment.
- Review RBAC, add audit trails, backups, email delivery, automated tests, HTTPS and deployment hardening before live use.
- Set a strong `DJANGO_SECRET_KEY`, `DJANGO_DEBUG=False`, and explicit `DJANGO_ALLOWED_HOSTS` in production.

## Front Desk Operations (implemented)

The front-desk module includes a visual room rack, check-in/check-out workflow, guest folios, payments and charges, printable payment receipts, room transfers, room status history, and housekeeping tasks automatically created at checkout.

After updating the project, run:

```bash
python manage.py makemigrations frontdesk
python manage.py migrate
python manage.py runserver
```

Staff routes: `/frontdesk/room-rack/`, `/frontdesk/housekeeping/`, `/frontdesk/folio/<booking-id>/`.

Note: this is an operational starter implementation. Before production deployment, add a manager-authorized checkout override, formal refund approval, comprehensive audit review, payment gateway verification, and concurrency testing on the target database.
