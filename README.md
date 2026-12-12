# IS601 Final Project

This FastAPI application has user accounts (JWT authentication) and per-user calculations (addition, subtraction, multiplication, division, exponentiation, modulus) stored in PostgreSQL.

**Docker Hub:** [stelni/calculator-app](https://hub.docker.com/r/stelni/calculator-app)

## Endpoints

Interactive API docs are served at `http://localhost:8000/docs` once the app is running.

| Method | Path | Auth | Description |
|---|---|---|---|
| `GET` | `/health` | – | Health check |
| `POST` | `/users/register` | – | Create an account |
| `POST` | `/users/login` | – | Log in with username or email; returns access and refresh tokens |
| `POST` | `/users/token` | – | Form login used by the Swagger **Authorize** button |
| `GET` | `/users/me` | ✓ | Current user's profile |
| `PATCH` | `/users/me` | ✓ | Update your profile (any of `username`, `email`, `first_name`, `last_name`) |
| `POST` | `/users/me/password` | ✓ | Change your password |
| `GET` | `/calculations` | ✓ | Browse your calculations (newest first) |
| `GET` | `/calculations/stats` | ✓ | Usage report for your calculations |
| `POST` | `/calculations` | ✓ | Add a calculation |
| `GET` | `/calculations/{id}` | ✓ | Read one calculation |
| `PUT` | `/calculations/{id}` | ✓ | Replace a calculation (`type` and `inputs` required) |
| `PATCH` | `/calculations/{id}` | ✓ | Partially update a calculation (any of `type`, `inputs`) |
| `DELETE` | `/calculations/{id}` | ✓ | Delete a calculation |

Authenticated endpoints expect an `Authorization: Bearer <access_token>` header.

## Running the app

### With Docker Compose (from source)

```bash
docker compose up -d --build
```

| Service | URL | Notes |
|---|---|---|
| API | http://localhost:8000 | Docs at `/docs` |
| PostgreSQL | `localhost:5432` | User `postgres`, password `postgres`. Databases `fastapi_db` (app) and `fastapi_test_db` (tests) |
| pgAdmin | http://localhost:5050 | Log in with `admin@example.com` / `admin`, then add a server with host `db`, user `postgres`, password `postgres` |

The tables are created automatically when the API starts.

### With the image from Docker Hub

The published image needs a PostgreSQL database. The simplest way is to reuse the Compose database:

```bash
docker pull stelni/calculator-app:latest
docker compose up -d db pgadmin          # only the database (and pgAdmin)
docker compose stop web                  # free port 8000 if the Compose API is running

docker run --rm -p 8000:8000 \
  --network calculator-app-network \
  -e DATABASE_URL=postgresql://postgres:postgres@db:5432/fastapi_db \
  -e JWT_SECRET_KEY=change-me-to-a-long-random-string \
  -e JWT_REFRESH_SECRET_KEY=change-me-to-another-long-random-string \
  stelni/calculator-app:latest
```

The network is named `<folder-name>_app-network`; check it with `docker network ls`. `latest` tracks `main`, and every push to `main` is also tagged with its commit SHA ([tags](https://hub.docker.com/r/stelni/calculator-app/tags)).

### Without Docker (local uvicorn)

Start only the database, then run the app from your [virtual environment](#2-set-up-a-virtual-environment):

```bash
docker compose up -d db
source venv/bin/activate
uvicorn app.main:app --reload --port 8000
```

The app uses `postgresql://postgres:postgres@localhost:5432/fastapi_db` unless `DATABASE_URL` is set.

## Using the front-end

The front-end is served by the same app at http://localhost:8000.

### Register and log in

1. On **/register**, fill in the form. The page checks it before sending: a valid email, a username of at least 3 characters, a password of at least 8 characters with an uppercase letter, a lowercase letter and a number, and matching passwords. The server also requires a special character (`422` otherwise) and rejects a username or email that is already taken (`400`).
2. On **/login**, sign in with your username or email. A wrong password shows "Invalid username or password" (`401`). On success the tokens are saved in local storage and you go to `/dashboard`. **Logout** clears them.

### Work with calculations (BREAD)

| Action | Where | How |
|---|---|---|
| **Browse** | `/dashboard` | The *Calculation History* table lists your calculations, newest first. |
| **Read** | `/dashboard/view/{id}` | Click **View** on a row to see the result, inputs, timestamps and id. |
| **Edit** | `/dashboard/edit/{id}` | Click **Edit**, change the numbers (a live preview shows the new result), click **Save Changes**. The operation type is fixed on this page; the API can change it with `PUT`/`PATCH`. |
| **Add** | `/dashboard` | Pick an operation, type numbers separated by commas (e.g. `10, 2.5, -3`), click **Calculate**. |
| **Delete** | dashboard or view page | Click **Delete** and confirm. |

The forms check the input before sending (`static/js/script.js`): every value must be a number, at least two numbers, no empty value between commas, and no zero after the first number for division. The server checks the same rules again, and any error it returns (`400`/`422`) is shown on the page. Pages that need a login send you to `/login` without a valid token, and another user's calculation shows "Calculation Not Found".

## New features

None of these change the database schema, so there are no migrations to run.

### 1. User profile and password change

Click **Profile** in the header, or open **/profile**.

- **Profile details:** change your username, email, first or last name and click **Save Profile**. Only changed fields are sent (`PATCH /users/me`). The page checks the values first, and a username or email that belongs to another account is rejected with "Username already taken" or "Email already registered" (`400`).
- **Change password:** enter your current password and the new one twice (`POST /users/me/password`). The new password follows the registration rules, must match its confirmation and must differ from the current one. A wrong current password shows "Current password is incorrect" (`400`). The new password is stored as a bcrypt hash. On success you are logged out and sent to `/login`, where only the new password works.

All passwords must be at least 8 characters, whether set through the API or the `User` model.

A token issued before a password change stays valid until it expires (`ACCESS_TOKEN_EXPIRE_MINUTES`); the page discards its own. Revoking all tokens would need a token blacklist.

### 2. Exponentiation and modulus

Two new operations, available on the dashboard, the view and edit pages, and the API:

| Type | Example | Rules |
|---|---|---|
| `exponentiation` | `2, 10` → `1024` | Exactly two numbers: base and exponent. Rejects zero to a negative power (`0, -1`), a negative base with a fractional exponent (`-8, 0.5`) and results too large to store (`10, 400`). |
| `modulus` | `17, 5` → `2` | Two or more numbers, read left to right like division: `100, 7, 3` is `(100 % 7) % 3` = `2`. Rejects a zero after the first number. |

- **Why exactly two inputs:** with more, exponentiation is ambiguous. `2 ^ 3 ^ 2` is 512 read right to left, but 64 read left to right.
- **Negative numbers in modulus:** the result takes the divisor's sign, as in Python (`-7, 3` → `2`). The browser uses the same rule, so the edit preview matches the stored result.
- **Hint:** the dashboard shows a hint under the numbers field for each operation.
- **Error codes:** the browser checks the rules before sending. The server returns `422` for a bad `POST`/`PUT`, and `400` for a bad `PATCH`, for example when switching a calculation with three inputs to exponentiation.

### 3. Usage stats

The **Your Stats** card on `/dashboard` shows:

- **Total calculations**
- **Average operands:** the average number of inputs per calculation
- **Most used operation:** if counts are equal, the one used most recently
- **Calculations by operation:** one bar per operation, largest first; hover a row for its share

It refreshes when you add or delete a calculation. If the stats can't be loaded, the card says so and the rest of the dashboard still works.

The numbers come from `GET /calculations/stats`. The average and dates are `null` until you have a calculation.

Nothing extra is stored: `app/stats.py` computes the report from your calculations on each request, so it always reflects the latest edits and deletes.

## Running tests locally

### 1. Prerequisites

- Python 3.11
- PostgreSQL with a `fastapi_test_db` database. The Compose database creates it on first start (`docker compose up -d db`). For a volume created before `init-db.sh` existed, create it by hand:

  ```bash
  docker compose exec db psql -U postgres -c "CREATE DATABASE fastapi_test_db;"
  ```

### 2. Set up a virtual environment

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
playwright install chromium     # browser for the Playwright tests
```

Run the tests from this environment, not inside the Compose `web` container, which has no browser.

### 3. Point the tests at the test database

The tests create the tables at the start and **drop them at the end**, so never run them against `fastapi_db` (the default when `DATABASE_URL` is unset):

```bash
export DATABASE_URL=postgresql://postgres:postgres@localhost:5432/fastapi_test_db
```

### 4. Run the tests

```bash
pytest                                     # everything, with a coverage report
pytest tests/unit                          # unit tests
pytest tests/integration                   # models, schemas, routes via TestClient
pytest tests/e2e                           # API over HTTP + Playwright UI tests
pytest tests/e2e/test_stats_ui.py --no-cov # one file, without coverage
pytest tests/e2e -k edit --no-cov          # tests whose name contains "edit"
```

Every run needs the database. The e2e tests start their own `uvicorn` server on a free port. Coverage goes to the terminal and `htmlcov/index.html`. Extra options: `--preserve-db` keeps the test tables after the run, and `--run-slow` includes tests marked `slow`.

### Test layout

| Path | What it covers |
|---|---|
| `tests/unit` | Operations, calculation types, password and profile logic, and the stats summary, without a server |
| `tests/integration` | Models and schemas against the database, and the routes called in-process with `TestClient` |
| `tests/e2e/test_fastapi_calculator.py` | The API over HTTP: auth and every BREAD endpoint, including the error cases |
| `tests/e2e/test_*_ui.py` | Playwright: register/login, calculation pages, profile, exponentiation, modulus and the stats card |

### Playwright notes

- On a fresh Linux machine, use `playwright install --with-deps chromium` to also install Chromium's system libraries.
- If the bundled browser hangs (possible under WSL), set `PLAYWRIGHT_CHROMIUM_EXECUTABLE=/path/to/chrome`.
- The pages load Tailwind from a CDN, so the tests need internet access.

## CI/CD

The GitHub Actions workflow (`.github/workflows/test.yml`) runs the unit, integration and e2e tests against a PostgreSQL service, then a Trivy image scan. On pushes to `main` it builds and pushes `stelni/calculator-app:latest` and `stelni/calculator-app:<commit-sha>` to [Docker Hub](https://hub.docker.com/r/stelni/calculator-app).
