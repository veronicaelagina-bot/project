import os
from datetime import timedelta


class Config:
    # Безопасность
    SECRET_KEY = os.environ.get('SECRET_KEY') or 'ваш-секретный-ключ-измените-это'

    # База данных
    SQLALCHEMY_DATABASE_URI = os.environ.get('DATABASE_URL') or \
                              'mysql+pymysql://username:password@localhost/beauty_salon'
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Flask-Login
    REMEMBER_COOKIE_DURATION = timedelta(days=7)
    SESSION_PROTECTION = 'strong'

    # Настройки сессии
    PERMANENT_SESSION_LIFETIME = timedelta(hours=2)

    # Настройки загрузки
    MAX_CONTENT_LENGTH = 16 * 1024 * 1024  # 16MB max-limit

    # Настройки приложения
    BOOKING_START_HOUR = 9  # 9:00
    BOOKING_END_HOUR = 21  # 21:00
    TIME_SLOT_DURATION = 30  # 30 минут

    # Логирование
    LOG_LEVEL = 'INFO'
    LOG_FORMAT = '%(asctime)s - %(name)s - %(levelname)s - %(message)s'