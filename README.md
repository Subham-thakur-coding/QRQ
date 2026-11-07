# NetVibe QRQ

### Queue & Token Management System

NetVibe QRQ is a web-based queue and token management system designed to help businesses organize customer visits, manage service queues, and improve the customer experience through real-time updates.

The platform provides dedicated interfaces for customers, staff, and TV queue displays, helping everyone stay synchronized with the current queue.

**Production Demo:** https://qrq-demo.onrender.com

**Latest Release:** `v1.0.0`

---

## Features

### Customer Management
- Customer booking and token generation.
- Individual token tracking.
- Live queue position and status updates.
- Customer-facing dashboard.

### Staff Portal
- Staff queue management.
- Call the next customer.
- Manage customer queue statuses.
- Real-time queue synchronization.

### TV Queue Display
- Individual department queue display.
- Hospital-wide queue display.
- Automatic queue updates without manually refreshing the page.
- Dedicated display interfaces.

### Billing & Invoices
- Billing and payment management.
- UPI QR-based payment workflow.
- Manual payment verification.
- Invoice history and PDF invoices.

### Real-Time Connectivity — V1.0.0
- WebSocket-based real-time communication.
- Automatic WebSocket reconnection.
- HTTP polling fallback when WebSockets are unavailable.
- Connected, reconnecting, and disconnected status indicators.
- Automatic recovery when connectivity returns.
- Shared queue snapshots across customer, staff, and TV interfaces.

---

## Technology Stack

| Technology | Purpose |
|---|---|
| Python | Backend programming |
| Django | Web application framework |
| Django Channels | Real-time communication |
| WebSockets | Live queue updates |
| Redis | Real-time channel layer in production |
| Daphne | ASGI server |
| HTML, CSS, JavaScript | Frontend |
| Bootstrap | Responsive UI |
| Git & GitHub | Version control |
| Render | Production hosting |

---

## Project Structure

The project follows a modular Django application structure.

```text
QRQ/
├── config/
├── queues/
│   ├── consumers.py
│   ├── realtime.py
│   ├── snapshots.py
│   ├── staff_consumers.py
│   └── tv_consumers.py
├── visits/
├── templates/
│   ├── queues/
│   └── visits/
├── manage.py
├── requirements.txt
└── README.md
```

*Note: This is a simplified overview, not the complete project directory.*

---

## Installation & Local Development

### 1. Clone the repository

```bash
git clone https://github.com/Subham-thakur-coding/QRQ.git
cd QRQ
```

### 2. Create a virtual environment

```bash
python -m venv venv
```

### 3. Activate the environment

**Windows PowerShell:**

```powershell
.\venv\Scripts\Activate.ps1
```

### 4. Install dependencies

```bash
pip install -r requirements.txt
```

### 5. Configure environment variables

Create a local `.env` file and configure the environment variables required by `config/settings.py`.

Never publish your `.env` file, Django secret key, database credentials, or API keys.

### 6. Apply database migrations

```bash
python manage.py migrate
```

### 7. Start the development server

```bash
python manage.py runserver
```

Open:

```text
http://127.0.0.1:8000/
```

Make sure the required database and channel-layer services are configured for your local environment.

---

## Production Deployment

The production demo is hosted on Render.

Production uses an ASGI server with Daphne and a Redis-backed channel layer for real-time communication.

The configured Render start command is:

```bash
python manage.py migrate --noinput && daphne -b 0.0.0.0 -p $PORT config.asgi:application
```

Production environment variables and service configuration must be set through the hosting provider.

---

## Testing

The V1.0.0 release was tested with:

- 243 automated tests passed.
- Django system checks passed.
- Production WebSocket connectivity verified.
- Real-time queue updates verified.
- Reconnection and recovery behaviour tested.
- Queue connectivity across customer, staff, and TV interfaces tested.

---

## Release History

### V1.0.0 — November 7, 2026

**Real-Time Queue Connectivity Release**

- Improved real-time queue synchronization.
- Centralized queue broadcasting and snapshots.
- Added WebSocket reconnection handling.
- Added HTTP polling fallback.
- Added connection status indicators.
- Improved customer, staff, and TV queue interfaces.

See the [V1.0.0 release](https://github.com/Subham-thakur-coding/QRQ/releases/tag/v1.0.0).

---

## Future Development

Planned for a future major release:

- Internal staff-to-staff chat.
- HR-managed group conversations.
- Role-based communication permissions.
- Read receipts and conversation monitoring audit logs.

These features are not part of V1.0.0.

---

## Contributing

Contributions, suggestions, and bug reports are welcome.

Please open an issue to discuss significant changes before submitting a pull request.

---

## License

A license has not yet been specified. All rights are reserved unless a license is added to this repository.

---

**Developed as part of the NetVibe product ecosystem.**