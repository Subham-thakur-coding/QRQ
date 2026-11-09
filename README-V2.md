# NetVibe QRQ V2.0.0

**Smart Queue Management & Staff Communication Platform**

NetVibe QRQ is a web-based queue management system designed for clinics, small businesses, and service-oriented organizations. It helps customers join queues, track tokens in real time, and enables staff to manage service operations efficiently.

V2.0.0 introduces an internal Staff Chat system with role-based access, group conversations, HR monitoring, and audit logging.

---

## What's New in V2.0.0

### 1. Internal Staff Chat

- Private direct messaging between eligible staff employees.
- Staff group conversations.
- Real-time message delivery using Django Channels and WebSockets.
- Individual online/offline presence.
- Message history and read receipts.
- Secure business-level conversation isolation.

### 2. HR Chat Management

- HR can create staff communication groups.
- HR can add and remove eligible staff members.
- HR is automatically included in groups they create.
- HR can send and receive messages in their groups.
- HR can monitor staff direct-message conversations in read-only mode.
- Monitoring and group-management actions are audit logged.

**Chat permissions:**

| Role | Chat access |
|---|---|
| STAFF | Direct messages and assigned group conversations |
| HR | Group management, group messaging, read-only DM monitoring |
| ADMIN | No chat access |
| OWNER | No chat access |
| CUSTOMER | No chat access |

HR cannot send messages in monitored staff direct conversations. Admin and Owner accounts do not have Staff Chat functionality.

### 3. Redis Connectivity Improvement

V2.0.0 includes an explicit Redis socket timeout configuration for the production Channels Redis layer to help prevent long-running Redis receive operations from failing due to the default socket timeout.

---

## Core Platform Features

### Queue Management
- Customer registration and login.
- QR-based service registration.
- Department and service selection.
- Automatic token generation.
- Live queue position and token tracking.
- Staff queue management.
- Call, accept, start, complete, and no-show actions.
- Live TV/LED queue display.

### Billing
- Invoice management.
- UPI QR payment support.
- Manual payment approval and rejection.
- PDF invoice availability according to payment status.

### Document Management
- Private customer document storage.
- PDF, JPG, and PNG support.
- File validation and size restrictions.
- Role-based document access.

### Escalation Management
- Customer issue reporting.
- Staff escalation handling.
- Admin and Owner escalation management.
- Claiming, updating, and audit tracking.

### Dashboards and Administration
- Customer, Staff, HR, Admin, and Owner dashboards.
- Role-based access control.
- Business and department management.
- Queue analytics and operational monitoring.
- Audit logging.

---

## Technology Stack

| Component | Technology |
|---|---|
| Backend | Python, Django |
| Database | PostgreSQL |
| Real-time communication | Django Channels |
| WebSocket server | Daphne |
| Production channel layer | Redis / channels-redis |
| Frontend | HTML, JavaScript, Tailwind CSS |
| UI framework | Tailwind CSS |
| PDF generation | ReportLab |
| QR generation | Python QR Code library |
| Image processing | Pillow |

---

## Installation

For the original project setup, dependency installation, database configuration, and environment variables, refer to the main [README.md](README.md).

### Important V2 configuration

Production real-time functionality requires a working Redis service.

Set the `REDIS_URL` environment variable to your Redis connection URL in the production environment.

The application uses an in-memory Channels layer during local development when `DEBUG=True`, and Redis when `DEBUG=False`.

Do not commit database credentials, Redis URLs, secret keys, or other environment secrets to GitHub.

### Run locally

Activate your virtual environment and run:

```powershell
python manage.py migrate
python manage.py check
python manage.py runserver
```

Build frontend assets when required:

```powershell
npm.cmd run css:build
```

---

## Production Demo

**Live Demo:** https://qrq-demo.onrender.com

**GitHub Repository:** https://github.com/Subham-thakur-coding/QRQ

The demo is intended for evaluation and testing. Access and available functionality may depend on the configured user role and demo data.

---

## Version History

| Version | Description |
|---|---|
| V1.0.0 | Initial release with real-time queue management and connectivity |
| V2.0.0 | Internal Staff Chat, HR group management, read-only DM monitoring, audit logging, and Redis connectivity improvement |

---

## Security Notes

- Access is controlled by application roles and business membership.
- Staff conversations are restricted to eligible users.
- HR monitoring of direct messages is read-only.
- Monitoring and group-management actions are audit logged.
- Customer documents use private storage and access restrictions.
- Production deployments should use secure environment variables and a properly configured Redis service.

---

**NetVibe QRQ V2.0.0**

*Smarter Queues. Better Coordination. Connected Teams.*