"""
Django settings for NFC Medical ID project.

Secrets are read from environment variables via python-decouple.
Never hardcode secrets here.
"""

from pathlib import Path
from decouple import config, Csv
from datetime import timedelta
import dj_database_url

BASE_DIR = Path(__file__).resolve().parent.parent

# ── Security ──────────────────────────────────────────────────────────────────
SECRET_KEY = config("SECRET_KEY", default="django-insecure-render-nfc-medical-key-2026")
DEBUG = config("DEBUG", default=False, cast=bool)
ALLOWED_HOSTS = config("ALLOWED_HOSTS", default="*", cast=Csv())

# ── Application definition ────────────────────────────────────────────────────
INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # Third-party
    "rest_framework",
    "rest_framework_simplejwt",
    "rest_framework_simplejwt.token_blacklist",
    "corsheaders",
    # Local
    "api",
]

MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",          # must be first
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "api.middleware.SecurityHeadersMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

import sys

# ── Database ──────────────────────────────────────────────────────────────────
_default_db_url = f"sqlite:///{BASE_DIR / 'db.sqlite3'}"
_active_db_url = _default_db_url if "test" in sys.argv else config("DATABASE_URL", default=_default_db_url)
_is_local_runserver = "runserver" in sys.argv
DATABASES = {
    "default": dj_database_url.config(
        default=_active_db_url,
        conn_max_age=0 if _is_local_runserver else 600,
        conn_health_checks=not _is_local_runserver,
    )
}
# shortcut: using ephemeral SQLite when DATABASE_URL is unset; upgrade to PostgreSQL for persistence
if not DEBUG and not config("DATABASE_URL", default=None):
    import warnings
    warnings.warn("CRITICAL: DATABASE_URL not set in production. Ephemeral SQLite will reset on container restart!")

# ── Auth ──────────────────────────────────────────────────────────────────────
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

if "test" in sys.argv:
    PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]

# ── Internationalization ──────────────────────────────────────────────────────
LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

# ── Static files ──────────────────────────────────────────────────────────────
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"
FILE_UPLOAD_MAX_MEMORY_SIZE = 2 * 1024 * 1024  # 2 MB max in-memory upload limit
DATA_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024  # 5 MB max request body size

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ── Cache (required by django-ratelimit) ──────────────────────────────────────
# LocMemCache works per-process. In production with multiple workers,
# replace with a shared backend (e.g. Redis via django-redis) so rate limiting
# is enforced consistently across all worker processes.
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "nfcmedical",
    }
}

# ── Django REST Framework ─────────────────────────────────────────────────────
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "api.authentication.QueryOrHeaderJWTAuthentication",
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": (
        "rest_framework.permissions.IsAuthenticated",
    ),
    "DEFAULT_THROTTLE_CLASSES": (
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
    ),
    "DEFAULT_THROTTLE_RATES": {
        "anon": "120/minute",
        "user": "600/minute",
        "doctor_auth": "10/minute",
        "biometric_verify": "15/minute",
        "biometric_enroll": "10/minute",
        "biometric_liveness": "30/minute",
        "whatsapp_otp": "15/minute",
    },
    # Never expose internal error details to clients
    "EXCEPTION_HANDLER": "api.exceptions.custom_exception_handler",
}

# ── SimpleJWT ─────────────────────────────────────────────────────────────────
SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=15),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "ALGORITHM": "HS256",
    "SIGNING_KEY": SECRET_KEY,
    "AUTH_HEADER_TYPES": ("Bearer",),
    # Do not leak user details in the token payload beyond the minimum
    "USER_ID_FIELD": "id",
    "USER_ID_CLAIM": "user_id",
}
from corsheaders.defaults import default_headers

CORS_ALLOWED_ORIGINS = config(
    "CORS_ALLOWED_ORIGINS",
    default="http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000,http://127.0.0.1:3000,https://nfc-emergency.vercel.app,https://nfc-emergency-git-main-manoj70-s.vercel.app",
    cast=Csv(),
)
CORS_ALLOWED_ORIGIN_REGEXES = [
    r"^https:\/\/.*\.vercel\.app$",
    r"^https:\/\/.*\.trycloudflare\.com$",
    r"^https:\/\/.*\.pages\.dev$",
    r"^http:\/\/(localhost|127\.0\.0\.1)(:\d+)?$",
]
CORS_ALLOW_CREDENTIALS = True
CORS_ALLOW_ALL_ORIGINS = config("CORS_ALLOW_ALL_ORIGINS", default=False, cast=bool)
CORS_ALLOW_HEADERS = list(default_headers) + [
    "x-device-id",
    "x-device-name",
]

# ── Security headers (enforce in production via reverse proxy / HTTPS) ────────
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_BROWSER_XSS_FILTER = True
X_FRAME_OPTIONS = "DENY"
SESSION_COOKIE_HTTPONLY = True
CSRF_COOKIE_HTTPONLY = True

if not DEBUG:
    SECURE_HSTS_SECONDS = 31536000
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True
    SECURE_SSL_REDIRECT = True
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True

# ── Logging (never log request bodies or sensitive fields) ────────────────────
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "standard": {
            "format": "{levelname} {asctime} {module}: {message}",
            "style": "{",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "standard",
        },
    },
    "loggers": {
        "django": {
            "handlers": ["console"],
            "level": "WARNING",
            "propagate": False,
        },
        "api": {
            "handlers": ["console"],
            "level": "INFO",
            "propagate": False,
        },
    },
}

# ── Frontend URL for NFC Tag and QR Code URLs ──────────────────────────────────
FRONTEND_URL = config("FRONTEND_URL", default="https://nfc-emergency.vercel.app")


# ── Face Biometric Authentication ─────────────────────────────────────────────
import json as _json
import os

# AES-256-GCM master key (32 bytes base64/hex) stored outside the database in env.
BIOMETRIC_KEY_VERSION = config('BIOMETRIC_KEY_VERSION', default='v1')
BIOMETRIC_AES_KEY = config('BIOMETRIC_AES_KEY', default='')
_raw_keys_json = config('BIOMETRIC_ENCRYPTION_KEYS_JSON', default='{}')
try:
    BIOMETRIC_ENCRYPTION_KEYS = _json.loads(_raw_keys_json) if _raw_keys_json else {}
except Exception:
    BIOMETRIC_ENCRYPTION_KEYS = {}

# Legacy Fernet fallback key for existing non-ArcFace migration/backward compatibility
FACE_ENCRYPTION_KEY = config(
    'FACE_ENCRYPTION_KEY',
    default='p0bVTz_N2BoFl3qmX7dOdLRzJiP4UZIVjJoLBvD9tHc=',  # DEMO ONLY – replace in prod
)
FACE_ARC_SIMILARITY_THRESHOLD = config('FACE_ARC_SIMILARITY_THRESHOLD', default=0.38, cast=float)
FACE_DISTANCE_THRESHOLD = config('FACE_DISTANCE_THRESHOLD', default=0.62, cast=float)
FACE_PAD_MIN_SCORE = config('FACE_PAD_MIN_SCORE', default=0.60, cast=float)
FACE_MIN_BLUR_VARIANCE = config('FACE_MIN_BLUR_VARIANCE', default=35.0, cast=float)
FACE_MIN_BRIGHTNESS = config('FACE_MIN_BRIGHTNESS', default=35.0, cast=float)
FACE_MAX_BRIGHTNESS = config('FACE_MAX_BRIGHTNESS', default=235.0, cast=float)
FACE_CHALLENGE_TTL_SECONDS = config('FACE_CHALLENGE_TTL_SECONDS', default=180, cast=int)
FACE_MAX_ATTEMPTS = config('FACE_MAX_ATTEMPTS', default=5, cast=int)
FACE_PROGRESSIVE_DELAY_BASE_SECONDS = config('FACE_PROGRESSIVE_DELAY_BASE_SECONDS', default=2, cast=int)
FACE_PENDING_TOKEN_TTL_MINUTES = config('FACE_PENDING_TOKEN_TTL_MINUTES', default=10, cast=int)
FACE_LIVENESS_PIXEL_DIFF_THRESHOLD = config('FACE_LIVENESS_PIXEL_DIFF_THRESHOLD', default=0.4, cast=float)
IS_LOW_MEMORY_ENV = config(
    'BIOMETRIC_LOW_MEMORY',
    default=(os.environ.get('RENDER', '').lower() == 'true'),
    cast=bool,
)
FACE_RECOGNITION_BACKEND = config(
    'FACE_RECOGNITION_BACKEND',
    default=('sface' if IS_LOW_MEMORY_ENV else 'arcface'),
)
ENABLE_MEDIAPIPE = config('ENABLE_MEDIAPIPE', default=True, cast=bool)
BIOMETRIC_RETENTION_DAYS = config('BIOMETRIC_RETENTION_DAYS', default=365, cast=int)
DEEPFACE_HOME = config('DEEPFACE_HOME', default=str(BASE_DIR))
os.environ['DEEPFACE_HOME'] = DEEPFACE_HOME

# ── Twilio Automatic Emergency SMS & WhatsApp Dispatch ───────────────────────
TWILIO_ACCOUNT_SID = config("TWILIO_ACCOUNT_SID", default="")
TWILIO_AUTH_TOKEN = config("TWILIO_AUTH_TOKEN", default="")
TWILIO_PHONE_NUMBER = config("TWILIO_PHONE_NUMBER", default="")
TWILIO_WHATSAPP_NUMBER = config("TWILIO_WHATSAPP_NUMBER", default="")
TWILIO_API_KEY_SID = config("TWILIO_API_KEY_SID", default="")
TWILIO_API_KEY_SECRET = config("TWILIO_API_KEY_SECRET", default="")
TWILIO_TWIML_APP_SID = config("TWILIO_TWIML_APP_SID", default="")

# ── NVIDIA NIM Document Extraction (OpenAI-compatible) ───────────────────────
NIM_BASE_URL = config("NIM_BASE_URL", default="https://integrate.api.nvidia.com/v1")
NIM_API_KEY = config("NIM_API_KEY", default="")
NIM_MODEL = config("NIM_MODEL", default="nvidia/nemotron-3.5-super-vl-120b-a12b")
NIM_TIMEOUT_SECONDS = config("NIM_TIMEOUT_SECONDS", default=25, cast=int)

# ── Authorized Doctor Session, Verification & Billing Configuration ──────────
ACCESS_SESSION_DURATION_MINUTES = config("ACCESS_SESSION_DURATION_MINUTES", default=60, cast=int)
PATIENT_VERIFICATION_FIELDS = config("PATIENT_VERIFICATION_FIELDS", default="blood_group,identity", cast=Csv())
DOCTOR_BILLING_PRICE_LIST = {
    "CONSULTATION": "500.00",
    "FOLLOW_UP": "300.00",
    "EMERGENCY_TRIAGE": "1200.00",
    "LAB_PANEL": "800.00",
    "PRESCRIPTION_REVIEW": "250.00",
    "BED_DAY_RATE": "1500.00",
}

HOSPITAL_FIXED_TARIFF = {
    "doctor": {
        "CONSULTATION": {"code": "CONSULTATION", "label": "Doctor Consultation (Outpatient)", "amount": "500.00"},
        "FOLLOW_UP": {"code": "FOLLOW_UP", "label": "Doctor Follow-Up Consultation", "amount": "300.00"},
        "EMERGENCY_TRIAGE": {"code": "EMERGENCY_TRIAGE", "label": "Doctor Emergency Consultation", "amount": "1200.00"},
    },
    "medicines": {
        "DOLO 650MG": {"code": "MED_DOLO_650", "label": "Dolo 650mg", "amount": "40.00"},
        "DOLO 500MG": {"code": "MED_DOLO_500", "label": "Dolo 500mg", "amount": "35.00"},
        "PARACETAMOL 500MG": {"code": "MED_PARACETAMOL_500", "label": "Paracetamol 500mg", "amount": "50.00"},
        "PARACETAMOL 650MG": {"code": "MED_PARACETAMOL_650", "label": "Paracetamol 650mg", "amount": "55.00"},
        "DOMPERIDONE 10MG": {"code": "MED_DOMPERIDONE_10", "label": "Domperidone 10mg", "amount": "65.00"},
        "DOXYCYCLINE 100MG": {"code": "MED_DOXYCYCLINE_100", "label": "Doxycycline 100mg", "amount": "110.00"},
        "AZITHROMYCIN 500MG": {"code": "MED_AZITHROMYCIN_500", "label": "Azithromycin 500mg", "amount": "180.00"},
        "AZITHROMYCIN 250MG": {"code": "MED_AZITHROMYCIN_250", "label": "Azithromycin 250mg", "amount": "120.00"},
        "AMOXICILLIN 500MG": {"code": "MED_AMOXICILLIN_500", "label": "Amoxicillin 500mg", "amount": "150.00"},
        "AUGMENTIN 625MG": {"code": "MED_AUGMENTIN_625", "label": "Augmentin 625mg", "amount": "220.00"},
        "CEFIXIME 200MG": {"code": "MED_CEFIXIME_200", "label": "Cefixime 200mg", "amount": "190.00"},
        "CIPROFLOXACIN 500MG": {"code": "MED_CIPRO_500", "label": "Ciprofloxacin 500mg", "amount": "140.00"},
        "METRONIDAZOLE 400MG": {"code": "MED_METRONIDAZOLE_400", "label": "Metronidazole 400mg", "amount": "75.00"},
        "OFLOXACIN 200MG": {"code": "MED_OFLOXACIN_200", "label": "Ofloxacin 200mg", "amount": "130.00"},
        "IBUPROFEN 400MG": {"code": "MED_IBUPROFEN_400", "label": "Ibuprofen 400mg", "amount": "60.00"},
        "DICLOFENAC 50MG": {"code": "MED_DICLOFENAC_50", "label": "Diclofenac 50mg", "amount": "70.00"},
        "ACECLOFENAC 100MG": {"code": "MED_ACECLOFENAC_100", "label": "Aceclofenac 100mg", "amount": "85.00"},
        "PANTOPRAZOLE 40MG": {"code": "MED_PANTOPRAZOLE_40", "label": "Pantoprazole 40mg", "amount": "95.00"},
        "OMEPRAZOLE 20MG": {"code": "MED_OMEPRAZOLE_20", "label": "Omeprazole 20mg", "amount": "90.00"},
        "RABEPRAZOLE 20MG": {"code": "MED_RABEPRAZOLE_20", "label": "Rabeprazole 20mg", "amount": "100.00"},
        "ONDANSETRON 4MG": {"code": "MED_ONDANSETRON_4", "label": "Ondansetron 4mg", "amount": "80.00"},
        "CETIRIZINE 10MG": {"code": "MED_CETIRIZINE_10", "label": "Cetirizine 10mg", "amount": "40.00"},
        "LEVOCETIRIZINE 5MG": {"code": "MED_LEVOCETIRIZINE_5", "label": "Levocetirizine 5mg", "amount": "55.00"},
        "MONTELUKAST 10MG": {"code": "MED_MONTELUKAST_10", "label": "Montelukast 10mg", "amount": "140.00"},
        "SALBUTAMOL 4MG": {"code": "MED_SALBUTAMOL_4", "label": "Salbutamol 4mg", "amount": "60.00"},
        "PREDNISOLONE 10MG": {"code": "MED_PREDNISOLONE_10", "label": "Prednisolone 10mg", "amount": "70.00"},
        "COUGH SYRUP (100ML)": {"code": "MED_COUGH_SYRUP", "label": "Cough Syrup (100ml)", "amount": "120.00"},
        "METFORMIN 500MG": {"code": "MED_METFORMIN_500", "label": "Metformin 500mg", "amount": "80.00"},
        "METFORMIN 850MG": {"code": "MED_METFORMIN_850", "label": "Metformin 850mg", "amount": "95.00"},
        "ATORVASTATIN 10MG": {"code": "MED_ATORVASTATIN_10", "label": "Atorvastatin 10mg", "amount": "110.00"},
        "ATORVASTATIN 20MG": {"code": "MED_ATORVASTATIN_20", "label": "Atorvastatin 20mg", "amount": "145.00"},
        "AMLODIPINE 5MG": {"code": "MED_AMLODIPINE_5", "label": "Amlodipine 5mg", "amount": "75.00"},
        "LOSARTAN 50MG": {"code": "MED_LOSARTAN_50", "label": "Losartan 50mg", "amount": "90.00"},
        "TELMISARTAN 40MG": {"code": "MED_TELMISARTAN_40", "label": "Telmisartan 40mg", "amount": "115.00"},
        "ASPIRIN 75MG": {"code": "MED_ASPIRIN_75", "label": "Aspirin 75mg", "amount": "45.00"},
        "CLOPIDOGREL 75MG": {"code": "MED_CLOPIDOGREL_75", "label": "Clopidogrel 75mg", "amount": "130.00"},
        "VITAMIN D3 60000IU": {"code": "MED_VIT_D3", "label": "Vitamin D3 60000IU", "amount": "160.00"},
        "B-COMPLEX FORTE 500MG": {"code": "MED_BCOMPLEX", "label": "B-Complex Forte 500mg", "amount": "70.00"},
        "ORS SACHET 21.8G": {"code": "MED_ORS", "label": "ORS Sachet 21.8g", "amount": "35.00"},
        "DEFAULT_MEDICINE": {"code": "MED_STANDARD", "label": "Prescribed Medicine (Standard)", "amount": "120.00"},
    },
    "xrays": {
        "CHEST X-RAY": {"code": "XRAY_CHEST", "label": "Chest X-Ray", "amount": "600.00"},
        "HAND / WRIST X-RAY": {"code": "XRAY_HAND", "label": "Hand / Wrist X-Ray", "amount": "500.00"},
        "KNEE / LEG X-RAY": {"code": "XRAY_KNEE", "label": "Knee / Leg X-Ray", "amount": "650.00"},
        "SPINE X-RAY": {"code": "XRAY_SPINE", "label": "Spine X-Ray", "amount": "850.00"},
        "ABDOMINAL X-RAY": {"code": "XRAY_ABDOMEN", "label": "Abdominal X-Ray", "amount": "700.00"},
        "DENTAL X-RAY": {"code": "XRAY_DENTAL", "label": "Dental X-Ray", "amount": "400.00"},
        "CBC / LAB PANEL": {"code": "LAB_PANEL", "label": "CBC / Lab Panel", "amount": "800.00"},
        "STANDARD X-RAY": {"code": "XRAY_STANDARD", "label": "Standard X-Ray", "amount": "600.00"},
    },
}

# ── Simulated Insurer Demo Thresholds (Assumptions, not sourced figures) ─────
# Assumption: single line-item amounts above this threshold are flagged for closer review.
INSURER_MAX_ITEM_AMOUNT = config("INSURER_MAX_ITEM_AMOUNT", default="25000.00")
# Assumption: NIM confidence below this cut-off forces at least 'review' suggestion.
INSURER_AI_CONFIDENCE_CUTOFF = config("INSURER_AI_CONFIDENCE_CUTOFF", default="0.65", cast=float)

# ── Meta WhatsApp Cloud API (OTP Password Recovery for Patient & Doctor) ─────
META_WHATSAPP_TOKEN = config("META_WHATSAPP_TOKEN", default="")
META_WHATSAPP_PHONE_NUMBER_ID = config("META_WHATSAPP_PHONE_NUMBER_ID", default="")
META_WHATSAPP_OTP_TEMPLATE = config("META_WHATSAPP_OTP_TEMPLATE", default="")
META_WHATSAPP_API_VERSION = config("META_WHATSAPP_API_VERSION", default="v21.0")
META_WHATSAPP_LANG = config("META_WHATSAPP_LANG", default="en_US")
