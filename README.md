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

Changing the password also **signs out every other session**: each access token carries a fingerprint of the password it was issued for, so tokens from before the change get `401` ("Token is no longer valid, please log in again"), and the pages send that browser back to `/login`.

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

## Security

| Measure | Where |
|---|---|
| Passwords hashed with bcrypt (12 rounds); plain text is never stored or returned | `app/auth/jwt.py`, `User.register` / `User.change_password` |
| Password strength rules (length, upper, lower, digit, special character) checked by Pydantic on register and password change, and again in the browser | `app/schemas/user.py`, `templates/register.html`, `templates/profile.html` |
| JWT access (30 min) and refresh (7 days) tokens, signed with **separate** secrets, so a refresh token is never accepted as an access token | `app/auth/jwt.py` |
| Every request re-checks the database: the token's user must still exist (`401` otherwise) and be active (`403` otherwise) | `app/auth/dependencies.py` |
| A password change revokes older tokens: tokens carry an HMAC fingerprint of the password hash, compared in constant time | `password_fingerprint` in `app/auth/jwt.py` |
| Calculations are always filtered by the owner's id: another user's calculation is `404`, never shown or changed | `app/main.py` |
| Profile updates only touch `username`, `email`, `first_name`, `last_name` (an allow-list); `password` or `is_active` in the body are ignored | `User.update_profile` |
| Input validation on every route (Pydantic) and in the forms (JavaScript); invalid data is `422` | `app/schemas/` |
| Login errors do not reveal whether the username or the password was wrong | `POST /users/login` |
| The container runs as a non-root user, and CI fails on HIGH/CRITICAL vulnerabilities in the image (Trivy) | `Dockerfile`, `.github/workflows/test.yml` |
| The app logs a warning at startup if the JWT secrets are still the development defaults | `app/main.py` |

Set `JWT_SECRET_KEY` and `JWT_REFRESH_SECRET_KEY` to long random values in any real deployment, e.g. `python -c "import secrets; print(secrets.token_urlsafe(48))"`.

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

## Reflection

**What I built.** I took the application from assignment 14 (JWT login and calculation BREAD) and added three features: a profile page with a password change, two new operations (exponentiation and modulus), and a usage report with a stats card on the dashboard. Each one has unit, integration and Playwright tests, and they all run in GitHub Actions before the image is pushed to Docker Hub.

**What went well.** Keeping the logic in small pure pieces paid off. `summarize_calculations` in `app/stats.py` takes a list of rows and returns a dict, so most of the stats behavior (empty lists, ties for "most used", averages) is tested in unit tests without a database or server. The integration and E2E tests then only have to show that the route and the card use it correctly. The same goes for the operation functions in `app/operations`.

**Challenges and what I learned.**

- *Validation has to agree on both sides.* The browser checks the inputs before sending, but the server must check them again, and the two must give the same answer. Modulus with negative numbers was the clearest case: JavaScript's `%` keeps the sign of the dividend and Python's keeps the sign of the divisor, so the edit page's live preview showed a different result from the one saved. I made the JavaScript follow Python's rule.
- *Changing a calculation's type.* `type` is SQLAlchemy's polymorphic discriminator, so changing it on a loaded `Addition` object leaves an object of the wrong class in the session. The update route recomputes the result with the right subclass first and then writes the row with a direct `UPDATE`.
- *Route order matters.* `GET /calculations/stats` has to be declared before `GET /calculations/{id}`, or "stats" is read as a (malformed) id.
- *Security is more than hashing.* At first a token was trusted on its own: a deleted or deactivated user's token kept working, and so did a token issued before a password change. The auth dependency now loads the user on every request, and tokens carry a fingerprint of the password, so a password change signs out every other session. I did this without a token blacklist or a schema change.
- *E2E test hangs.* The test server's output went to a pipe that nobody read while the tests ran. On long runs the access log filled the pipe's buffer and the server blocked. Sending the log to a file fixed it. The Playwright tests also wait for a specific response or value on the page instead of sleeping.
- *Decisions about scope.* Exponentiation takes exactly two inputs, because `2 ^ 3 ^ 2` means different things read left to right or right to left. The stats are computed on each request instead of stored, so they can never be out of date after an edit or delete. None of the features needed a schema change, so no Alembic migration was needed.

**What I would do next.** Use the refresh token for a silent re-login, add Alembic for future schema changes, paginate the history for users with many calculations, and add email verification (the `is_verified` column is already there).
