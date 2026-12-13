"""
FastAPI Main Application Module

This module defines the main FastAPI application, including:
- Application initialization and configuration
- API endpoints for user authentication
- API endpoints for calculation management (BREAD operations)
- Web routes for HTML templates
- Database table creation on startup

The application follows a RESTful API design with proper separation of concerns:
- Routes handle HTTP requests and responses
- Models define database structure
- Schemas validate request/response data
- Dependencies handle authentication and database sessions
"""

import logging
from contextlib import asynccontextmanager  # Used for startup/shutdown events
from datetime import datetime, timezone, timedelta
from uuid import UUID  # For type validation of UUIDs in path parameters
from typing import List, Optional

# FastAPI imports
from fastapi import Body, FastAPI, Depends, HTTPException, status, Request, Form
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse
from fastapi.staticfiles import StaticFiles  # For serving static files (CSS, JS)
from fastapi.templating import Jinja2Templates  # For HTML templates

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session  # SQLAlchemy database session

import uvicorn  # ASGI server for running FastAPI apps

# Application imports
from app.auth.dependencies import get_current_active_user  # Authentication dependency
from app.models.calculation import Calculation  # Database model for calculations
from app.models.user import User  # Database model for users
from app.schemas.calculation import (  # API request/response schemas
    CalculationBase,
    CalculationRead,
    CalculationResponse,
    CalculationStats,
    CalculationUpdate,
)
from app.stats import summarize_calculations  # usage report
from app.schemas.token import TokenResponse  # API token schema
from app.schemas.user import (  # User schemas
    MessageResponse,
    PasswordUpdate,
    UserCreate,
    UserLogin,
    UserResponse,
    UserUpdate,
)
from app.database import Base, get_db, engine  # Database connection
from app.core.config import DEFAULT_JWT_SECRET, DEFAULT_REFRESH_SECRET, settings

logger = logging.getLogger("uvicorn.error")


# ------------------------------------------------------------------------------
# Create tables on startup using the lifespan event
# ------------------------------------------------------------------------------
@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Lifespan context manager for FastAPI.
    
    This runs when the application starts and creates all database tables
    defined in SQLAlchemy models. It's an alternative to using Alembic
    for simpler applications.
    
    Args:
        app: FastAPI application instance
    """
    if settings.JWT_SECRET_KEY == DEFAULT_JWT_SECRET or settings.JWT_REFRESH_SECRET_KEY == DEFAULT_REFRESH_SECRET:
        logger.warning(
            "JWT_SECRET_KEY / JWT_REFRESH_SECRET_KEY are using their built-in defaults; "
            "set them to long random values in production."
        )
    logger.info("Creating tables...")
    Base.metadata.create_all(bind=engine)
    logger.info("Tables created successfully!")
    yield  # This is where application runs
    # Cleanup code would go here (after yield), but we don't need any

# Initialize the FastAPI application with metadata and lifespan
app = FastAPI(
    title="Calculations API",
    description="API for managing calculations",
    version="1.0.0",
    lifespan=lifespan  # Pass our lifespan context manager
)

# ------------------------------------------------------------------------------
# Static Files and Templates Configuration
# ------------------------------------------------------------------------------
# Mount the static files directory for serving CSS, JS, and images
app.mount("/static", StaticFiles(directory="static"), name="static")

# Set up Jinja2 templates directory for HTML rendering
templates = Jinja2Templates(directory="templates")


# ------------------------------------------------------------------------------
# Web (HTML) Routes
# ------------------------------------------------------------------------------
# Our web routes use HTML responses with Jinja2 templates
# These provide a user-friendly web interface alongside the API

@app.get("/", response_class=HTMLResponse, tags=["web"])
def read_index(request: Request):
    """
    Landing page.
    
    Displays the welcome page with links to register and login.
    """
    return templates.TemplateResponse("index.html", {"request": request})

@app.get("/login", response_class=HTMLResponse, tags=["web"])
def login_page(request: Request):
    """
    Login page.
    
    Displays a form for users to enter credentials and log in.
    """
    return templates.TemplateResponse("login.html", {"request": request})

@app.get("/register", response_class=HTMLResponse, tags=["web"])
def register_page(request: Request):
    """
    Registration page.
    
    Displays a form for new users to create an account.
    """
    return templates.TemplateResponse("register.html", {"request": request})

@app.get("/dashboard", response_class=HTMLResponse, tags=["web"])
def dashboard_page(request: Request):
    """
    Dashboard page, listing calculations & new calculation form.
    
    This is the main interface after login, where users can:
    - See all their calculations
    - Create a new calculation
    - Access links to view/edit/delete calculations
    
    JavaScript in this page calls the API endpoints to fetch and display data.
    """
    return templates.TemplateResponse("dashboard.html", {"request": request})

@app.get("/profile", response_class=HTMLResponse, tags=["web"])
def profile_page(request: Request):
    """
    Profile page: edit username, email and name, and change the password.

    Like the dashboard, the page itself is public; its JavaScript loads the
    profile with the stored token and sends the user to /login without one.
    """
    return templates.TemplateResponse("profile.html", {"request": request})

@app.get("/dashboard/view/{calc_id}", response_class=HTMLResponse, tags=["web"])
def view_calculation_page(request: Request, calc_id: str):
    """
    Page for viewing a single calculation (Read).
    
    Part of the BREAD (Browse, Read, Edit, Add, Delete) pattern:
    - This is the Read page
    
    Args:
        request: The FastAPI request object (required by Jinja2)
        calc_id: UUID of the calculation to view
        
    Returns:
        HTMLResponse: Rendered template with calculation ID passed to frontend
    """
    return templates.TemplateResponse("view_calculation.html", {"request": request, "calc_id": calc_id})

@app.get("/dashboard/edit/{calc_id}", response_class=HTMLResponse, tags=["web"])
def edit_calculation_page(request: Request, calc_id: str):
    """
    Page for editing a calculation (Update).
    
    Part of the BREAD (Browse, Read, Edit, Add, Delete) pattern:
    - This is the Edit page
    
    Args:
        request: The FastAPI request object (required by Jinja2)
        calc_id: UUID of the calculation to edit
        
    Returns:
        HTMLResponse: Rendered template with calculation ID passed to frontend
    """
    return templates.TemplateResponse("edit_calculation.html", {"request": request, "calc_id": calc_id})


# ------------------------------------------------------------------------------
# Health Endpoint
# ------------------------------------------------------------------------------
@app.get("/health", tags=["health"])
def read_health():
    """Health check."""
    return {"status": "ok"}


# ------------------------------------------------------------------------------
# User Registration Endpoint
# ------------------------------------------------------------------------------
# The /users/* routes are the public API. The older /auth/* paths are kept as
# hidden aliases so existing clients keep working.

def _authenticate_or_401(db: Session, username_or_email: str, password: str) -> dict:
    """Verify credentials against the stored bcrypt hash, or raise 401."""
    auth_result = User.authenticate(db, username_or_email, password)
    if auth_result is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    db.commit()  # persist the last_login update
    return auth_result

@app.post(
    "/users/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["users"],
)
@app.post(
    "/auth/register", 
    response_model=UserResponse, 
    status_code=status.HTTP_201_CREATED,
    include_in_schema=False,
)
def register(user_create: UserCreate, db: Session = Depends(get_db)):
    """
    Create a new user account.
    """
    user_data = user_create.dict(exclude={"confirm_password"})
    try:
        user = User.register(db, user_data)
        db.commit()
        db.refresh(user)
        return user
    except ValueError as e:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


# ------------------------------------------------------------------------------
# User Login Endpoints
# ------------------------------------------------------------------------------
@app.post("/users/login", response_model=TokenResponse, tags=["users"])
@app.post("/auth/login", response_model=TokenResponse, include_in_schema=False)
def login_json(user_login: UserLogin, db: Session = Depends(get_db)):
    """
    Login with JSON payload (username & password).
    Returns an access token, refresh token, and user info.
    """
    auth_result = _authenticate_or_401(db, user_login.username, user_login.password)
    user = auth_result["user"]

    db.commit()  # commit the last_login update

    # Ensure expires_at is timezone-aware
    expires_at = auth_result.get("expires_at")
    if expires_at and expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    else:
        expires_at = datetime.now(timezone.utc) + timedelta(minutes=15)

    return TokenResponse(
        access_token=auth_result["access_token"],
        refresh_token=auth_result["refresh_token"],
        token_type="bearer",
        expires_at=expires_at,
        user_id=user.id,
        username=user.username,
        email=user.email,
        first_name=user.first_name,
        last_name=user.last_name,
        is_active=user.is_active,
        is_verified=user.is_verified
    )

@app.post("/users/token", tags=["users"])
@app.post("/auth/token", include_in_schema=False)
def login_form(form_data: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    """
    Login with form data (Swagger/UI).
    Returns an access token.
    """
    auth_result = _authenticate_or_401(db, form_data.username, form_data.password)

    return {
        "access_token": auth_result["access_token"],
        "token_type": "bearer"
    }

@app.get("/users/me", response_model=UserResponse, tags=["users"])
def read_current_user(current_user: User = Depends(get_current_active_user)):
    """Return the profile of the user who owns the bearer token (requires login)."""
    return current_user


@app.patch("/users/me", response_model=UserResponse, tags=["users"])
def update_current_user(
    user_update: UserUpdate,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """
    Update the current user's profile (any of username, email, first_name, last_name).

    Fields left out keep their current values. A username or email that belongs
    to another user is rejected with 400.
    """
    user = current_user
    try:
        user.update_profile(db, **user_update.model_dump(exclude_none=True))
        db.commit()
    except ValueError as e:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except IntegrityError:
        # Another request claimed the same username/email between our check and commit.
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Username or email already exists",
        )
    db.refresh(user)
    return user


@app.post("/users/me/password", response_model=MessageResponse, tags=["users"])
def change_current_user_password(
    password_update: PasswordUpdate,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """
    Change the current user's password.

    Requires the current password. The new password must meet the registration
    strength rules, match its confirmation and differ from the current one.
    It is stored as a bcrypt hash, and every token issued before the change
    stops working (the tokens carry a fingerprint of the old password).
    """
    user = current_user
    try:
        user.change_password(password_update.current_password, password_update.new_password)
        db.commit()
    except ValueError as e:
        db.rollback()
        # 400, not 401: the caller is authenticated, only the form value is wrong.
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    return MessageResponse(message="Password updated successfully")


# ------------------------------------------------------------------------------
# Calculations Endpoints (BREAD)
# ------------------------------------------------------------------------------
# Create (Add) Calculation
@app.post(
    "/calculations",
    response_model=CalculationRead,
    status_code=status.HTTP_201_CREATED,
    tags=["calculations"],
)
def create_calculation(
    calculation_data: CalculationBase,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """
    Create a new calculation for the authenticated user.
    Automatically computes the 'result'.
    """
    try:
        new_calculation = Calculation.create(
            calculation_type=calculation_data.type,
            user_id=current_user.id,
            inputs=calculation_data.inputs,
        )
        new_calculation.result = new_calculation.get_result()

        db.add(new_calculation)
        db.commit()
        db.refresh(new_calculation)
        return new_calculation

    except ValueError as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )


# Browse / List Calculations
@app.get("/calculations", response_model=List[CalculationRead], tags=["calculations"])
def list_calculations(
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """List the current user's calculations, newest first."""
    return (
        db.query(Calculation)
        .filter(Calculation.user_id == current_user.id)
        .order_by(Calculation.created_at.desc())
        .all()
    )


# Usage report / stats
# Declared before /calculations/{calc_id}: routes match in order, and "stats"
# would otherwise be taken as a calculation id (and rejected as malformed).
@app.get("/calculations/stats", response_model=CalculationStats, tags=["calculations"])
def calculation_stats(
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """
    Summarize the current user's calculations: totals, average number of inputs,
    most used type, count per type, and first/last dates.

    Computed from the stored calculations on every request, so it always
    reflects the latest adds, edits and deletes.
    """
    rows = (
        db.query(Calculation.type, Calculation.inputs, Calculation.created_at)
        .filter(Calculation.user_id == current_user.id)
        .all()
    )
    return summarize_calculations(rows)


# Read / Retrieve a Specific Calculation by ID
@app.get("/calculations/{calc_id}", response_model=CalculationRead, tags=["calculations"])
def get_calculation(
    calc_id: str,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    try:
        calc_uuid = UUID(calc_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid calculation id format.")
    calculation = db.query(Calculation).filter(
        Calculation.id == calc_uuid,
        Calculation.user_id == current_user.id
    ).first()
    if not calculation:
        raise HTTPException(status_code=404, detail="Calculation not found.")
    return calculation


# Edit / Update a Calculation
#   PUT   replaces the calculation: `type` and `inputs` are both required.
#   PATCH changes only the fields sent; the rest keep their current values.
def _update_calculation(
    calc_id: str,
    new_type: Optional[str],
    new_inputs: Optional[List[float]],
    current_user,
    db: Session,
) -> Calculation:
    try:
        calc_uuid = UUID(calc_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid calculation id format.")
    calculation = db.query(Calculation).filter(
        Calculation.id == calc_uuid,
        Calculation.user_id == current_user.id
    ).first()
    if not calculation:
        raise HTTPException(status_code=404, detail="Calculation not found.")

    new_type = new_type or calculation.type
    new_inputs = new_inputs if new_inputs is not None else calculation.inputs

    # Recompute with the subclass for the (possibly new) type, without touching
    # the stored row until we know the result is valid (e.g. no division by zero).
    try:
        result = Calculation.create(new_type, calculation.user_id, new_inputs).get_result()
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))

    # Write with a direct UPDATE rather than mutating the loaded object: `type` is
    # the polymorphic discriminator, so changing it on an Addition instance (say)
    # would leave an object of the wrong subclass in the session.
    db.query(Calculation).filter(Calculation.id == calc_uuid).update(
        {
            Calculation.type: new_type,
            Calculation.inputs: new_inputs,
            Calculation.result: result,
            Calculation.updated_at: datetime.utcnow(),
        },
        synchronize_session=False,
    )
    db.commit()
    db.expunge(calculation)
    return db.query(Calculation).filter(Calculation.id == calc_uuid).one()


@app.put("/calculations/{calc_id}", response_model=CalculationRead, tags=["calculations"])
def replace_calculation(
    calc_id: str,
    calculation_data: CalculationBase,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Replace a calculation's type and inputs (both required) and recompute its result."""
    return _update_calculation(
        calc_id, calculation_data.type.value, calculation_data.inputs, current_user, db
    )

@app.patch("/calculations/{calc_id}", response_model=CalculationRead, tags=["calculations"])
def update_calculation(
    calc_id: str,
    calculation_update: CalculationUpdate,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """
    Change a calculation's type and/or inputs and recompute its result.
    Fields left out of the body keep their current values.
    """
    new_type = calculation_update.type.value if calculation_update.type else None
    return _update_calculation(calc_id, new_type, calculation_update.inputs, current_user, db)

# Delete a Calculation
@app.delete("/calculations/{calc_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["calculations"])
def delete_calculation(
    calc_id: str,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    try:
        calc_uuid = UUID(calc_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid calculation id format.")
    calculation = db.query(Calculation).filter(
        Calculation.id == calc_uuid,
        Calculation.user_id == current_user.id
    ).first()
    if not calculation:
        raise HTTPException(status_code=404, detail="Calculation not found.")
    db.delete(calculation)
    db.commit()
    return None


# ------------------------------------------------------------------------------
# Main Block to Run the Server
# ------------------------------------------------------------------------------
if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="127.0.0.1", port=8001, log_level="info")
