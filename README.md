# EventSpace — Event Management Platform

**EventSpace** is a Django-based web application designed to manage events, organizers, registrations, tickets, and reviews in one platform.

## Navigation

- [Project Overview](#project-overview)
- [Technology Stack](#technology-stack)
- [Project Structure](#project-structure)
- [Team Responsibilities](#team-responsibilities)
- [Installation](#installation)
- [Development Checklist](#development-checklist)

## Project Overview

EventSpace allows users to:
- Register and authenticate using email.
- Create and manage events.
- Browse events by category and venue.
- Register for events and receive tickets.
- Submit reviews and receive organizer replies.

## Technology Stack

- Python
- Django
- Django REST Framework
- PostgreSQL / SQLite
- JWT Authentication

## Project Structure

| Application | Models | Responsibility |
|---|---|---|
| `auths` | User, UserProfile, Organization | Authentication and organizations |
| `categories` | Category | Event categorization |
| `venues` | Venue | Event locations |
| `events` | Event, EventImage, EventSchedule | Event management |
| `registrations` | Registration, Ticket | Registrations and tickets |
| `reviews` | Review, ReviewReply | Reviews and replies |

**Architecture:** 6 Django applications and 12 models.

## Team Responsibilities

| Team Member | Application / Responsibility |
|---|---|
| Azamat | Project structure and `auths` |
| Merey | `categories` and `venues` |
| Ylgar | `events` |
| Akzhol | `reviews` |
| Yerasyl | `registrations` |

## Installation

### 1. Clone the repository

```bash
git clone https://github.com/yeahmerey/event-space.git
cd event-space
```

### 2. Create and activate virtual environment

```bash
python -m venv .venv
```

Windows:

```powershell
.venv\Scripts\activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure environment variables

Create a `.env` file in the project root:

```env
EVENT_SECRET_KEY=your-secret-key
EVENT_ENV_ID=local
```

### 5. Apply migrations

```bash
python manage.py migrate
```

### Start Redis

```bash
docker compose up -d
```

### Start Celery (two separate terminals)

```bash
celery -A settings worker -l info --pool=solo
celery -A settings beat -l info
```

### 6. Create administrator

```bash
python manage.py createsuperuser
```

### 7. Start development server

```bash
python manage.py runserver
```

Open:

- API: http://127.0.0.1:8000/api/
- Admin: http://127.0.0.1:8000/admin/

## Project Information

**Project:** EventSpace  
**Course:** Django Application  
**Repository:** [github.com/yeahmerey/event-space](https://github.com/yeahmerey/event-space)