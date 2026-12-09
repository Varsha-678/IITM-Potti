"""FastAPI entrypoint for IIT Madras WhatsApp Registration Portal."""

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.bootstrap import ensure_bootstrap_admin
from app.core.config import get_settings
from app.database import SessionLocal, check_db_connection
from app.routers.admin import router as admin_router
from app.routers.user import router as user_router

settings = get_settings()
is_production = settings.APP_ENV.lower() == "production"


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Bootstrap initial admin from environment variables if database is reachable."""
    ok, _ = check_db_connection()
    if ok:
        db = SessionLocal()
        try:
            ensure_bootstrap_admin(db)
        finally:
            db.close()
    yield


app = FastAPI(
    title=settings.APP_NAME,
    version="1.0.0",
    lifespan=lifespan,
    docs_url=None if is_production else "/docs",
    redoc_url=None if is_production else "/redoc",
    openapi_url=None if is_production else "/openapi.json",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    """Attach standard HTTP security headers to every API response."""
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    if is_production or request.headers.get("x-forwarded-proto") == "https":
        response.headers["Strict-Transport-Security"] = (
            "max-age=31536000; includeSubDomains"
        )
    return response


app.include_router(user_router)
app.include_router(admin_router)


@app.get("/")
def home() -> dict:
    return {"message": "IITM Backend is running successfully!"}


@app.get("/api/health")
def health() -> dict:
    return {"status": "Backend connected successfully"}


@app.get("/api/health/db")
def db_health() -> JSONResponse:
    ok, message = check_db_connection()
    if ok:
        return JSONResponse(
            status_code=status.HTTP_200_OK,
            content={"status": "connected", "message": message},
        )
    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        content={"status": "disconnected", "message": message},
    )
