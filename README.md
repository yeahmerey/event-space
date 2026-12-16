# EventSpace

EventSpace is a Django application for organizing events, booking seats and issuing tickets. Organizers publish events and check in attendees. Attendees can review completed events, and organizers can reply.

[Local setup](#local-setup) · [Redis and Celery](#redis-and-celery) · [JWT authentication](#jwt-authentication) · [API reference](#api-reference) · [Tests](#tests) · [Project structure](#project-structure)

## Local setup

Use Python 3.12, Git and Docker with the Compose plugin. The local environment uses SQLite. The Compose file starts Redis only. Run Django and Celery on the host.

### 1. Install dependencies

Run these commands in PowerShell. If you already have the project, start in the directory containing `manage.py` and skip the clone step.

```powershell
git clone https://github.com/yeahmerey/event-space.git
Set-Location event-space
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

On Linux or macOS, activate the environment with `source .venv/bin/activate`.

### 2. Configure the local environment

For a fresh checkout, create `.env` beside `manage.py`. The following command leaves an existing file untouched.

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
python -c "import secrets; print(secrets.token_urlsafe(50))"
```

Paste the generated value into `EVENT_SECRET_KEY` in `.env`. Keep the key private and stable between runs. Changing it invalidates existing JWTs. Commit only the template.

```dotenv
EVENT_ENV_ID=local
EVENT_SECRET_KEY=replace-with-the-generated-value
REDIS_HOST=127.0.0.1
REDIS_PORT=6379
REDIS_DB=1
```

### 3. Start Redis and prepare the database

```powershell
docker compose up -d redis
docker compose exec redis redis-cli ping
python manage.py check
python manage.py migrate
python manage.py help | Select-String "seed"
```

Redis should return `PONG`. The full demo requires all six commands below. Check the list before seeding.

| Order | Command | Records |
| --- | --- | --- |
| 1 | `seed_users` | Users, profiles and organizations |
| 2 | `seed_categories` | Categories |
| 3 | `seed_venues` | Venues |
| 4 | `seed_events` | Events, images and schedules |
| 5 | `seed_registrations` | Registrations and tickets |
| 6 | `seed_reviews` | Reviews and replies |

When all six commands are available, run the following on a local development database.

```powershell
python manage.py seed_all
```

The command runs the seeds in dependency order. Check that all 12 model counts are positive. To check for duplicates, run it again on the same database and compare the counts.

**Partial setup.** If `seed_all` reports missing commands such as `seed_events` or `seed_registrations`, the full demo is blocked. You can still run the available independent commands below and start the server. Reviews depend on completed events and attended registrations.

```powershell
python manage.py seed_users
python manage.py seed_categories
python manage.py seed_venues
```

### 4. Create a login and start Django

Create a local administrator with an email and password you control. Demo users created with unusable passwords cannot log in until a password is set.

```powershell
python manage.py createsuperuser
python manage.py runserver
```

Open [Admin](http://127.0.0.1:8000/admin/), [Events](http://127.0.0.1:8000/events/) or the [public categories API](http://127.0.0.1:8000/api/categories/v1/). Leave the server running and start the worker and scheduler below.

## Redis and Celery

Redis stores cached responses, rate limits, password reset codes and language preferences. It also serves as the Celery broker and result backend. A worker executes queued tasks. Beat publishes periodic tasks on schedule.

Open two more terminals in the project root. Activate the same virtual environment in each.

**Terminal 2 — worker on Windows**

```powershell
.\.venv\Scripts\Activate.ps1
python -m celery -A settings worker --loglevel=info --pool=solo
```

**Terminal 3 — scheduler**

```powershell
.\.venv\Scripts\Activate.ps1
python -m celery -A settings beat --loglevel=info
```

Run one Beat instance per schedule. The local console mail backend prints asynchronous emails in the worker terminal. To check delivery without waiting for a scheduled task, register a new local account and look for the welcome email.

| App | Periodic task | Schedule (UTC) |
| --- | --- | --- |
| auths | `remind_incomplete_profiles` | Monday at 09:30 |
| categories | `update_popular_categories` | Every 5 minutes |
| venues | `generate_venue_occupancy_report` | Daily at 09:00 |
| registrations | `send_event_reminders` | Daily at 10:00 |
| events | `complete_past_events` | Every 5 minutes |
| reviews | `ask_for_reviews_for_yesterdays_events` | Daily at 11:00 |

Check the worker with `python -m celery -A settings inspect registered`. Compare the task names with `settings/celery.py`. To confirm execution, match a Beat dispatch with a worker log showing the same task received and completed successfully.

Stop each foreground process with Ctrl+C. Stop Redis with `docker compose stop redis`.

## JWT authentication

Use `http://127.0.0.1:8000` as the base URL. Send JSON unless the endpoint accepts file uploads.

### Sign in from PowerShell

Use the account created during setup. The credential prompt asks for your email in the username field. The example keeps both tokens in memory.

```powershell
$base = "http://127.0.0.1:8000/api/auths/v1"
$credentials = Get-Credential -Message "Enter your EventSpace email and password"
$body = @{
    email = $credentials.UserName
    password = $credentials.GetNetworkCredential().Password
} | ConvertTo-Json

$login = Invoke-WebRequest -UseBasicParsing -Method Post -Uri "$base/users/login" -ContentType "application/json" -Body $body
$access = [string]$login.Headers["X-Access-Token"]
$refresh = [string]$login.Headers["X-Refresh-Token"]
$auth = @{ Authorization = "Bearer $access" }
Invoke-RestMethod -Uri "$base/users/me" -Headers $auth
```

In Postman, send `POST /api/auths/v1/users/login` with `email` and `password` in the JSON body. The response body contains user data. Open the response **Headers** tab to find the tokens.

| Response header | Lifetime | Use |
| --- | --- | --- |
| `X-Access-Token` | 15 minutes | Send `Authorization: Bearer <access-token>` on protected requests. |
| `X-Refresh-Token` | 1 day | Send the refresh token in the JSON body below. |

The [Postman collection](docs/EventSpace.postman_collection.json) covers every API endpoint. Import it, set `email` and `password` in the collection variables and run **Auth & users → Login (saves tokens)**. The login script stores both tokens, and create requests store new IDs for the requests that follow. Set `lang` to `en`, `ru` or `kk` to check translations.

### Refresh the access token

```powershell
$body = @{ refresh = $refresh } | ConvertTo-Json
$renewed = Invoke-WebRequest -UseBasicParsing -Method Post -Uri "$base/token/refresh" -ContentType "application/json" -Body $body
$access = [string]$renewed.Headers["X-Access-Token"]
$auth = @{ Authorization = "Bearer $access" }
Invoke-RestMethod -Uri "$base/users/me" -Headers $auth
```

Read the new access token from `X-Access-Token`. Sign in again when the refresh token expires. Keep credentials and tokens out of screenshots and commits.

## API reference

Use paths exactly as shown. Auth endpoints omit the final slash. The other routers below use trailing slashes. Replace `{id}` with the resource ID. For events, the first `events` is the app prefix and the second is the router resource.

Paginated lists accept `page` and `page_size` (default 10, maximum 100). Read records from `results` and use `count`, `next` and `previous` to navigate. Some custom actions return a plain array.

### Accounts, profiles and organizations

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/api/auths/v1/users/register` | Register with `email`, `first_name`, `last_name` and `password`. |
| POST | `/api/auths/v1/users/login` | Sign in with email and password. |
| POST | `/api/auths/v1/token/refresh` | Exchange `refresh` for a new access token. |
| GET, PATCH | `/api/auths/v1/users/me` | Read or edit your account. |
| PATCH | `/api/auths/v1/users/language` | Set `preferred_language` to `en`, `ru` or `kk`. |
| POST | `/api/auths/v1/users/password-reset` | Request a six-digit code using `email`. |
| POST | `/api/auths/v1/users/password-reset/confirm` | Submit `email`, `code` and `new_password` within five minutes. |
| GET | `/api/auths/v1/users` | Staff list with `events_count`. Filter by `search` or `is_active`. |
| GET, PUT, PATCH, DELETE | `/api/auths/v1/users/{id}` | Manage your own account or use staff access. |
| GET, POST | `/api/auths/v1/profiles` | List or create your profile. One profile per user. |
| GET, PUT, PATCH, DELETE | `/api/auths/v1/profiles/{id}` | Manage your profile. |
| GET, POST | `/api/auths/v1/organizations` | Public list with nested owner. Filter by `search` or `owner`. Sign in to create. |
| GET, PUT, PATCH, DELETE | `/api/auths/v1/organizations/{id}` | Public detail. Only the owner can change or delete it. |

### Categories

| Method | Path | Purpose |
| --- | --- | --- |
| GET, POST | `/api/categories/v1/` | Search by `search`. Staff can create categories. |
| GET, PUT, PATCH, DELETE | `/api/categories/v1/{id}/` | Read a category. Staff can edit or delete it. |
| GET | `/api/categories/v1/{id}/events/` | List published events in a category. |
| GET | `/api/categories/v1/popular/` | Read cached popular categories. |

### Venues

| Method | Path | Purpose |
| --- | --- | --- |
| GET, POST | `/api/venues/v1/` | Filter by `city`, `search` or `min_capacity`. Staff can create venues. |
| GET, PUT, PATCH, DELETE | `/api/venues/v1/{id}/` | Read a venue. Staff can see inactive venues and manage records. |
| GET | `/api/venues/v1/{id}/events/` | List upcoming published events at a venue. |
| POST | `/api/venues/v1/{id}/deactivate/` | Staff can deactivate a venue and notify organizers. |

### Events

| Method | Path | Purpose |
| --- | --- | --- |
| GET, POST | `/api/events/v1/events/` | Browse published events by `search` or `category`. Sign in to create. |
| GET, PUT, PATCH, DELETE | `/api/events/v1/events/{id}/` | Read an event. The organizer can edit or delete it. |
| GET | `/api/events/v1/events/my/` | List events you organize. |
| POST | `/api/events/v1/events/{id}/publish/` | Publish a draft. |
| POST | `/api/events/v1/events/{id}/cancel/` | Cancel a published event. |
| GET, POST | `/api/events/v1/event-images/` | List or upload images using multipart form data. |
| GET, PUT, PATCH, DELETE | `/api/events/v1/event-images/{id}/` | Read or manage an image. |
| GET, POST | `/api/events/v1/event-schedules/` | List or create schedule entries. |
| GET, PUT, PATCH, DELETE | `/api/events/v1/event-schedules/{id}/` | Read or manage a schedule entry. |

### Registrations and tickets

| Method | Path | Purpose |
| --- | --- | --- |
| GET, POST | `/api/registrations/v1/` | Filter by `status` or `event`. Register using an event ID. |
| GET, PUT, PATCH, DELETE | `/api/registrations/v1/{id}/` | Owner or staff can read or delete. Status edits require staff access. |
| GET | `/api/registrations/v1/my/` | List your registrations. |
| POST | `/api/registrations/v1/{id}/cancel/` | Cancel an active registration and void the ticket. |
| GET | `/api/registrations/v1/free-seats/?event={id}` | Check available seats for a published event. |
| GET | `/api/registrations/v1/tickets/` | List accessible tickets by `event` or `status`. |
| GET, PUT, PATCH | `/api/registrations/v1/tickets/{id}/` | Read a ticket. The event organizer can update its status. |
| POST | `/api/registrations/v1/tickets/check-in/` | The organizer submits `code` to mark a ticket used and the registration attended. |

### Reviews and replies

| Method | Path | Purpose |
| --- | --- | --- |
| GET, POST | `/api/reviews/v1/` | Filter by `event`. Attendees can review completed events. |
| GET, PUT, PATCH, DELETE | `/api/reviews/v1/{id}/` | Read a review. The author can edit or delete it. |
| GET | `/api/reviews/v1/my/` | List your reviews while signed in. |
| GET | `/api/reviews/v1/rating/?event={id}` | Read the average event rating. |
| GET, POST | `/api/reviews/v1/replies/` | List replies by `review` or submit an organizer reply. |
| GET, PUT, PATCH, DELETE | `/api/reviews/v1/replies/{id}/` | Read or manage a reply as the event organizer. |

## Tests

Use an isolated development Redis instance. Some tests clear their configured cache, so keep test databases separate from any shared data or active task queues.

```powershell
python manage.py check
python manage.py test apps.abstracts apps.auths apps.categories apps.venues apps.events apps.registrations apps.reviews
python -m flake8 apps/auths apps/abstracts settings --exclude=migrations,__pycache__ --statistics --count
```

For a quick check, request `GET /api/venues/v1/?page=1&page_size=2` and inspect `results`. Then sign in and call `GET /api/auths/v1/users/me`. An empty public list is valid on a new database.

### Troubleshooting

| Symptom | Check |
| --- | --- |
| Redis connection refused | Run `docker compose ps` and check the Redis host, port and `PONG` response. |
| Missing seed commands | Check the command list and whether the required changes are in your branch. |
| 404 on an API request | Check the app prefix, `v1`, resource name and final slash against the tables above. |
| 401 on a protected endpoint | Check the Bearer header and refresh the access token. |
| 429 on repeated requests | Wait for the interval in the `Retry-After` response header when provided. |
| No email in the console | Check the worker terminal and make sure the worker uses the same environment as Django. |

## Project structure

| App | Models | Maintainer |
| --- | --- | --- |
| `auths` | User, UserProfile, Organization | Azamat |
| `categories` | Category | Merey |
| `venues` | Venue | Merey |
| `events` | Event, EventImage, EventSchedule | Ylgar |
| `registrations` | Registration, Ticket | Yerasyl |
| `reviews` | Review, ReviewReply | Akzhol |

### ER diagram

![EventSpace ER diagram](docs/er-diagram.png)

[Postman collection](docs/EventSpace.postman_collection.json) · [Project repository](https://github.com/yeahmerey/event-space)

`apps/abstracts` contains shared decorators, pagination, caching and language helpers. Django settings live in `settings/`. The API supports English, Russian and Kazakh.
