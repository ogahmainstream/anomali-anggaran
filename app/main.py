from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI, Request, status
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.config import BASE_DIR, DATABASE_PATH, MODEL_PATH, UPLOAD_DIR
from app.database import init_db
from app.detector import load_model
from app.routers.api import router as api_router
from app.routers.pages import router as pages_router
from app.services.scheduler_service import start_scheduler, stop_scheduler

logger = logging.getLogger("anomali_anggaran")
_model_info: dict = {}


@asynccontextmanager
async def lifespan(application: FastAPI):
    global _model_info
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    init_db()
    _model_info = load_model(MODEL_PATH)
    start_scheduler()
    try:
        yield
    finally:
        stop_scheduler()


app = FastAPI(title="Anomali Anggaran", lifespan=lifespan)

# Middleware HTTP Response Security Headers (Kompatibel dengan Iframe Hugging Face Spaces)
@app.middleware("http")
async def security_headers_middleware(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(self)"
    response.headers["Content-Security-Policy"] = "frame-ancestors 'self';"
    return response


# Global Exception Handler untuk Menutup Kebocoran Stack Trace Internal
@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    logger.exception("Terjadi kesalahan internal tidak terduga pada %s: %s", request.url.path, exc)
    if request.url.path.startswith("/api/"):
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "status": "error",
                "detail": "Terjadi kesalahan internal pada server. Silakan coba beberapa saat lagi.",
            },
        )
    return HTMLResponse(
        content="""<!DOCTYPE html>
<html lang="id">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Kendala Teknis - Anomali Anggaran</title>
</head>
<body style="font-family:sans-serif;text-align:center;padding:50px 20px;background:#FAFAF8;color:#1A1A1A;">
  <h1 style="color:#1B3A5C;font-size:24px;">Terjadi Kendala Teknis</h1>
  <p style="color:#5C5C5C;max-width:500px;margin:12px auto;line-height:1.6;">
    Maaf, terjadi kesalahan internal pada sistem server. Silakan kembali ke <a href="/" style="color:#1B3A5C;font-weight:bold;text-decoration:underline;">Beranda</a> atau coba beberapa saat lagi.
  </p>
</body>
</html>""",
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
    )


static_dir = BASE_DIR / "static"
static_dir.mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

app.include_router(api_router)
app.include_router(pages_router)


# Endpoint Healthcheck Ringkas & Terisolasi (Bebas Kebocoran Path Absolut Server)
@app.get("/health")
async def health():
    return {
        "status": "ok",
        "database": "connected",
        "ai_model": "loaded" if _model_info.get("loaded", False) else "unloaded",
    }
