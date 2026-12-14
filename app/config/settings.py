import os
from pathlib import Path
from urllib.parse import urlsplit

from django.core.exceptions import ImproperlyConfigured

from catalog.labels import HTTPS_ORIGIN, MAX_ORIGIN_LENGTH

BASE_DIR = Path(__file__).resolve().parent.parent
RELEASE_MODE = os.getenv("QRTRAIL_RELEASE") == "1"
DEMO_MODE = not RELEASE_MODE and os.getenv("QRTRAIL_DEMO") == "1"
DEBUG = DEMO_MODE
SECRET_KEY = os.environ["DJANGO_SECRET_KEY"]
ALLOWED_HOSTS = os.getenv("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")
QR_ORIGIN = os.environ["QRTRAIL_QR_ORIGIN"]
if len(QR_ORIGIN) > MAX_ORIGIN_LENGTH or not HTTPS_ORIGIN.fullmatch(QR_ORIGIN):
    raise ImproperlyConfigured("QRTRAIL_QR_ORIGIN must be a canonical HTTPS origin.")

PUBLIC_ORIGIN = os.environ["QRTRAIL_PUBLIC_ORIGIN"].rstrip("/")
origin = urlsplit(PUBLIC_ORIGIN)
local_http = DEMO_MODE and origin.scheme == "http" and origin.hostname in {"localhost", "127.0.0.1"}
if (
    (origin.scheme != "https" and not local_http)
    or not origin.hostname or origin.username is not None
    or origin.path or origin.query or origin.fragment
):
    raise ImproperlyConfigured("QRTRAIL_PUBLIC_ORIGIN must be the installation origin.")

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "identifiers",
    "accounts",
    "catalog",
    "movements",
    "scanning",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
]
if RELEASE_MODE:
    MIDDLEWARE.insert(1, "whitenoise.middleware.WhiteNoiseMiddleware")
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = True
    SECURE_HSTS_SECONDS = 86400

AUTHENTICATION_BACKENDS = ["accounts.access.RoleBackend"]
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 12}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
]
ROOT_URLCONF = "config.urls"
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {"context_processors": [
            "django.template.context_processors.request",
            "django.contrib.messages.context_processors.messages",
            "accounts.interface.navigation",
        ]},
    }
]
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.mysql",
        "HOST": os.getenv("MYSQL_HOST", "127.0.0.1"),
        "PORT": os.getenv("MYSQL_PORT", "3306"),
        "NAME": os.environ["MYSQL_DATABASE"],
        "USER": os.environ["MYSQL_USER"],
        "PASSWORD": os.environ["MYSQL_PASSWORD"],
        "TEST": {"NAME": "qrtrailtest"},
        "OPTIONS": {"charset": "utf8mb4", "init_command": "SET sql_mode='STRICT_TRANS_TABLES'"},
    }
}

EMAIL_HOST = os.environ["EMAIL_HOST"]
EMAIL_PORT = int(os.getenv("EMAIL_PORT", "587"))
EMAIL_HOST_USER = os.getenv("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.getenv("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = os.getenv("EMAIL_USE_TLS") == "1"
EMAIL_USE_SSL = os.getenv("EMAIL_USE_SSL") == "1"
EMAIL_TIMEOUT = 5
DEFAULT_FROM_EMAIL = os.environ["DEFAULT_FROM_EMAIL"]

LANGUAGE_CODE = "ru"
TIME_ZONE = "UTC"
USE_TZ = True
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR.parent / "collected-static"
STATICFILES_DIRS = [BASE_DIR / "static"]
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "access_status"
LOGOUT_REDIRECT_URL = "login"
SESSION_COOKIE_SECURE = not local_http
CSRF_COOKIE_SECURE = not local_http
SECURE_REFERRER_POLICY = "same-origin"
