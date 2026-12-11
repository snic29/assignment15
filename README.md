# IS601 Final Project

This FastAPI application has user accounts (JWT authentication) and per-user calculations (addition, subtraction, multiplication, division) stored in PostgreSQL.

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
| `GET` | `/calculations` | ✓ | Browse your calculations (newest first) |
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

This starts:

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

# Start only the database (and pgAdmin) from docker-compose.yml
docker compose up -d db pgadmin

# Run the published image on the same Docker network
docker run --rm -p 8000:8000 \
  --network calculator-app-network \
  -e DATABASE_URL=postgresql://postgres:postgres@db:5432/fastapi_db \
  -e JWT_SECRET_KEY=change-me-to-a-long-random-string \
  -e JWT_REFRESH_SECRET_KEY=change-me-to-another-long-random-string \
  stelni/calculator-app:latest
```

The network name is `<folder-name>_app-network`. Check it with `docker network ls` if your folder isn't named `calculator-app`. Stop the Compose `web` service first (`docker compose stop web`) or the two will both try to use port 8000.

Image tags are listed on the [Docker Hub repository page](https://hub.docker.com/r/stelni/calculator-app/tags): `latest` tracks `main`, and every push to `main` is also tagged with its commit SHA.

### Without Docker (local uvicorn)

Start only the database with Compose, then run the app from your virtual environment (see [Set up a virtual environment](#2-set-up-a-virtual-environment)):

```bash
docker compose up -d db
source venv/bin/activate
uvicorn app.main:app --reload --port 8000
```

The app connects to `postgresql://postgres:postgres@localhost:5432/fastapi_db` by default. Set `DATABASE_URL` to use another database.

## Using the front-end

The front-end is served by the same FastAPI app, so there is nothing separate to build or start. Once the app is running by any of the methods above:

### Register and log in

1. Open **http://localhost:8000/register** and fill in username, email, first and last name, password and confirm password.
   - Nothing is sent until the form is valid. The browser flags an empty field, a malformed email or a password under 8 characters on the field itself. The page's own checks show a red message above the form: username under 3 characters, a password without an uppercase letter, a lowercase letter or a number, and passwords that don't match.
   - The password also needs a special character (`!@#$%^&*` and similar). The server enforces this and rejects the request (`422`) if it is missing.
   - An email or username that is already registered makes the server return `400`, and its message is shown.
   - On success a green "Registration successful!" message appears and you are taken to the login page.
2. On **http://localhost:8000/login**, enter your username (or email) and password, then click **Sign in**.
   - A wrong password makes the server return `401`, and the page shows "Invalid username or password".
   - On success a green "Login successful!" message appears, the JWT is saved, and you are taken to `/dashboard`.
3. To see the stored token, open the browser DevTools and go to **Application → Local Storage → http://localhost:8000**. Look for the `access_token` and `refresh_token` keys. **Logout** clears them.

### Work with calculations (BREAD)

| Action | Where | How |
|---|---|---|
| **Browse** | `/dashboard` | The *Calculation History* table lists your calculations, newest first. |
| **Read** | `/dashboard/view/{id}` | Click **View** on a row to see the result, inputs, timestamps and id. |
| **Edit** | `/dashboard/edit/{id}` | Click **Edit**, change the numbers (a live preview shows the new result), click **Save Changes**. The operation type is fixed on this page; the API can change it with `PUT`/`PATCH`. |
| **Add** | `/dashboard` | Pick an operation, type numbers separated by commas (e.g. `10, 2.5, -3`), click **Calculate**. |
| **Delete** | dashboard or view page | Click **Delete** and confirm. |

The add and edit forms check the input before anything is sent (`static/js/script.js`):

- every value must be a number (`5`, `-1.5`, `2e3`); text such as `abc` or `6abc` is rejected
- at least two numbers, and no empty value between commas (`5,,6`)
- the operation must be addition, subtraction, multiplication or division
- division may not have a zero after the first number

The server checks the same rules again, and any error it returns (`400`/`422`) is shown on the page. Pages that need a login send you to `/login` if there is no token or the token is rejected. Opening another user's calculation, or an id that doesn't exist, shows "Calculation Not Found".

## Running tests locally

### 1. Prerequisites

- Python 3.11
- A running PostgreSQL with a `fastapi_test_db` database. The Compose database creates it on first start:

  ```bash
  docker compose up -d db
  ```

  If your database volume was created before `init-db.sh` existed, create the test database by hand:

  ```bash
  docker compose exec db psql -U postgres -c "CREATE DATABASE fastapi_test_db;"
  ```

### 2. Set up a virtual environment

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
playwright install chromium     # browser for the Playwright UI tests
```

Run the tests from this virtual environment, not inside the Compose `web` container: the Docker image has the `playwright` package but no browser, so every Playwright test there fails with "Executable doesn't exist".

### 3. Point the tests at the test database

The tests use `DATABASE_URL`, the same setting as the app. They create the tables at the start and **drop them at the end**, so never run them against `fastapi_db`, which is also the default when `DATABASE_URL` is unset. Set it to the test database first:

```bash
export DATABASE_URL=postgresql://postgres:postgres@localhost:5432/fastapi_test_db
```

The server the e2e tests start inherits this variable, so the API and the tests use the same database. CI sets `DATABASE_URL` to its own PostgreSQL service the same way.

### 4. Run the tests

```bash
pytest                              # everything, with a coverage report
pytest tests/unit                   # unit tests only
pytest tests/integration            # model, schema and auth tests
pytest tests/e2e                    # starts a real uvicorn server; API over HTTP + Playwright UI tests
pytest tests/e2e/test_calculations_ui.py --no-cov    # just the calculation (BREAD) UI tests
pytest tests/e2e/test_auth_ui.py --no-cov            # just the register/login UI tests
pytest tests/e2e/test_calculations_ui.py --no-cov -k edit   # tests whose name contains "edit"
```

Every run needs the database, including `tests/unit`, because `tests/conftest.py` sets up the test tables before any test runs. The e2e tests start `uvicorn` as a subprocess on a free port, so you don't need to start the app yourself, but `uvicorn` must be on your `PATH` (it is, with the virtual environment active).

Project-specific options: `--preserve-db` keeps the test tables after the run so you can inspect them in pgAdmin, and `--run-slow` also runs tests marked `@pytest.mark.slow`.

Coverage is printed in the terminal, and an HTML report is written to `htmlcov/index.html`. Add `--no-cov` to skip it when running a few tests.

### Test layout

| Path | What it covers |
|---|---|
| `tests/unit` | Pure calculation operations |
| `tests/integration` | Models, schemas, the database module and auth helpers, called directly (no server) |
| `tests/e2e/test_fastapi_calculator.py` | The API over HTTP: register/login, every BREAD endpoint, and the error cases: no or invalid token (`401`), invalid input (`422`), division by zero on update (`400`), malformed ids (`400`), and missing or other users' calculations (`404`) |
| `tests/e2e/test_calculations_ui.py` | Playwright, BREAD pages: add, browse, view, edit (including the live preview) and delete in the browser, plus invalid input, pages without a valid login, other users' calculations, and server errors shown on the page |
| `tests/e2e/test_auth_ui.py` | Playwright, register and login pages: valid registration and login (JWT stored), short password, invalid email, mismatched passwords, duplicate email (`400`) and wrong password (`401`) |

### Running the Playwright tests

The Playwright tests run headless Chromium against the uvicorn server that the `fastapi_server` fixture starts. They fill in forms, click buttons and check both what the page shows and what the server stored or returned.

On a fresh Linux machine, use `playwright install --with-deps chromium` to also install the system libraries Chromium needs. To use a specific Chromium binary instead of Playwright's bundled one, set `PLAYWRIGHT_CHROMIUM_EXECUTABLE=/path/to/chrome`. This helps if the bundled browser hangs, which can happen under WSL.

The pages load Tailwind CSS from a CDN (`unpkg.com`), and a page only counts as loaded once that script arrives. The Playwright tests therefore need internet access, and a slow connection makes them slow or makes `page.goto` time out.

## CI/CD

The GitHub Actions workflow (`.github/workflows/test.yml`) starts a PostgreSQL service, installs Chromium for Playwright, and runs the unit, integration and e2e (including Playwright UI) tests against it, then runs a Trivy image scan. On pushes to `main` it then builds and pushes `stelni/calculator-app:latest` and `stelni/calculator-app:<commit-sha>` to [Docker Hub](https://hub.docker.com/r/stelni/calculator-app).
