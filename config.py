"""
Configuration settings for the Trip Planner application.
Supports local development, TiDB Cloud Serverless MySQL, and cloud production deployment on Render.
"""
import os
import urllib.parse

BASE_DIR = os.path.abspath(os.path.dirname(__file__))

# 1. Try loading .env via python-dotenv if available, else manual parser
try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(BASE_DIR, '.env'))
except ImportError:
    env_file = os.path.join(BASE_DIR, '.env')
    if os.path.exists(env_file):
        with open(env_file, 'r', encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith('#') and '=' in line:
                    key, val = line.split('=', 1)
                    os.environ.setdefault(key.strip(), val.strip().strip('"').strip("'"))


class Config:
    SECRET_KEY = os.environ.get('SECRET_KEY', 'trip-planner-cloud-secure-secret-key-2026')
    FLASK_ENV = os.environ.get('FLASK_ENV', 'development')

    # Cloud / Local Database Configuration
    DATABASE_URL = os.environ.get('DATABASE_URL')

    DB_HOST = os.environ.get('DB_HOST', 'localhost')
    DB_PORT = int(os.environ.get('DB_PORT', 3306))
    DB_USER = os.environ.get('DB_USER', 'root')
    DB_PASSWORD = os.environ.get('DB_PASSWORD', 'gowtham@69')
    DB_NAME = os.environ.get('DB_NAME', 'trip_planner')
    DB_SSL = os.environ.get('DB_SSL', 'false').lower() in ('true', '1', 'yes')

    # Parse DATABASE_URL if provided (Standard on Render / TiDB Cloud)
    if DATABASE_URL:
        clean_url = DATABASE_URL
        if '://' in DATABASE_URL:
            scheme, rest = DATABASE_URL.split('://', 1)
            clean_url = f"http://{rest}"
        parsed = urllib.parse.urlparse(clean_url)
        if parsed.hostname:
            DB_HOST = parsed.hostname
        if parsed.port:
            DB_PORT = parsed.port
        if parsed.username:
            DB_USER = parsed.username
        if parsed.password:
            DB_PASSWORD = urllib.parse.unquote(parsed.password)
        if parsed.path:
            db_path = parsed.path.lstrip('/')
            if '?' in db_path:
                db_path = db_path.split('?')[0]
            if db_path:
                DB_NAME = db_path
        if 'ssl' in DATABASE_URL.lower() or 'tidbcloud.com' in (parsed.hostname or '').lower():
            DB_SSL = True

    if 'tidbcloud.com' in (DB_HOST or '').lower():
        DB_SSL = True

    # Upload settings
    UPLOAD_FOLDER = os.path.join(BASE_DIR, 'static', 'uploads', 'places')
    MAX_CONTENT_LENGTH = 5 * 1024 * 1024  # 5 Megabytes
    ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'webp', 'gif'}

    # Session security
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = 'Lax'
    SESSION_COOKIE_SECURE = os.environ.get('FLASK_ENV') == 'production'
    PERMANENT_SESSION_LIFETIME = 86400 * 7
