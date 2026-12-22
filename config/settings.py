"""
Django settings for the devHive (devHive) project.

Every secret is read from the .env file (see .env.example).
No secret value is ever written in this file.
"""

import os
import sys
from pathlib import Path

import dj_database_url
from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv


# =============================================================================
# Paths and environment
# =============================================================================

# Project root: the folder that contains manage.py
BASE_DIR = Path(__file__).resolve().parent.parent

# Load the variables from .env into os.environ
load_dotenv(BASE_DIR / ".env")


# =============================================================================
# Security
# =============================================================================



def env_list(name):
    """A comma-separated env variable as a list: "a.com, b.com" -> ["a.com", "b.com"]."""
    return [item.strip() for item in os.getenv(name, "").split(",") if item.strip()]


# .env values are strings, so compare the text instead of using bool().
# Safe by default: production is DEBUG=False unless DEBUG=True is set (local .env).
DEBUG = os.getenv("DEBUG", "False").lower() == "true"

SECRET_KEY = os.getenv("SECRET_KEY", "")
if not SECRET_KEY:
    if not DEBUG:
        raise ImproperlyConfigured(
            "SECRET_KEY is not set. Add it to the environment variables "
            "(or set DEBUG=True in .env for local development)."
        )
    # Only for local development
    SECRET_KEY = "django-insecure-dev-only-change-me"

# Railway sets this to the app's public domain, e.g. devhive.up.railway.app
RAILWAY_PUBLIC_DOMAIN = os.getenv("RAILWAY_PUBLIC_DOMAIN", "")

ALLOWED_HOSTS = env_list("ALLOWED_HOSTS")
if RAILWAY_PUBLIC_DOMAIN:
    ALLOWED_HOSTS.append(RAILWAY_PUBLIC_DOMAIN)
ALLOWED_HOSTS += ["localhost", "127.0.0.1"]
ALLOWED_HOSTS = list(dict.fromkeys(ALLOWED_HOSTS))  # drop duplicates, keep the order

# Forms (POST) from these https origins are accepted; without it every form gets 403 behind HTTPS
CSRF_TRUSTED_ORIGINS = env_list("CSRF_TRUSTED_ORIGINS")
if RAILWAY_PUBLIC_DOMAIN:
    CSRF_TRUSTED_ORIGINS.append(f"https://{RAILWAY_PUBLIC_DOMAIN}")

if not DEBUG:
    # Railway's proxy talks HTTPS with the browser and tells Django through this header
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    # Off by default so Railway's internal HTTP health checks don't get redirected in a loop
    SECURE_SSL_REDIRECT = os.getenv("SECURE_SSL_REDIRECT", "False").lower() == "true"


# =============================================================================
# Applications
# =============================================================================

INSTALLED_APPS = [
    # Django defaults
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # Our apps
    "accounts",
    # Partner's apps are added here in his pull request: "workflow", "announcements", "chat"
    "workflow",
    "chat",
    "announcements",
    "projects",
    "notifications",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    # Serves the collected static files (CSS, JS, images) in production
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    # The "new request" window: see workflow/modal.py
    "workflow.modal.ModalRedirectMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

WSGI_APPLICATION = "config.wsgi.application"


# =============================================================================
# Templates
# =============================================================================

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        # Project-wide templates (base.html, etc.)
        "DIRS": [BASE_DIR / "templates"],
        # Also look in each app's templates/ folder
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                # Makes {{ me }} (the logged-in Employee) available in every template
                "accounts.context_processors.current_employee",
                # Unread counts for the bell and the side menu
                "notifications.context_processors.badges",
                "workflow.modal.modal_template",
            ],
        },
    },
]


# =============================================================================
# Database
# =============================================================================

# Railway (PostgreSQL) gives DATABASE_URL; locally there is none, so SQLite is used
DATABASE_URL = os.getenv("DATABASE_URL", "")
if DATABASE_URL:
    DATABASES = {
        "default": dj_database_url.parse(DATABASE_URL, conn_max_age=600, conn_health_checks=True),
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }


# =============================================================================
# Password validation
# =============================================================================

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]


# =============================================================================
# Language and time
# =============================================================================

LANGUAGE_CODE = "ar"
TIME_ZONE = "Asia/Riyadh"
USE_I18N = True
USE_TZ = True


# =============================================================================
# Static files (CSS, JS, images that ship with the code)
# =============================================================================

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
# Where collectstatic gathers everything for production
STATIC_ROOT = BASE_DIR / "staticfiles"

# Production: WhiteNoise serves compressed files with a content hash in their names.
# Local development and tests keep Django's plain storage (no collectstatic needed).
USE_MANIFEST_STATIC = not DEBUG and "test" not in sys.argv
STORAGES = {
    # Uploaded files (media) stay on the normal file system storage
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {
        "BACKEND": (
            "whitenoise.storage.CompressedManifestStaticFilesStorage"
            if USE_MANIFEST_STATIC
            else "django.contrib.staticfiles.storage.StaticFilesStorage"
        ),
    },
}


# =============================================================================
# Media (files uploaded by users)
# =============================================================================

# Uploads (e.g. certificates) are PRIVATE. They are NOT routed in urls.py;
# they are downloaded only through views that check the user has access.
#
# On Railway the disk is reset on every redeploy, so uploaded files are LOST
# unless MEDIA_ROOT points to a Railway volume (e.g. MEDIA_ROOT=/data/media)
# or the files are moved to cloud storage (django-storages).
MEDIA_ROOT = Path(os.getenv("MEDIA_ROOT", BASE_DIR / "media"))


# =============================================================================
# Authentication redirects
# =============================================================================

LOGIN_URL = "accounts:login"
LOGIN_REDIRECT_URL = "workflow:dashboard"
LOGOUT_REDIRECT_URL = "accounts:landing"

# A form with a missing or expired CSRF token shows our friendly 403 page
CSRF_FAILURE_VIEW = "config.views.csrf_failure"


# =============================================================================
# devHive custom settings
# =============================================================================

# Moyasar payment gateway (test mode)
MOYASAR_PUBLISHABLE_KEY = os.getenv("MOYASAR_PUBLISHABLE_KEY", "")
MOYASAR_SECRET_KEY = os.getenv("MOYASAR_SECRET_KEY", "")

# AI assistant
AI_API_KEY = os.getenv("AI_API_KEY", "")
AI_MODEL = os.getenv("AI_MODEL", "claude-haiku-5-5")

# Largest file a user may upload: 5 MB
MAX_UPLOAD_SIZE = 5 * 1024 * 1024


# =============================================================================
# Email
# =============================================================================

EMAIL_HOST_USER = os.getenv("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.getenv("EMAIL_HOST_PASSWORD", "")

if EMAIL_HOST_USER and EMAIL_HOST_PASSWORD:
    # Real emails through Gmail SMTP
    EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
    EMAIL_HOST = "smtp.gmail.com"
    EMAIL_PORT = 587
    EMAIL_USE_TLS = True
    DEFAULT_FROM_EMAIL = f"devHive <{EMAIL_HOST_USER}>"
else:
    # No account configured: print emails in the terminal instead
    EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"

EMAIL_TIMEOUT = 15

# Links inside notification emails point here (no request is available to build them)
SITE_URL = os.getenv(
    "SITE_URL",
    f"https://{RAILWAY_PUBLIC_DOMAIN}" if RAILWAY_PUBLIC_DOMAIN else "http://127.0.0.1:8000",
)

# Send notification emails in a background thread so pages don't wait for Gmail.
# Tests send them right away so they can check django.core.mail.outbox.
EMAIL_ASYNC = "test" not in sys.argv


# =============================================================================
# Misc
# =============================================================================

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"


# =============================================================================
# Logging: errors go to the console, so they show in Railway's Deploy Logs
# =============================================================================

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "simple": {"format": "{levelname} {asctime} {name}: {message}", "style": "{"},
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "simple"},
    },
    "root": {"handlers": ["console"], "level": "WARNING"},
    "loggers": {
        "django": {"handlers": ["console"], "level": os.getenv(
            "DJANGO_LOG_LEVEL", "ERROR" if "test" in sys.argv else "WARNING"
        ), "propagate": False},
    },
}
