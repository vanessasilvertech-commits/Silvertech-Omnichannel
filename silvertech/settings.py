"""
Django settings for silvertech project.

Gerenciamento de configurações via django-environ:
- Lê variáveis do arquivo .env na raiz do projeto.
- Variáveis críticas do WhatsApp são validadas na inicialização (boot-time),
  impedindo que o servidor suba com configurações incompletas em produção.
"""

from datetime import timedelta
from pathlib import Path

import environ

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent.parent

# ---------------------------------------------------------------------------
# django-environ — carregamento do .env
# ---------------------------------------------------------------------------

env = environ.Env(
    # Valores padrão e tipos esperados para cada variável.
    DEBUG=(bool, False),
    ALLOWED_HOSTS=(list, []),
    POSTGRES_DB=(str, 'silvertech'),
    POSTGRES_USER=(str, 'postgres'),
    POSTGRES_PASSWORD=(str, ''),
    POSTGRES_HOST=(str, 'localhost'),
    POSTGRES_PORT=(int, 5432),
    POSTGRES_CONN_MAX_AGE=(int, 60),
    REDIS_HOST=(str, '127.0.0.1'),
    REDIS_PORT=(int, 6379),
    REDIS_DB=(int, 0),
    CELERY_BROKER_URL=(str, 'redis://127.0.0.1:6379/0'),
    CELERY_RESULT_BACKEND=(str, 'redis://127.0.0.1:6379/0'),
    WHATSAPP_VERIFY_TOKEN=(str, ''),
    WHATSAPP_ACCESS_TOKEN=(str, ''),
    WHATSAPP_PHONE_NUMBER_ID=(str, ''),
)

# Lê o .env se existir (em produção as vars vêm direto do ambiente do SO).
environ.Env.read_env(BASE_DIR / '.env')

# ---------------------------------------------------------------------------
# Validação de boot — variáveis críticas do WhatsApp
#
# Em DEBUG=False (produção/staging) a ausência de qualquer uma dessas
# variáveis levanta ImproperlyConfigured imediatamente, antes de qualquer
# request ser processado.
# ---------------------------------------------------------------------------

DEBUG = env('DEBUG')

if not DEBUG:
    _WHATSAPP_REQUIRED = (
        'WHATSAPP_VERIFY_TOKEN',
        'WHATSAPP_ACCESS_TOKEN',
        'WHATSAPP_PHONE_NUMBER_ID',
    )
    _missing = [var for var in _WHATSAPP_REQUIRED if not env(var)]
    if _missing:
        from django.core.exceptions import ImproperlyConfigured
        raise ImproperlyConfigured(
            'As seguintes variáveis de ambiente obrigatórias do WhatsApp não '
            f'estão configuradas: {", ".join(_missing)}. '
            'Preencha o arquivo .env ou defina-as no ambiente antes de iniciar '
            'o servidor em produção.'
        )

# ---------------------------------------------------------------------------
# Segurança
# ---------------------------------------------------------------------------

SECRET_KEY = env('SECRET_KEY')
ALLOWED_HOSTS = env('ALLOWED_HOSTS')

# ---------------------------------------------------------------------------
# Apps instalados
# ---------------------------------------------------------------------------

INSTALLED_APPS = [
    'channels',
    'django_eventstream',
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    # API, CORS e domínio
    'corsheaders',
    'rest_framework',
    'django_filters',
    'rest_framework_simplejwt',
    'drf_spectacular',
    'core',
    'workspaces',
    'crm',
    'omnichannel',
]

# Modelo de usuário customizado (login por e-mail, roles da plataforma).
AUTH_USER_MODEL = 'core.CustomUser'

# ---------------------------------------------------------------------------
# Middleware
# ---------------------------------------------------------------------------

MIDDLEWARE = [
    'corsheaders.middleware.CorsMiddleware',
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'silvertech.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'silvertech.wsgi.application'
ASGI_APPLICATION = 'silvertech.asgi.application'

# ---------------------------------------------------------------------------
# Channels + Redis (tempo real)
# ---------------------------------------------------------------------------

CHANNEL_LAYERS = {
    'default': {
        'BACKEND': 'channels_redis.core.RedisChannelLayer',
        'CONFIG': {
            'hosts': [(env('REDIS_HOST'), env('REDIS_PORT'))],
        },
    },
}

# django-eventstream — publicação multiprocesso via Redis.
EVENTSTREAM_REDIS = {
    'host': env('REDIS_HOST'),
    'port': env('REDIS_PORT'),
    'db': env('REDIS_DB'),
}
EVENTSTREAM_CHANNELMANAGER_CLASS = 'omnichannel.channelmanager.WorkspaceChannelManager'

# ---------------------------------------------------------------------------
# Celery
# ---------------------------------------------------------------------------

CELERY_BROKER_URL = env('CELERY_BROKER_URL')
CELERY_RESULT_BACKEND = env('CELERY_RESULT_BACKEND')
CELERY_ACCEPT_CONTENT = ['json']
CELERY_TASK_SERIALIZER = 'json'
CELERY_RESULT_SERIALIZER = 'json'

# ---------------------------------------------------------------------------
# Banco de dados
# ---------------------------------------------------------------------------

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': env('POSTGRES_DB'),
        'USER': env('POSTGRES_USER'),
        'PASSWORD': env('POSTGRES_PASSWORD'),
        'HOST': env('POSTGRES_HOST'),
        'PORT': env('POSTGRES_PORT'),
        'CONN_MAX_AGE': env('POSTGRES_CONN_MAX_AGE'),
    }
}

# ---------------------------------------------------------------------------
# Django REST Framework
# ---------------------------------------------------------------------------

REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': (
        'rest_framework_simplejwt.authentication.JWTAuthentication',
        'rest_framework.authentication.SessionAuthentication',
    ),
    'DEFAULT_PERMISSION_CLASSES': (
        'rest_framework.permissions.IsAuthenticated',
    ),
    'DEFAULT_SCHEMA_CLASS': 'drf_spectacular.openapi.AutoSchema',
}

# Simple JWT — tempos de vida padrão para access/refresh.
SIMPLE_JWT = {
    'ACCESS_TOKEN_LIFETIME': timedelta(minutes=60),
    'REFRESH_TOKEN_LIFETIME': timedelta(days=7),
}

# ---------------------------------------------------------------------------
# CORS / SSE
# ---------------------------------------------------------------------------

CORS_ALLOWED_ORIGINS = [
    'http://localhost:3000',
    'http://127.0.0.1:3000',
]
EVENTSTREAM_ALLOW_ORIGINS = CORS_ALLOWED_ORIGINS

# ---------------------------------------------------------------------------
# WhatsApp Cloud API (Meta)
# ---------------------------------------------------------------------------

WHATSAPP_VERIFY_TOKEN = env('WHATSAPP_VERIFY_TOKEN')
WHATSAPP_ACCESS_TOKEN = env('WHATSAPP_ACCESS_TOKEN')
WHATSAPP_PHONE_NUMBER_ID = env('WHATSAPP_PHONE_NUMBER_ID')

# ---------------------------------------------------------------------------
# Internacionalização
# ---------------------------------------------------------------------------

LANGUAGE_CODE = 'pt-br'
TIME_ZONE = 'UTC'
USE_I18N = True
USE_TZ = True

# ---------------------------------------------------------------------------
# Arquivos estáticos
# ---------------------------------------------------------------------------

STATIC_URL = 'static/'
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# ---------------------------------------------------------------------------
# Validação de senhas
# ---------------------------------------------------------------------------

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]
