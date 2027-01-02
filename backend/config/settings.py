from datetime import date, timedelta
from pathlib import Path

import environ

BASE_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = BASE_DIR.parent / "frontend"

env = environ.Env()
environ.Env.read_env(BASE_DIR / ".env")

SECRET_KEY = env("SECRET_KEY")
DEBUG = env.bool("DEBUG", default=False)
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=["localhost", "127.0.0.1"])
# Render sets this to the service's own onrender.com name.
if render_host := env("RENDER_EXTERNAL_HOSTNAME", default=""):
    ALLOWED_HOSTS.append(render_host)
CSRF_TRUSTED_ORIGINS = env.list("CSRF_TRUSTED_ORIGINS", default=[])

INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "django.contrib.auth",
    "rest_framework",
    "rest_framework_simplejwt.token_blacklist",
    "drf_spectacular",
    "schools",
    "accounts",
    "cashier",
    "academics",
    "chat",
    "files",
    "enrollment",
    "accounting",
    "payroll",
    "insights",
    "announcements",
]

# Set to CF-Connecting-IP on Render: Cloudflare stands in front and overwrites it.
CLIENT_IP_HEADER = env("CLIENT_IP_HEADER", default="")

MIDDLEWARE = [
    "config.middleware.VisitorAddressMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "config.middleware.NoStoreApiMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
X_FRAME_OPTIONS = "SAMEORIGIN"

# WhiteNoise serves the site from the same origin as the API. With DEBUG on it rereads edited files.
WHITENOISE_ROOT = FRONTEND_DIR
WHITENOISE_INDEX_FILE = True


def frame_header(headers, path, url):
    # WhiteNoise answers before the clickjacking middleware runs, so its pages get the header here.
    headers["X-Frame-Options"] = X_FRAME_OPTIONS


WHITENOISE_ADD_HEADERS_FUNCTION = frame_header

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

DATABASES = {"default": env.db("DATABASE_URL")}
# Transaction-mode poolers (Supabase port 6543) cannot keep a cursor open between queries.
DATABASES["default"]["DISABLE_SERVER_SIDE_CURSORS"] = True
# What the hosting plan allows, for the warnings in Platform Reports: the app cannot ask Render. Leave the date blank on a plan that never expires.
DATABASE_LIMIT_MB = env.int("DATABASE_LIMIT_MB", default=1024)
DATABASE_EXPIRES_ON = env("DATABASE_EXPIRES_ON", default="2027-01-25")
DATABASE_EXPIRES_ON = date.fromisoformat(DATABASE_EXPIRES_ON) if DATABASE_EXPIRES_ON else None
# Log in throttles are counted here. Serverless hosts need a shared cache: CACHE_URL=dbcache://django_cache
CACHES = {"default": env.cache("CACHE_URL", default="locmemcache://")}
CACHES["default"].setdefault("OPTIONS", {})["MAX_ENTRIES"] = 10_000  # the default of 300 would drop counts while many addresses try at once
AUTH_USER_MODEL = "accounts.User"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 8}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# Password setup links stop working after this long, and as soon as the password or last login changes.
# Where setup.html lives if the site is not served from the API origin. Empty = same origin as the request.

LANGUAGE_CODE = "en-us"
# Schools are in the Philippines: days and "today" follow this zone. The pages use the same one (js/time.js).
TIME_ZONE = env("TIME_ZONE", default="Asia/Manila")
USE_TZ = True

# Auth cookies. The browser never lets page scripts read the tokens (HttpOnly).
# Production: site and API share a parent domain, so SameSite=Lax is enough.
COOKIE_SECURE = env.bool("COOKIE_SECURE", default=not DEBUG)
AUTH_COOKIE_ACCESS = "lets_access"
AUTH_COOKIE_REFRESH = "lets_refresh"
AUTH_COOKIE_REFRESH_PATH = "/api/v1/auth/"
AUTH_COOKIE_SECURE = COOKIE_SECURE
AUTH_COOKIE_SAMESITE = "Lax"
AUTH_COOKIE_DOMAIN = env("AUTH_COOKIE_DOMAIN", default=None)

# The CSRF cookie must be readable by the page so it can echo the token in a header.
CSRF_COOKIE_SECURE = COOKIE_SECURE
CSRF_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_HTTPONLY = False
CSRF_COOKIE_DOMAIN = AUTH_COOKIE_DOMAIN

if not DEBUG:
    SECURE_SSL_REDIRECT = env.bool("SECURE_SSL_REDIRECT", default=True)
    SECURE_HSTS_SECONDS = 31536000
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=15),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "UPDATE_LAST_LOGIN": False,
}

# Sign-up codes go out through Resend's SMTP server. With no key and DEBUG on, they print in the server window.
# With no key in production nothing can be sent, and sign-up says to try later.
RESEND_API_KEY = env("RESEND_API_KEY", default="")
EMAIL_BACKEND = f"django.core.mail.backends.{'console' if DEBUG and not RESEND_API_KEY else 'smtp'}.EmailBackend"
EMAIL_HOST = "smtp.resend.com"
EMAIL_PORT = 587
EMAIL_USE_TLS = True
EMAIL_HOST_USER = "resend" if RESEND_API_KEY else ""
EMAIL_HOST_PASSWORD = RESEND_API_KEY
EMAIL_TIMEOUT = 10
DEFAULT_FROM_EMAIL = env("EMAIL_FROM", default="LETS Innovations <no-reply@letsinnovations.com>")

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["accounts.authentication.CookieJWTAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES": ["rest_framework.parsers.JSONParser"],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_THROTTLE_CLASSES": ["accounts.throttles.DemoChangesThrottle"],
    "DEFAULT_THROTTLE_RATES": {"login": "10/min", "login_ip": "300/min", "password": "10/min", "demo": "10/hour", "chat": "120/min", "visit": "60/min", "signup_code": "20/hour"},
    # How many proxies sit in front of Django. 0 trusts only the connecting address; X-Forwarded-For is then ignored,
    # so a caller cannot dodge the throttles by inventing it. Set 1 behind a single load balancer. On Render CLIENT_IP_HEADER decides instead.
    "NUM_PROXIES": env.int("NUM_PROXIES", default=0),
}

SPECTACULAR_SETTINGS = {
    "TITLE": "LETS Innovations API",
    "DESCRIPTION": "School Information System. Super admin dashboard endpoints.",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    # Choice sets spelled out here because models cannot be imported while settings load.
    "ENUM_NAME_OVERRIDES": {
        "UserStatusEnum": [("Active", "Active"), ("Invited", "Invited"), ("Suspended", "Suspended")],
        "SchoolStatusEnum": [("Active", "Active"), ("Suspended", "Suspended")],
        "StudentStatusEnum": [("Active", "Active"), ("Inactive", "Inactive")],
        "ApplicationStatusEnum": [("Pending", "Pending"), ("Rejected", "Rejected")],
        "PaymentStatusEnum": [("Posted", "Posted"), ("Voided", "Voided")],
        "GradeLevelEnum": "cashier.models.GRADE_LEVELS",
        "PlanEnum": "schools.models.School.Plan",
    },
}
