# Jan Seva Health Care — Phase 8 clinic administration dashboard

Jan Seva Health Care's verified clinic information includes its English and Hindi name, operating hours (7 AM–7 PM), five doctor profiles, qualifications, experience and ₹500 consultation fee per doctor. Doctor-specific working days, slot durations, breaks, holidays and leave are configurable in Django Admin. A blank schedule duration uses `APPOINTMENT_DEFAULT_SLOT_DURATION_MINUTES` (30 minutes by default); staff must configure each doctor's actual working days and hours before slots are offered. Appointment requests remain pending until confirmed by clinic staff. Unconfirmed contact details, service categories and doctor photographs are not presented as verified.

## Project architecture

```text
config/                 Django settings, root URLs, ASGI and WSGI
core/                   Homepage, database-backed catalogs, URLs and tests
accounts/models.py                 Custom ClinicUser and PatientProfile
accounts/forms.py                  Patient registration, login and profile validation
accounts/views.py                  Activation, password, dashboard and notification flows
accounts/decorators.py             Patient-only view access control
accounts/urls.py                   Patient account routes
doctors/models.py                  Doctor profiles, recurring schedules, breaks and leave
services/models.py                 Service, lab tests, packages and departments
services/lab_import.py             Safe, idempotent Excel catalogue importer
services/management/commands/      import_lab_catalogue management command
appointments/models.py             Appointment, schedule validation and overlap protection
appointments/forms.py               Booking form and patient appointment filters
enquiries/models.py                Separate LabEnquiry and MedicineEnquiry
dashboard/models.py                ClinicSettings, Notification and WebsiteContent
dashboard/views.py                 Staff dashboard analytics and private CSV reports
dashboard/decorators.py             Staff role and dashboard permission enforcement
dashboard/forms.py                  Validated appointment report filters
dashboard/urls.py                   Clinic dashboard and report routes
*/admin.py                         Admin screens for clinic data
core/management/commands/
  seed_clinic_data.py              Idempotent clinic, doctor and service category seed
*/migrations/                      Versioned database schema
templates/
  base.html                        Shared shell and responsive stylesheets
  components/navbar.html           Responsive Bootstrap navigation
  components/footer.html           Clinic contact and sharing links
  components/messages.html         Accessible Django feedback messages
  components/doctor_card.html      Reusable doctor profile card
  components/service_card.html     Reusable service category card
  components/enquiry_form.html     Reusable CSRF-protected enquiry form
  core/home.html                   Clinic landing page sections
  doctors/list.html               Searchable doctor directory
  doctors/detail.html             Doctor qualifications, fees and schedule
  services/list.html              Searchable service directory
  services/detail.html            Service details and related doctors
  services/lab_catalog.html       Searchable lab test and package catalogue
  services/lab_test_detail.html   Verification-aware individual test details
  services/lab_package_detail.html Verification-aware package contents
static/css/site.css                Phase 1 visual styles
static/css/premium.css             Phase 2 design system and responsive layout
static/css/catalog.css             Responsive doctor/service catalog styles
static/css/lab-catalog.css         Responsive diagnostic catalogue styles
static/images/janseva-logo.jpeg   Original Jan Seva Health Care logo
static/images/doctors/             Placeholder illustrations (not doctor photographs)
templates/accounts/                Accessible patient account and email templates
static/css/accounts.css            Responsive patient portal styles
templates/accounts/profile.html    Patient dashboard and appointment summary
templates/accounts/notifications.html  Owner-scoped patient notifications
templates/components/patient_sidebar.html  Responsive patient portal navigation
static/css/patient-dashboard.css   Responsive dashboard, sidebar and notification styles
enquiries/migrations/              Enquiry schema and data-preserving split migration
media/doctors/                     Doctor image uploads
media/services/                    Service image uploads
media/patients/profiles/           Uploaded patient profile photos
.env.example            MySQL environment-variable template
requirements.txt        Django, mysqlclient, openpyxl, Pillow and python-dotenv
manage.py               Django command-line entry point
```

The project is configured for MySQL through environment variables. Keep the existing database and custom user model; apply the new migrations and run `seed_clinic_data` to safely add or update the clinic profiles and the eight confirmed service categories. The command creates categories by name only, leaving descriptions, fees, images, and doctor links for clinic staff to configure. It does not create, delete or modify patient or appointment records and does not create doctor schedules. Never reset a database or point the project at a live database without a backup and migration plan.

The custom `ClinicUser` inherits Django's authentication and password hashing. Patient profiles store contact/profile fields only; no medical-history fields are defined. Enquiry forms save contact details and consent locally. The seed command creates no patient or appointment rows. Doctor and service image fields accept JPG/JPEG/PNG/WEBP uploads. A neutral placeholder is shown until verified clinic photographs and service images are uploaded; no illustration is presented as a real doctor's photo.

## Windows 11 / PowerShell quick start

Run commands from the project directory:

```powershell
# 1. Confirm Python and pip are available
py --version
py -m pip --version

# 2. Create the requested isolated environment
py -m venv venv

# 3. Activate it in PowerShell
.\venv\Scripts\Activate.ps1

# 4. Install project dependencies inside venv
python -m pip install --upgrade pip
python -m pip install -r requirements.txt

# 5. Create a local environment file (ignored by Git)
Copy-Item .env.example .env
```

`py -m venv venv` creates a project-local Python environment. `Activate.ps1` updates this PowerShell window's PATH so `python` and `pip` point to `venv`. `requirements.txt` installs Django, the MySQL driver (`mysqlclient`), Pillow (image handling), and python-dotenv (`.env` loading).

To run tests locally without MySQL, set `.env` to a separate SQLite database:

```dotenv
DJANGO_SECRET_KEY=replace-with-a-private-random-value
DJANGO_DEBUG=True
DJANGO_ALLOWED_HOSTS=127.0.0.1,localhost
DB_ENGINE=django.db.backends.sqlite3
DB_NAME=db_phase3.sqlite3
```

For MySQL, start MySQL Server, create a UTF-8 database, and set the MySQL values in `.env`. Use your local MySQL account's password in `.env` only; do not put it in source code or commit it.

```dotenv
DB_ENGINE=django.db.backends.mysql
DB_NAME=janseva_clinic
DB_USER=root
DB_PASSWORD=your-local-mysql-password
DB_HOST=127.0.0.1
DB_PORT=3306
```

Create the schema from the MySQL client (you will be prompted for the MySQL password):

```powershell
mysql -u root -p -e "CREATE DATABASE janseva_clinic CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;"
```

In the MySQL `.env`, set `DB_ENGINE=django.db.backends.mysql`. Then run:

```powershell
python manage.py check
python manage.py migrate
python manage.py showmigrations
python manage.py seed_clinic_data
```

The seeder creates missing clinic profiles and service categories, sets the initial fee to ₹500 and clinic hours to 7 AM–7 PM, and does not create, delete or modify patients or appointments. Existing doctor and service records are treated as clinic-admin-managed and preserved on rerun; use `--force` only to reapply the supplied doctor and clinic profile facts. It preserves photographs and doctor account links and creates no schedules.

Never commit `.env` or use development credentials in production. For production set `DJANGO_DEBUG=False`, a private random `DJANGO_SECRET_KEY`, the actual `DJANGO_ALLOWED_HOSTS`, and HTTPS.

## Migrate, test and run

With `venv` active:

```powershell
python manage.py check
python manage.py migrate
python manage.py test
python manage.py seed_clinic_data
python manage.py runserver
```

Expected key output (Django version, migration list and test timing may differ):

```text
System check identified no issues (0 silenced).
...
Ran 101 tests
OK
Starting development server at http://127.0.0.1:8000/
```

Open `http://127.0.0.1:8000/`. Stop the local development server with `Ctrl+C`. Create an administrator with `python manage.py createsuperuser`, then sign in at `/admin/` to manage clinic models and review enquiries, or open `/clinic-admin/` for the clinic analytics dashboard. Superusers can access the dashboard; other staff need the appropriate role and `view_clinic_dashboard` permission.

## Common Windows setup errors

- **`py` is not recognized:** install Python from python.org and enable the Python Launcher / “Add Python to PATH”, then reopen PowerShell. `python --version` is an alternative if `python` resolves to the desired installation.
- **`Activate.ps1 cannot be loaded because running scripts is disabled`:** for this PowerShell process only, run `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass`, then `.\venv\Scripts\Activate.ps1`. Alternatively call `.\venv\Scripts\python.exe` directly without activation.
- **`No module named django`:** activate `venv` and run `python -m pip install -r requirements.txt`; use `python -m pip` so pip targets the active interpreter.
- **`No module named openpyxl`:** run the server with `.\venv\Scripts\python.exe manage.py runserver`, or install dependencies into the interpreter you selected with `python -m pip install -r requirements.txt`. Excel import requires the declared `openpyxl` dependency; ordinary server startup does not.
- **`mysqlclient` build / Visual C++ error:** use a supported 64-bit Python and current pip (`python -m pip install --upgrade pip`). This project declares a Windows wheel-capable `mysqlclient` version for supported Python versions. If no compatible wheel exists for the selected Python, install the Microsoft C++ Build Tools or use a compatible Python version; don't put database credentials in source files.
- **`Can't connect to MySQL server` / error 2003:** MySQL is not running or host/port is wrong. Start MySQL and verify `.env`; SQLite is available for local checks as shown above.
- **MySQL `Access denied` / error 1045 or unknown database / error 1049:** check `DB_USER`, `DB_PASSWORD`, `DB_NAME`, and create the database in MySQL before `migrate`.
- **Port 8000 already in use:** run `python manage.py runserver 8001` and open `http://127.0.0.1:8001/`.

## Manual page and interaction verification

1. Start `python manage.py runserver`.
2. Visit `http://127.0.0.1:8000/` and confirm active doctor and service records populate the home-page sections.
3. Use the navbar's Doctors and Services links to open the full directories. Try searches, the specialization filter and the related-doctor filter. Open detail pages for schedule, fee and related-profile details.
4. Confirm all five actual doctor cards, the original clinic logo, ₹500 consultation fees, 7 AM–7 PM hours and clearly labeled no-photo placeholders render.
5. Submit a lab or medicine enquiry with valid fields and the consent checkbox. The form redirects to its section and shows a confirmation. It stores a record in SQLite/MySQL; it does not send an email or WhatsApp message.
6. Submit an invalid phone number or omit consent. The page returns validation errors and does not create an enquiry record.
7. Contact and WhatsApp buttons appear only when clinic staff configure contact details. Do not send sensitive or emergency information through enquiry forms.
8. Resize to a mobile viewport and verify the hamburger opens/closes, cards stack, forms remain usable, and the floating WhatsApp control does not cover important content.
9. Run `python manage.py test`; tests cover patient authentication/profile flows, dashboard statistics and data ownership, notification access/read actions, appointment filtering/booking/cancellation/receipts, clinic admin permissions and reports, catalog/admin behavior, enquiries and the clinic data seeder.

## Phase 4 — patient account flows

| Page / action | Route |
| --- | --- |
| Patient registration | `/accounts/register/` |
| Patient login | `/accounts/login/` |
| Email activation | `/accounts/activate/<uid>/<token>/` |
| Patient dashboard | `/accounts/profile/` |
| Edit profile and optional photo | `/accounts/profile/edit/` |
| Change password | `/accounts/password/change/` |
| Patient notifications | `/accounts/notifications/` |
| Appointment history, search and date/status filters | `/appointments/` |
| Appointment detail and cancellation | `/appointments/<id>/` |
| Download receipt (HTML) | `/appointments/<id>/receipt/download/` |
| Request a password reset | `/accounts/password/reset/` |
| Django admin (staff only) | `/admin/` |

Registration creates an inactive patient account and a patient profile, stores the password with Django's password hasher, and sends an activation link. In local `DEBUG=True`, Django's console email backend prints activation/reset messages in the `runserver` terminal. Follow the printed link in a browser to activate the account. In production, configure a real SMTP provider using the `EMAIL_*` settings in `.env`, use HTTPS, set `DJANGO_DEBUG=False`, and secure the environment file. Do not use the example SMTP values or treat the configured email sender as a real clinic address unless verified.

Manual account verification:

1. Run `python manage.py migrate` and `python manage.py runserver`.
2. Visit `/accounts/register/`, register with a valid email and mobile number, and confirm the account remains inactive before activation.
3. Copy the activation link printed by Django in the server terminal and open it. Sign in at `/accounts/login/` with either the email address or username.
4. Open `/accounts/profile/`, update contact details and optionally upload a JPG, PNG, or WebP profile photo. Email is intentionally not editable here; changing a verified login email should require a separate re-verification flow.
5. Test `/accounts/password/reset/` and `/accounts/password/change/`; in development, reset links are printed in the terminal.
6. Confirm patient accounts are redirected away from `/admin/`, non-patients receive a forbidden response from patient-only profile/password-change views, and logout is a CSRF-protected POST.

The patient dashboard reads appointment and notification records from the current user's own account. Appointment history filters are validated server-side; invalid filters do not fall back to exposing the unfiltered list. Notification listing and read actions are scoped to the logged-in user. Admin appointment status actions create patient notifications. The HTML receipt download is a standalone file that can be printed or saved as PDF from the browser. Profile images are validated as image files and stored under `MEDIA_ROOT`; do not upload medical documents or sensitive health information.

## Phase 5 — doctor and service management

| Page / action | Route |
| --- | --- |
| Active doctor directory, search and specialization filter | `/doctors/` |
| Doctor profile and active schedule | `/doctors/<slug>/` |
| Active medical service directory, search and doctor filter | `/services/` |
| Service detail and related doctor profiles | `/services/<slug>/` |
| Doctor and schedule administration | `/admin/doctors/doctor/` |
| Service administration | `/admin/services/service/` |
| Schedule administration | `/admin/doctors/doctorschedule/` |

Public pages query active Doctor, DoctorSchedule and Service rows from the database. The home-page cards and full directories share those same doctor records. Search covers doctor name, qualification, specialization and linked services; the doctor filter is populated from specialties entered by clinic staff. Service filtering uses the active doctors linked to each service. Inactive doctors/services are excluded from public availability.

In Django Admin, authorized clinic staff can manage doctor profiles and fees, clinic operating hours, recurring working days, slot durations, schedule breaks, holidays and leave. Blank durations use the configurable `APPOINTMENT_DEFAULT_SLOT_DURATION_MINUTES` setting (default 30; allowed range 5–240). Doctor deletion is protected when appointments reference that doctor. Appointment overlap validation and the database unique-slot constraint prevent double booking.

To try the catalogs:

1. Run `python manage.py migrate`, then `python manage.py seed_clinic_data` to add the five clinic doctor profiles, eight service categories and clinic hours.
2. Start the server and open `/doctors/` or `/services/`; detail URLs are available by selecting a card. Search terms and filters are submitted with GET and can be bookmarked.
3. Sign into `/admin/` as an authorized staff account. Configure each doctor's confirmed working days and times, slot duration, breaks and any date-specific holidays or leave. Upload approved doctor photographs when provided.
4. Add or edit a service description, fee and image. Link related doctors from the doctor's Services selector. The service detail page reflects these database relationships.
5. Toggle `Active` to remove a doctor, service or schedule from public availability without deleting its record. Re-enable it to publish it again.

### Doctor portraits

Doctor profiles use an optional `ImageField` stored under `media/doctors/`; no database migration or media-setting change is needed. Five distinct, licensed illustrative stock portraits are assigned to the existing records. They are not photographs of these doctors, and the public cards and profile pages disclose that. Their source and license information is in [`media/doctors/ATTRIBUTION.txt`](./media/doctors/ATTRIBUTION.txt).

| Filename | Existing doctor record |
| --- | --- |
| `doctor_jayshankar.jpg` | Dr. Jayshankar PD. Gupta |
| `doctor_amitesh.jpg` | Dr. Amitesh Chaudhary |
| `doctor_yugun.jpg` | Major Dr. Yugun Prakash Singh |
| `doctor_nidhi.jpg` | Dr. Nidhi More |
| `doctor_megha.jpg` | Dr. Megha Saha |

Replace an image through its matching existing record at `/admin/doctors/doctor/`; Django stores replacement files under `media/doctors/`. Keep the stock-photo disclosure unless the clinic supplies actual doctor photographs and has permission to publish them.

### Verify the database

These commands print the backend and counts, never database credentials:

```powershell
python manage.py shell -c "from django.db import connection; print('Database backend:', connection.vendor); print('Database name:', connection.settings_dict['NAME']); connection.ensure_connection()"
python manage.py shell -c "from accounts.models import ClinicUser, PatientProfile; from appointments.models import Appointment; from dashboard.models import ClinicSettings; from doctors.models import Doctor, DoctorSchedule; from enquiries.models import LabEnquiry, MedicineEnquiry; from services.models import Service; print('users:', ClinicUser.objects.count(), 'patients:', PatientProfile.objects.count(), 'doctors:', Doctor.objects.count(), 'services:', Service.objects.count(), 'schedules:', DoctorSchedule.objects.count(), 'appointments:', Appointment.objects.count(), 'lab enquiries:', LabEnquiry.objects.count(), 'medicine enquiries:', MedicineEnquiry.objects.count(), 'clinic settings:', ClinicSettings.objects.count())"
```

After seeding, expect five clinic doctor records at ₹500 each, clinic hours 7 AM–7 PM, and no new schedules, patients or appointments. Enquiry counts depend on form submissions. For MySQL verification, the first command must print `Database backend: mysql`; if it reports `sqlite`, check the active `.env` and restart the shell/server.

## Phase 8 — clinic admin dashboard

| Page / action | Route |
| --- | --- |
| Clinic analytics dashboard | `/clinic-admin/` |
| Appointment CSV report | `/clinic-admin/reports/appointments/` |
| Django Admin management | `/admin/` |

The custom dashboard shows appointment analytics, the current day's appointments, recent Django Admin activity, and links to management modules. Django Admin provides CRUD, search, pagination, status/date filters, and delete confirmation on clinic records; enquiries are created through public forms, not fabricated in the admin. Website content is editable through Django Admin under Website content; clinic name, address, phones, and opening hours are managed under Clinic settings. Active content replaces matching homepage copy; empty or inactive content keeps the safe default copy.

Dashboard access requires an authenticated staff user with the ADMIN or STAFF role and `dashboard.view_clinic_dashboard`. Superusers bypass the custom permission. Individual metrics and module links are permission-gated; patient names in today's schedule require `accounts.view_patientprofile`. The appointment CSV requires `appointments.view_appointment`, accepts optional date/status filters, and deliberately omits patient names, email, phone, and appointment reason. Formula-like text cells are escaped for spreadsheet safety. Download reports only on authorized staff accounts and handle exported patient-related data according to clinic policy.

To grant a non-superuser staff member access, assign `is_staff`, set their clinic role to STAFF or ADMIN, then grant `view_clinic_dashboard` and only the model view/change permissions needed for their work in Django Admin. Avoid broad patient permissions unless they are necessary.

The focused and full test suites verify dashboard access denial, permission-scoped analytics, CSV filtering/privacy and formula escaping, CMS/settings CRUD, audit activity, and homepage rendering of clinic settings/content. Run `python manage.py test` to execute the complete suite.

## Phase 9 — diagnostic laboratory catalogue

The public catalogue is available at `/lab-services/`; individual tests and packages have detail pages. The existing `/services/` medical service directory remains unchanged. Catalogue enquiries are saved as `LabEnquiry` records and are not confirmed bookings.

Import or update a DOS workbook from PowerShell after applying migrations:

```powershell
python manage.py migrate
python manage.py import_lab_catalogue --file "C:\Users\ASUS\OneDrive\Desktop\DOS_Data (1).xlsx"
```

The original workbook is read without modification and remains available at its source path. Re-running the command updates source data by normalized test code and package ID; identical records are skipped. The summary reports rows read and imported, updated, skipped and failed tests/packages. Invalid records are reported; any failed records make the command exit unsuccessfully. Updated source details invalidate prior verification and clear the public price/availability. The admin import form is also linked from **Django Admin → Lab tests → Import Excel catalogue**.

Rows marked `deptname=PACKAGE` are imported as packages. Other rows are grouped by test code and their original Excel rows are preserved in each record. Only source rows with `packageid=0` are initially marked independently bookable; tests that appear only inside packages remain package contents. The source centre is retained as `SL SAHARSA`; source category codes remain unchanged and are not interpreted.

Imported tests and packages are unverified drafts. Their names/codes and package contents may be browsed, but prices, availability, sample instructions, processing/turnaround details, and in-house/outsourced information remain hidden until an authorized clinic administrator verifies them. Enter a public price in the separate `price` field only after clinic confirmation; source `Rate` and `Rate1` values are retained separately with their original rows. WhatsApp links use the configured clinic contact and are omitted when no number is set.

Only staff with the required Django Admin add/change permissions for lab tests, packages and departments (or a superuser) can upload a workbook. Clinic administrators can edit catalogue items, departments, verification/availability, package contents, outsource details and lab enquiry status in Django Admin. To verify the catalogue UI and behavior, run `python manage.py test`; responsive layout is provided by `static/css/lab-catalog.css`.

## Next phases

1. **Phase 1 — complete:** Django setup, environment configuration, app boundaries and homepage scaffold.
2. **Phase 2 — complete:** premium landing page, reusable components, stock-style illustrations and persisted enquiries.
3. **Phase 3 — complete:** MySQL-compatible ORM models, custom user model, validation, indexes, constraints, admin and clinic seed.
4. **Phase 4 — complete:** patient registration/activation, authentication, password recovery, profile screens and patient-only permissions.
5. **Phase 5 — complete:** database-driven doctor/service catalogs, profiles/details, search/filter, image upload and admin management.
6. **Phase 6 — complete:** schedule-based appointment requests, unique-slot protection, patient history, cancellation, admin status actions and printable/downloadable HTML receipts.
7. **Phase 7 — complete:** patient dashboard statistics, upcoming appointments, recent activity, owner-scoped notifications, appointment search/date/status filters, responsive portal navigation, profile/password links and notification read actions.
8. **Phase 8 — complete:** clinic administration dashboard, permission-scoped analytics and private appointment CSV reports.
9. **Phase 9 — complete:** safe Excel import, verification-gated diagnostic tests and packages, responsive catalogue, saved lab enquiries and Django Admin management.
10. **Communications/operations — remaining:** verified WhatsApp/email delivery, Hindi/English switching, security and deployment validation.

Doctor qualifications, experience, fees and clinic operating hours are supplied for this clinic. Do not invent doctor photographs, doctor-specific schedules, service availability, or contact details. Staff must configure each doctor's confirmed working days and hours before patients can see slots; blank durations use the configured default.
