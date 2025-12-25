from flask import Flask, render_template, request, redirect, url_for, flash, jsonify, session
from datetime import datetime, date, timedelta, time as dt_time
import re
import decimal
import bcrypt
import hashlib
import secrets
from models import (
    ФизическиеЛица, Клиенты, Сотрудники, Должности, УровниСотрудников,
    Услуги, КатегорииУслуг, Записи, Телефоны, ТипыТелефонов,
    get_user_role, get_statistics, get_available_times, check_database,
    get_db  # Добавьте эту строку
)
import models
from wtforms import Form, StringField, PasswordField, BooleanField, validators
from werkzeug.security import check_password_hash, generate_password_hash
import time
from flask import request, render_template, redirect, url_for, flash, jsonify, session
from functools import wraps
app = Flask(__name__)
app.secret_key = 'ваш-секретный-ключ-измените-это-на-уникальный'
# Настройки сессии
app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(days=7)  # Сессия на 7 дней
app.config['SESSION_COOKIE_SECURE'] = False  # True для HTTPS
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'

# Декоратор для установки permanent сессии
@app.before_request
def make_session_permanent():
    session.permanent = True
    app.permanent_session_lifetime = timedelta(days=7)


# Декоратор для проверки авторизации
def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            flash('Пожалуйста, войдите в систему', 'danger')
            return redirect(url_for('login', next=request.url))
        return f(*args, **kwargs)

    return decorated_function


# Декоратор для проверки роли администратора
def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            flash('Пожалуйста, войдите в систему', 'danger')
            return redirect(url_for('login', next=request.url))

        user_role = models.get_user_role(session['user_id'])
        if not user_role['is_admin']:
            flash('Доступ запрещен. Требуются права администратора', 'danger')
            return redirect(url_for('index'))

        return f(*args, **kwargs)

    return decorated_function


# Декоратор для проверки роли сотрудника
def employee_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            flash('Пожалуйста, войдите в систему', 'danger')
            return redirect(url_for('login', next=request.url))

        user_role = models.get_user_role(session['user_id'])
        if not user_role['is_employee']:
            flash('Доступ только для сотрудников', 'danger')
            return redirect(url_for('index'))

        return f(*args, **kwargs)

    return decorated_function


# Функция для форматирования времени
def format_time(value):
    """Форматирует время из различных форматов в строку HH:MM"""
    if value is None:
        return "-"

    if isinstance(value, dt_time):
        # datetime.time объект
        return value.strftime('%H:%M')
    elif isinstance(value, timedelta):
        # timedelta объект
        total_seconds = int(value.total_seconds())
        hours = total_seconds // 3600
        minutes = (total_seconds % 3600) // 60
        return f"{hours:02d}:{minutes:02d}"
    elif isinstance(value, str):
        # Строка
        return value
    elif isinstance(value, datetime):
        # datetime объект
        return value.strftime('%H:%M')
    else:
        # Любой другой тип
        try:
            return str(value)
        except:
            return "-"


# Функция для проверки типа времени (для шаблонов)
def is_time_type(value):
    """Проверяет, является ли значение временем"""
    return isinstance(value, dt_time)


# Функция для проверки типа timedelta (для шаблона)
def is_timedelta_type(value):
    """Проверяет, является ли значение timedelta"""
    return isinstance(value, timedelta)


# Контекстный процессор для добавления переменных во все шаблоны
@app.context_processor
def inject_user():
    def get_current_user():
        if 'user_id' in session:
            return models.ФизическиеЛица.get_by_id(session['user_id'])
        return None

    def get_user_role():
        if 'user_id' in session:
            return models.get_user_role(session['user_id'])
        return {'is_client': False, 'is_employee': False, 'is_admin': False, 'client_id': None, 'employee_id': None}

    return {
        'current_user': get_current_user(),
        'user_role': get_user_role(),
        'now': datetime.now(),
        'today': date.today(),
        'timedelta': timedelta,
        'format_time': format_time,  # Добавляем функцию форматирования
        'is_time_type': is_time_type,  # Добавляем функцию проверки типа
        'is_timedelta_type': is_timedelta_type  # Добавляем функцию проверки типа timedelta
    }


# Главная страница
@app.route('/')
def index():
    categories = models.КатегорииУслуг.get_all()
    return render_template('main.html', categories=categories[:4] if categories else [])


# Словарь для хранения попыток входа (в продакшене используйте Redis)
login_attempts = {}


def rate_limit_login(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        ip_address = request.remote_addr
        current_time = time.time()

        # Очистка старых записей - только для неудачных попыток
        if ip_address in login_attempts:
            # Удаляем только старые неудачные попытки
            login_attempts[ip_address] = {
                'attempts': [attempt for attempt in login_attempts[ip_address].get('attempts', [])
                             if current_time - attempt < 300],  # 5 минут
                'last_failed': login_attempts[ip_address].get('last_failed', 0)
            }
        else:
            login_attempts[ip_address] = {'attempts': [], 'last_failed': 0}

        # Проверяем только если это POST запрос (попытка входа)
        if request.method == 'POST':
            # Проверка количества неудачных попыток
            attempts = login_attempts[ip_address].get('attempts', [])
            if len(attempts) >= 5:
                flash('Слишком много неудачных попыток входа. Попробуйте через 5 минут.', 'danger')
                # Редиректим с GET чтобы избежать зацикливания
                return redirect(url_for('login') + '?blocked=true')

        return f(*args, **kwargs)

    return decorated_function


# Безопасная функция для проверки пароля с поддержкой Unicode
def check_password_secure(stored_hash, provided_password):
    """
    Безопасная проверка пароля с поддержкой Unicode (русские и английские символы)
    """
    try:
        # Если пароль пустой
        if not provided_password:
            return False

        # Если хэш пустой
        if not stored_hash:
            return False

        # Нормализуем Unicode символы
        import unicodedata

        # Приводим пароль к нормализованной форме (для единообразия)
        provided_password_normalized = unicodedata.normalize('NFKC', provided_password)

        # Если пароль хранится как bcrypt хэш
        if isinstance(stored_hash, str) and (stored_hash.startswith('$2b$') or stored_hash.startswith('$2a$')):
            try:
                # Для bcrypt кодируем в UTF-8
                password_bytes = provided_password_normalized.encode('utf-8')
                return bcrypt.checkpw(password_bytes, stored_hash.encode('utf-8'))
            except Exception as e:
                print(f"❌ Ошибка проверки bcrypt пароля: {e}")
                return False

        # Если пароль хранится как werkzeug hash (стандартный метод Flask)
        if isinstance(stored_hash, str) and (stored_hash.startswith('pbkdf2:') or stored_hash.startswith('scrypt:')):
            try:
                from werkzeug.security import check_password_hash
                # werkzeug автоматически обрабатывает Unicode
                return check_password_hash(stored_hash, provided_password)
            except Exception as e:
                print(f"❌ Ошибка проверки werkzeug пароля: {e}")
                return False

        # Если пароль хранится как sha256 хэш
        if isinstance(stored_hash, str) and len(stored_hash) == 64:
            import hashlib
            try:
                password_utf8 = provided_password_normalized.encode('utf-8')
                return hashlib.sha256(password_utf8).hexdigest() == stored_hash
            except Exception as e:
                print(f"❌ Ошибка проверки sha256 пароля: {e}")
                return False

        # Если хэш содержит соль (формат: хэш:соль)
        if isinstance(stored_hash, str) and ':' in stored_hash:
            try:
                import hashlib
                hash_part, salt = stored_hash.split(':', 1)
                password_with_salt = (provided_password_normalized + salt).encode('utf-8')
                return hashlib.sha256(password_with_salt).hexdigest() == hash_part
            except Exception as e:
                print(f"❌ Ошибка проверки пароля с солью: {e}")
                return False

        # Дополнительная проверка через werkzeug на всякий случай
        try:
            from werkzeug.security import check_password_hash
            if check_password_hash(stored_hash, provided_password):
                return True
        except Exception as e:
            print(f"❌ Ошибка дополнительной проверки: {e}")
            pass

        return False

    except Exception as e:
        print(f"❌ Ошибка в check_password_secure: {e}")
        import traceback
        traceback.print_exc()
        return False


# Безопасная функция для хэширования пароля с поддержкой Unicode
def hash_password_secure(password):
    """
    Безопасное хэширование пароля с поддержкой Unicode (русские и английские символы)
    """
    try:
        # Нормализуем Unicode символы для единообразия
        import unicodedata
        password_normalized = unicodedata.normalize('NFKC', password)

        # Используем bcrypt как основной метод (лучшая безопасность)
        password_bytes = password_normalized.encode('utf-8')
        salt = bcrypt.gensalt()
        hashed = bcrypt.hashpw(password_bytes, salt)
        return hashed.decode('utf-8')

    except Exception as e:
        print(f"❌ Ошибка при хэшировании пароля bcrypt: {e}")
        # Fallback: используем werkzeug (лучше, чем SHA256)
        try:
            from werkzeug.security import generate_password_hash
            return generate_password_hash(password)
        except:
            # Ultimate fallback: SHA256 с солью
            import hashlib
            import secrets
            salt = secrets.token_hex(16)
            password_with_salt = (password + salt).encode('utf-8')
            return hashlib.sha256(password_with_salt).hexdigest() + ':' + salt
# Вход в систему
# app.py - обновите существующую функцию login

# Форма для входа с валидацией - ПРАВИЛЬНАЯ ВЕРСИЯ
class LoginForm(Form):
    email = StringField('Email', [
        validators.DataRequired(message='Email обязателен'),
        validators.Email(message='Введите корректный email'),
        validators.Length(max=100, message='Email слишком длинный')
    ])

    password = PasswordField('Пароль', [
        validators.DataRequired(message='Пароль обязателен'),
        validators.Length(min=6, max=100, message='Пароль должен быть от 6 до 100 символов')
    ])

    remember = BooleanField('Запомнить меня')


# Вход в систему - ИСПРАВЛЕННАЯ ВЕРСИЯ
@app.route('/login', methods=['GET', 'POST'])
@rate_limit_login
def login():
    """Функция входа в систему с поддержкой 'Запомнить меня'"""
    # Если пользователь уже авторизован, перенаправляем на нужную страницу
    if 'user_id' in session:
        user_role = models.get_user_role(session['user_id'])

        if user_role['is_admin']:
            return redirect(url_for('admin'))
        elif user_role['is_employee']:
            return redirect(url_for('employee_dashboard'))
        elif user_role['is_client']:
            return redirect(url_for('client_dashboard'))
        else:
            return redirect(url_for('index'))

    # Проверяем блокировку через GET параметр
    if request.method == 'GET' and request.args.get('blocked'):
        flash('Доступ временно заблокирован из-за слишком большого количества попыток входа. Попробуйте через 5 минут.',
              'danger')

    if request.method == 'POST':
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')
        remember = request.form.get('remember') == 'on'

        print(f"🔐 Попытка входа: {email}")

        # Простая валидация
        if not email or not password:
            flash('Пожалуйста, заполните все поля', 'danger')
            # Добавляем неудачную попытку
            ip_address = request.remote_addr
            if ip_address in login_attempts:
                login_attempts[ip_address]['attempts'].append(time.time())
                login_attempts[ip_address]['last_failed'] = time.time()
            return render_template('login.html')

        try:
            # Используем безопасный метод с приведением email к нижнему регистру
            user = models.ФизическиеЛица.get_by_email_safe(email)

            if user:
                print(f"✅ Пользователь найден: {user['Фамилия']} {user['Имя']}")

                # Проверяем пароль
                if check_password_secure(user['Пароль'], password):
                    print(f"✅ Пароль верный для пользователя {email}")

                    # ОЧИЩАЕМ попытки входа при успешной авторизации
                    ip_address = request.remote_addr
                    if ip_address in login_attempts:
                        login_attempts[ip_address] = {'attempts': [], 'last_failed': 0}

                    # Сохраняем в сессии
                    session['user_id'] = user['КодФизическогоЛица']
                    session['user_name'] = f"{user['Фамилия']} {user['Имя']}"
                    session['user_email'] = user['Email']

                    # Настройка сессии в зависимости от опции "Запомнить меня"
                    if remember:
                        # Для "Запомнить меня" устанавливаем сессию на 30 дней
                        session.permanent = True
                        app.permanent_session_lifetime = timedelta(days=30)
                        print(f"✅ Сессия установлена на 30 дней (Запомнить меня)")
                    else:
                        # Обычная сессия на 1 день
                        session.permanent = True
                        app.permanent_session_lifetime = timedelta(days=1)
                        print(f"✅ Сессия установлена на 1 день")

                    # Получаем роль
                    user_role = models.get_user_role(user['КодФизическогоЛица'])
                    print(
                        f"👤 Роль: клиент={user_role['is_client']}, сотрудник={user_role['is_employee']}, админ={user_role['is_admin']}")

                    flash(f'Добро пожаловать, {user["Имя"]}!', 'success')

                    # Перенаправляем в зависимости от роли
                    next_page = request.args.get('next')

                    if next_page:
                        return redirect(next_page)
                    elif user_role['is_admin']:
                        return redirect(url_for('admin'))
                    elif user_role['is_employee']:
                        return redirect(url_for('employee_dashboard'))
                    elif user_role['is_client']:
                        return redirect(url_for('client_dashboard'))
                    else:
                        return redirect(url_for('index'))
                else:
                    print(f"❌ Неверный пароль для {email}")

                    # Добавляем неудачную попытку
                    ip_address = request.remote_addr
                    if ip_address not in login_attempts:
                        login_attempts[ip_address] = {'attempts': [], 'last_failed': 0}

                    login_attempts[ip_address]['attempts'].append(time.time())
                    login_attempts[ip_address]['last_failed'] = time.time()

                    # Проверяем количество попыток
                    attempts = login_attempts[ip_address]['attempts']

                    # Очищаем старые попытки (старше 5 минут)
                    current_time = time.time()
                    login_attempts[ip_address]['attempts'] = [
                        attempt for attempt in attempts
                        if current_time - attempt < 300  # 5 минут
                    ]

                    attempts = login_attempts[ip_address]['attempts']

                    if len(attempts) >= 3:
                        remaining_attempts = 5 - len(attempts)
                        if remaining_attempts > 0:
                            flash(f'Неверный пароль. Осталось {remaining_attempts} попыт(ок/ки) до блокировки',
                                  'warning')
                        else:
                            flash('Слишком много неудачных попыток. Попробуйте позже.', 'danger')
                    else:
                        flash('Неверный пароль', 'danger')

            else:
                print(f"❌ Пользователь {email} не найден")

                # Добавляем неудачную попытку даже если пользователь не найден
                ip_address = request.remote_addr
                if ip_address not in login_attempts:
                    login_attempts[ip_address] = {'attempts': [], 'last_failed': 0}

                login_attempts[ip_address]['attempts'].append(time.time())
                login_attempts[ip_address]['last_failed'] = time.time()

                # Проверяем количество попыток
                attempts = login_attempts[ip_address]['attempts']

                # Очищаем старые попытки (старше 5 минут)
                current_time = time.time()
                login_attempts[ip_address]['attempts'] = [
                    attempt for attempt in attempts
                    if current_time - attempt < 300  # 5 минут
                ]

                attempts = login_attempts[ip_address]['attempts']

                if len(attempts) >= 3:
                    remaining_attempts = 5 - len(attempts)
                    if remaining_attempts > 0:
                        flash(f'Пользователь не найден. Осталось {remaining_attempts} попыт(ок/ки) до блокировки',
                              'warning')
                    else:
                        flash('Слишком много неудачных попыток. Попробуйте позже.', 'danger')
                else:
                    flash('Пользователь с таким email не найден', 'danger')

        except Exception as e:
            print(f"❌ Ошибка при входе: {str(e)}")
            import traceback
            traceback.print_exc()
            flash('Ошибка при входе в систему. Пожалуйста, попробуйте позже.', 'danger')

    return render_template('login.html')


# Выход из системы с полной очисткой сессии
@app.route('/logout')
@login_required
def logout():
    """Выход из системы с полной очисткой сессии"""
    # Сохраняем имя пользователя для сообщения
    user_name = session.get('user_name', 'Пользователь')

    # Полностью очищаем сессию
    session.clear()

    flash(f'Вы успешно вышли из системы, {user_name}! До новых встреч!', 'info')
    return redirect(url_for('index'))


# Маршрут для профиля пользователя
@app.route('/profile')
@login_required
def profile():
    """Страница профиля пользователя"""
    try:
        user_id = session['user_id']

        print(f"[DEBUG profile] user_id: {user_id}")

        connection = models.get_db()
        if not connection:
            flash('Ошибка подключения к базе данных', 'danger')
            return redirect(url_for('index'))

        cursor = connection.cursor(dictionary=True)

        try:
            # 1. Получаем данные пользователя
            cursor.execute("SELECT * FROM ФизическиеЛица WHERE КодФизическогоЛица = %s", (user_id,))
            user = cursor.fetchone()

            if not user:
                flash('Пользователь не найден', 'danger')
                return redirect(url_for('index'))

            print(f"[DEBUG profile] Найден пользователь: {user.get('Фамилия', '')} {user.get('Имя', '')}")

            # 2. Получаем роль пользователя
            cursor.execute("""
                SELECT 
                    CASE WHEN EXISTS(SELECT 1 FROM Клиенты WHERE КодФизическогоЛица = %s) THEN TRUE ELSE FALSE END as is_client,
                    CASE WHEN EXISTS(SELECT 1 FROM Сотрудники WHERE КодФизическогоЛица = %s) THEN TRUE ELSE FALSE END as is_employee,
                    CASE WHEN EXISTS(SELECT 1 FROM Сотрудники с 
                           JOIN Должности д ON с.КодДолжности = д.КодДолжности 
                           WHERE с.КодФизическогоЛица = %s 
                           AND д.НазваниеДолжности LIKE '%админ%') THEN TRUE ELSE FALSE END as is_admin
            """, (user_id, user_id, user_id))

            role_result = cursor.fetchone()
            user_role = {
                'is_client': role_result.get('is_client', False) if role_result else False,
                'is_employee': role_result.get('is_employee', False) if role_result else False,
                'is_admin': role_result.get('is_admin', False) if role_result else False,
                'client_id': None,
                'employee_id': None
            }

            # 3. Получаем ID клиента/сотрудника если есть
            if user_role['is_client']:
                cursor.execute("SELECT КодКлиента FROM Клиенты WHERE КодФизическогоЛица = %s", (user_id,))
                client = cursor.fetchone()
                if client:
                    user_role['client_id'] = client['КодКлиента']

            if user_role['is_employee']:
                cursor.execute("SELECT КодСотрудника FROM Сотрудники WHERE КодФизическогоЛица = %s", (user_id,))
                employee = cursor.fetchone()
                if employee:
                    user_role['employee_id'] = employee['КодСотрудника']

            print(
                f"[DEBUG profile] Роль: клиент={user_role['is_client']}, сотрудник={user_role['is_employee']}, админ={user_role['is_admin']}")

            # 4. Получаем телефоны пользователя (УПРОЩЕННАЯ ВЕРСИЯ)
            cursor.execute("""
                SELECT * FROM Телефоны 
                WHERE КодФизическогоЛица = %s
                ORDER BY Основной DESC
            """, (user_id,))
            phones = cursor.fetchall()
            print(f"[DEBUG profile] Найдено телефонов: {len(phones)}")

            # 5. Получаем типы телефонов
            cursor.execute("SHOW COLUMNS FROM ТипыТелефонов")
            columns = cursor.fetchall()
            column_names = [col['Field'] for col in columns]
            print(f"[DEBUG profile] Столбцы ТипыТелефонов: {column_names}")

            # Пробуем получить типы телефонов с проверкой
            if 'Название' in column_names:
                cursor.execute(
                    "SELECT КодТипаТелефона, Название as НазваниеТипа FROM ТипыТелефонов ORDER BY КодТипаТелефона")
            elif 'НазваниеТипа' in column_names:
                cursor.execute("SELECT КодТипаТелефона, НазваниеТипа FROM ТипыТелефонов ORDER BY КодТипаТелефона")
            else:
                cursor.execute("SELECT * FROM ТипыТелефонов ORDER BY КодТипаТелефона")

            phone_types = cursor.fetchall()
            print(f"[DEBUG profile] Найдено типов телефонов: {len(phone_types)}")

            # 6. Получаем дополнительную информацию
            client_info = None
            employee_info = None

            if user_role['is_client']:
                cursor.execute("SELECT * FROM Клиенты WHERE КодФизическогоЛица = %s", (user_id,))
                client_info = cursor.fetchone()
                print(f"[DEBUG profile] Информация о клиенте: {client_info}")

            if user_role['is_employee']:
                cursor.execute("""
                    SELECT с.*, д.НазваниеДолжности 
                    FROM Сотрудники с
                    LEFT JOIN Должности д ON с.КодДолжности = д.КодДолжности
                    WHERE с.КодФизическогоЛица = %s
                """, (user_id,))
                employee_info = cursor.fetchone()
                print(f"[DEBUG profile] Информация о сотруднике: {employee_info}")

        finally:
            cursor.close()

        return render_template('profile.html',
                               user=user,
                               user_role=user_role,
                               phones=phones,
                               phone_types=phone_types,
                               client_info=client_info,
                               employee_info=employee_info,
                               current_time=datetime.now())

    except Exception as e:
        print(f"❌ Ошибка при загрузке профиля: {e}")
        import traceback
        traceback.print_exc()
        flash('Ошибка при загрузке профиля', 'danger')
        return redirect(url_for('index'))

@app.route('/update_profile', methods=['POST'])
@login_required
def update_profile():
    """Обновление профиля пользователя"""
    try:
        user_id = session['user_id']
        form_type = request.form.get('form_type')

        if form_type == 'personal':
            # Обновление личных данных
            last_name = request.form.get('last_name', '').strip()
            first_name = request.form.get('first_name', '').strip()
            middle_name = request.form.get('middle_name', '').strip()
            email = request.form.get('email', '').strip().lower()

            # Валидация
            if not all([last_name, first_name, email]):
                flash('Пожалуйста, заполните все обязательные поля', 'danger')
                return redirect(url_for('profile'))

            # Проверяем email на уникальность
            existing_user = models.ФизическиеЛица.get_by_email(email)
            if existing_user and existing_user['КодФизическогоЛица'] != user_id:
                flash('Пользователь с таким email уже существует', 'danger')
                return redirect(url_for('profile'))

            # Обновляем данные
            connection = models.get_db()
            cursor = connection.cursor()
            cursor.execute("""
                UPDATE ФизическиеЛица 
                SET Фамилия = %s, Имя = %s, Отчество = %s, Email = %s
                WHERE КодФизическогоЛица = %s
            """, (last_name, first_name, middle_name, email, user_id))
            connection.commit()
            cursor.close()

            # Обновляем имя в сессии
            session['user_name'] = f"{last_name} {first_name}"
            session['user_email'] = email

            flash('Личные данные успешно обновлены!', 'success')

        elif form_type == 'phone':
            # Добавление/редактирование телефона
            phone_id = request.form.get('phone_id')
            phone_number = request.form.get('phone_number', '').strip()
            phone_type = request.form.get('phone_type', '1')
            is_main = request.form.get('is_main') == '1'

            if not phone_number:
                flash('Введите номер телефона', 'danger')
                return redirect(url_for('profile'))

            # Очищаем номер от лишних символов
            phone_number = ''.join(filter(str.isdigit, phone_number))
            if not phone_number:
                flash('Введите корректный номер телефона', 'danger')
                return redirect(url_for('profile'))

            connection = models.get_db()
            cursor = connection.cursor()

            if phone_id:
                # Обновление существующего телефона
                cursor.execute("""
                    UPDATE Телефоны 
                    SET НомерТелефона = %s, КодТипаТелефона = %s, Основной = %s
                    WHERE КодТелефона = %s AND КодФизическогоЛица = %s
                """, (phone_number, phone_type, is_main, phone_id, user_id))
            else:
                # Добавление нового телефона
                if is_main:
                    # Сбрасываем основной флаг у других телефонов
                    cursor.execute("""
                        UPDATE Телефоны 
                        SET Основной = FALSE 
                        WHERE КодФизическогоЛица = %s
                    """, (user_id,))

                cursor.execute("""
                    INSERT INTO Телефоны (НомерТелефона, КодФизическогоЛица, КодТипаТелефона, Основной)
                    VALUES (%s, %s, %s, %s)
                """, (phone_number, user_id, phone_type, is_main))

            connection.commit()
            cursor.close()

            flash('Телефон успешно сохранен!', 'success')

        elif form_type == 'password':
            # Смена пароля
            current_password = request.form.get('current_password', '')
            new_password = request.form.get('new_password', '')
            confirm_password = request.form.get('confirm_password', '')

            if not current_password or not new_password or not confirm_password:
                flash('Заполните все поля для смены пароля', 'danger')
                return redirect(url_for('profile'))

            if new_password != confirm_password:
                flash('Новый пароль и подтверждение не совпадают', 'danger')
                return redirect(url_for('profile'))

            if len(new_password) < 6:
                flash('Пароль должен содержать минимум 6 символов', 'danger')
                return redirect(url_for('profile'))

            # Получаем текущий пароль пользователя
            connection = models.get_db()
            cursor = connection.cursor(dictionary=True)
            cursor.execute("SELECT Пароль FROM ФизическиеЛица WHERE КодФизическогоЛица = %s", (user_id,))
            user = cursor.fetchone()

            if not user:
                flash('Пользователь не найден', 'danger')
                return redirect(url_for('profile'))

            # Проверяем текущий пароль
            if not check_password_secure(user['Пароль'], current_password):
                flash('Текущий пароль указан неверно', 'danger')
                return redirect(url_for('profile'))

            # Хэшируем новый пароль
            hashed_password = hash_password_secure(new_password)

            # Обновляем пароль
            cursor.execute("""
                UPDATE ФизическиеЛица 
                SET Пароль = %s 
                WHERE КодФизическогоЛица = %s
            """, (hashed_password, user_id))

            connection.commit()
            cursor.close()

            # Выходим из системы для ввода нового пароля
            session.clear()
            flash('Пароль успешно изменен! Пожалуйста, войдите снова.', 'success')
            return redirect(url_for('login'))

        else:
            flash('Неизвестный тип формы', 'danger')

        return redirect(url_for('profile'))

    except Exception as e:
        print(f"Ошибка при обновлении профиля: {e}")
        import traceback
        traceback.print_exc()
        flash(f'Ошибка при обновлении профиля: {str(e)}', 'danger')
        return redirect(url_for('profile'))


@app.route('/update_booking_status/<int:booking_id>', methods=['POST'])
@login_required
def update_booking_status_route(booking_id):
    """Обновление статуса записи через отдельный маршрут (для администратора)"""
    try:
        user_id = session['user_id']
        user_role = models.get_user_role(user_id)

        # Проверяем, что пользователь администратор или сотрудник
        if not (user_role['is_admin'] or user_role['is_employee']):
            return jsonify({'success': False, 'error': 'Доступ запрещен'}), 403

        # Получаем новый статус из формы
        new_status = request.form.get('status')

        if not new_status:
            flash('Статус не указан', 'danger')
            return redirect(url_for('view_bookings'))

        # Проверяем существование записи
        booking = models.Записи.get_by_id(booking_id)
        if not booking:
            flash('Запись не найдена', 'danger')
            return redirect(url_for('view_bookings'))

        # Если пользователь не администратор, проверяем, что запись принадлежит ему
        if not user_role['is_admin'] and user_role['is_employee']:
            employee_info = models.Сотрудники.get_by_person_id(user_id)
            if not employee_info:
                flash('Сотрудник не найден', 'danger')
                return redirect(url_for('view_bookings'))

            if booking['КодСотрудника'] != employee_info['КодСотрудника']:
                flash('Это не ваша запись', 'danger')
                return redirect(url_for('view_bookings'))

        # Обновляем статус
        success = models.Записи.update_status(booking_id, new_status)

        if success:
            flash(f'Статус записи успешно обновлен на "{new_status}"', 'success')
        else:
            flash('Ошибка при обновлении статуса', 'danger')

        return redirect(url_for('view_bookings'))

    except Exception as e:
        print(f"❌ Ошибка при обновлении статуса: {e}")
        flash(f'Ошибка: {str(e)}', 'danger')
        return redirect(url_for('view_bookings'))

@app.route('/delete_phone/<int:phone_id>', methods=['POST'])
@login_required
def delete_phone(phone_id):
    """Удаление телефона пользователя"""
    try:
        user_id = session['user_id']

        connection = models.get_db()
        cursor = connection.cursor()

        # Проверяем, что телефон принадлежит пользователю и не является основным
        cursor.execute("""
            DELETE FROM Телефоны 
            WHERE КодТелефона = %s AND КодФизическогоЛица = %s AND Основной = FALSE
        """, (phone_id, user_id))

        affected_rows = cursor.rowcount
        connection.commit()
        cursor.close()

        if affected_rows > 0:
            return jsonify({'success': True, 'message': 'Телефон успешно удален'})
        else:
            return jsonify({'success': False, 'error': 'Нельзя удалить основной телефон'}), 400

    except Exception as e:
        print(f"Ошибка при удалении телефона: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500
# Регистрация
@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        try:
            last_name = request.form.get('last_name')
            first_name = request.form.get('first_name')
            middle_name = request.form.get('middle_name', '')
            email = request.form.get('email')
            phone_type = request.form.get('phone_type')
            phone = request.form.get('phone')  # Это будет форматированный номер из fullPhone
            full_phone = request.form.get('fullPhone')  # Форматированный полный номер
            password = request.form.get('password')
            confirm_password = request.form.get('confirm_password')
            terms = request.form.get('terms')

            # Проверка согласия с правилами
            if not terms:
                flash('Необходимо согласиться с правилами использования сервиса', 'danger')
                return redirect(url_for('register'))

            # Проверка паролей - теперь поддерживаем Unicode
            if password != confirm_password:
                flash('Пароли не совпадают', 'danger')
                return redirect(url_for('register'))

            if len(password) < 6:
                flash('Пароль должен содержать минимум 6 символов', 'danger')
                return redirect(url_for('register'))

            # Проверка максимальной длины пароля (для безопасности)
            if len(password) > 100:
                flash('Пароль слишком длинный (максимум 100 символов)', 'danger')
                return redirect(url_for('register'))

            # Проверяем существование пользователя по email
            existing_email = models.ФизическиеЛица.get_by_email(email)
            if existing_email:
                flash('Пользователь с таким email уже существует', 'danger')
                return redirect(url_for('register'))

            # Проверяем существование пользователя по телефону (если передан полный номер)
            if full_phone:
                existing_phone = models.Телефоны.get_by_phone_number(full_phone)
                if existing_phone:
                    flash('Пользователь с таким телефоном уже существует', 'danger')
                    return redirect(url_for('register'))

            # Создаем пользователя (использует hash_password_secure с поддержкой Unicode)
            person_id = models.ФизическиеЛица.create(
                last_name=last_name,
                first_name=first_name,
                middle_name=middle_name,
                email=email,
                password=password  # Функция create должна использовать hash_password_secure
            )

            # Создаем клиента
            models.Клиенты.create(
                person_id=person_id,
                client_status='новый',
                discount=0
            )

            # Добавляем телефон с указанием типа
            phone_number = full_phone if full_phone else phone
            models.Телефоны.create(
                phone_number=phone_number,
                person_id=person_id,
                phone_type_id=phone_type
            )

            flash('Регистрация успешна! Теперь вы можете войти.', 'success')
            return redirect(url_for('login'))

        except Exception as e:
            flash(f'Ошибка при регистрации: {str(e)}', 'danger')
            return redirect(url_for('register'))

    # GET запрос - отображаем форму регистрации
    try:
        # ИСПРАВЛЕННАЯ СТРОКА: ТипыТелефонов вместо ТипыТелефоны
        phone_types = models.ТипыТелефонов.get_all()
        print(f"🔍 [DEBUG] Получено типов телефонов: {len(phone_types)}")
        for phone_type in phone_types:
            print(f"  - {phone_type.get('КодТипаТелефона')}: {phone_type.get('НазваниеТипа')}")
    except Exception as e:
        phone_types = []
        print(f"❌ [DEBUG] Ошибка при загрузке типов телефонов: {e}")
        import traceback
        traceback.print_exc()
        flash(f'Ошибка при загрузке типов телефонов: {str(e)}', 'warning')

    return render_template('register.html', phone_types=phone_types)
# Декоратор для установки permanent сессии
@app.before_request
def make_session_permanent():
    session.permanent = True
    app.permanent_session_lifetime = timedelta(days=7)

    # Инициализация раскладки клавиатуры в сессии
    if 'keyboard_layout' not in session:
        session['keyboard_layout'] = 'ru'  # По умолчанию русская раскладка


# Маршрут для переключения раскладки клавиатуры
@app.route('/toggle_keyboard_layout')
def toggle_keyboard_layout():
    """Переключение раскладки клавиатуры (рус/англ)"""
    current_layout = session.get('keyboard_layout', 'ru')
    new_layout = 'en' if current_layout == 'ru' else 'ru'
    session['keyboard_layout'] = new_layout

    # Возвращаем JSON для AJAX или редиректим обратно
    if request.is_xhr or request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return jsonify({
            'success': True,
            'layout': new_layout,
            'layout_name': 'Русская' if new_layout == 'ru' else 'English'
        })

    # Редирект на предыдущую страницу
    return redirect(request.referrer or url_for('index'))


# Контекстный процессор для добавления переменных во все шаблоны
@app.context_processor
def inject_user():
    def get_current_user():
        if 'user_id' in session:
            return models.ФизическиеЛица.get_by_id(session['user_id'])
        return None

    def get_user_role():
        if 'user_id' in session:
            return models.get_user_role(session['user_id'])
        return {'is_client': False, 'is_employee': False, 'is_admin': False, 'client_id': None, 'employee_id': None}

    def get_keyboard_layout():
        return session.get('keyboard_layout', 'ru')

    return {
        'current_user': get_current_user(),
        'user_role': get_user_role(),
        'now': datetime.now(),
        'today': date.today(),
        'timedelta': timedelta,
        'format_time': format_time,
        'is_time_type': is_time_type,
        'is_timedelta_type': is_timedelta_type,
        'keyboard_layout': get_keyboard_layout()  # Добавляем раскладку
    }
# Панель клиента
@app.route('/client')
@login_required
def client_dashboard():
    user_role = models.get_user_role(session['user_id'])

    if not user_role['is_client']:
        flash('Доступ только для клиентов', 'danger')
        return redirect(url_for('index'))

    client = models.Клиенты.get_by_person_id(session['user_id'])

    if not client:
        flash('Клиент не найден', 'danger')
        return redirect(url_for('index'))

    # Получаем параметры фильтрации из запроса
    status_filter = request.args.get('status', '')
    date_from = request.args.get('date_from', '')
    date_to = request.args.get('date_to', '')

    # Получаем все записи клиента с помощью вашего метода
    all_bookings = models.Записи.get_by_client(client['КодКлиента'])

    # Применяем фильтры
    filtered_bookings = []

    for booking in all_bookings:
        # Фильтр по статусу
        if status_filter and booking['Статус'] != status_filter:
            continue

        # Фильтр по дате
        if date_from and booking['ДатаЗаписи']:
            try:
                from_date = datetime.strptime(date_from, '%Y-%m-%d').date()
                booking_date = booking['ДатаЗаписи']
                if hasattr(booking_date, 'date'):  # Если это datetime
                    booking_date = booking_date.date()
                elif isinstance(booking_date, str):  # Если это строка
                    booking_date = datetime.strptime(booking_date, '%Y-%m-%d').date()

                if booking_date < from_date:
                    continue
            except Exception as e:
                print(f"Ошибка при фильтрации по дате 'с': {e}")
                pass

        if date_to and booking['ДатаЗаписи']:
            try:
                to_date = datetime.strptime(date_to, '%Y-%m-%d').date()
                booking_date = booking['ДатаЗаписи']
                if hasattr(booking_date, 'date'):
                    booking_date = booking_date.date()
                elif isinstance(booking_date, str):
                    booking_date = datetime.strptime(booking_date, '%Y-%m-%d').date()

                if booking_date > to_date:
                    continue
            except Exception as e:
                print(f"Ошибка при фильтрации по дате 'по': {e}")
                pass

        filtered_bookings.append(booking)

    # Разделяем на активные и историю
    active_bookings = [b for b in filtered_bookings if b['Статус'] in ['ожидание', 'подтверждено']]
    history = [b for b in filtered_bookings if b['Статус'] not in ['ожидание', 'подтверждено']]

    # Сортируем активные записи по дате (самые ближайшие первые)
    active_bookings.sort(key=lambda x: (
        x['ДатаЗаписи'] if x['ДатаЗаписи'] else date.min,
        x['ВремяНачала'] if x['ВремяНачала'] else dt_time.min
    ))

    # Сортируем историю по дате (самые новые первые)
    history.sort(key=lambda x: (
        x['ДатаЗаписи'] if x['ДатаЗаписи'] else date.min,
        x['ВремяНачала'] if x['ВремяНачала'] else dt_time.min
    ), reverse=True)

    return render_template('client_dashboard.html',
                           client=client,
                           active_bookings=active_bookings,
                           history=history)

# Маршрут для панели сотрудника
@app.route('/employee')
@login_required
def employee_dashboard():
    print("[DEBUG] Начало employee_dashboard")
    user_id = session['user_id']
    print(f"[DEBUG] User ID: {user_id}")

    user_role = models.get_user_role(user_id)
    print(f"[DEBUG] User role: {user_role}")

    # Проверяем, является ли пользователь сотрудником
    if not user_role['is_employee']:
        flash('Доступ только для сотрудников', 'danger')
        return redirect(url_for('index'))

    # Получаем информацию о сотруднике
    employee_info = models.Сотрудники.get_by_person_id(user_id)
    print(f"[DEBUG] Employee info: {employee_info}")

    if not employee_info:
        flash('Сотрудник не найден', 'danger')
        return redirect(url_for('index'))

    # Определяем активную вкладку
    active_tab = request.args.get('tab', 'bookings')
    print(f"[DEBUG] Active tab: {active_tab}")

    # Получаем фильтры
    status_filter = request.args.get('status_filter')
    date_filter = request.args.get('date_filter')
    search = request.args.get('search')
    period = request.args.get('period')

    filters = {}
    if status_filter:
        filters['status'] = status_filter
    if date_filter:
        filters['date'] = date_filter
    if search:
        filters['search'] = search
    if period:
        filters['period'] = period

    print(f"[DEBUG] Filters: {filters}")

    # Получаем записи сотрудника
    all_bookings = models.Записи.get_employee_bookings(
        employee_info['КодСотрудника'],
        filters=filters
    )
    print(f"[DEBUG] Всего записей: {len(all_bookings)}")

    # Фильтруем записи на сегодня
    today_str = date.today().isoformat()
    today_bookings = []
    for b in all_bookings:
        if b.get('ДатаЗаписи'):
            # Проверяем, является ли дата сегодняшней
            if hasattr(b['ДатаЗаписи'], 'isoformat'):
                booking_date = b['ДатаЗаписи'].isoformat()
            elif isinstance(b['ДатаЗаписи'], str):
                booking_date = b['ДатаЗаписи']
            else:
                booking_date = str(b['ДатаЗаписи'])

            if booking_date.startswith(today_str):
                today_bookings.append(b)

    print(f"[DEBUG] Записей на сегодня: {len(today_bookings)}")

    # Рассчитываем статистику
    total_amount = 0
    for b in all_bookings:
        if b['Статус'] in ['выполнено', 'подтверждено']:
            total_amount += b.get('ИтоговаяСтоимость', 0)

    print(f"[DEBUG] Общая сумма: {total_amount}")

    # Статистика за 30 дней
    analytics = models.Записи.get_employee_analytics(
        employee_info['КодСотрудника'],
        days=30
    )
    print(f"[DEBUG] Analytics: {analytics}")

    # Сегодняшняя дата для отображения
    today_date = date.today()

    # Получаем услуги сотрудника для планирования
    employee_services = models.СотрудникиУслуги.get_by_employee(employee_info['КодСотрудника'])
    print(f"[DEBUG] Услуг сотрудника: {len(employee_services)}")

    # Форматируем даты для отображения
    for booking in all_bookings:
        if booking.get('ДатаЗаписи'):
            if hasattr(booking['ДатаЗаписи'], 'strftime'):
                try:
                    booking['ДатаЗаписи_формат'] = booking['ДатаЗаписи'].strftime('%d.%m.%Y')
                except:
                    booking['ДатаЗаписи_формат'] = str(booking['ДатаЗаписи'])
            else:
                booking['ДатаЗаписи_формат'] = str(booking['ДатаЗаписи'])

    for booking in today_bookings:
        if booking.get('ДатаЗаписи'):
            if hasattr(booking['ДатаЗаписи'], 'strftime'):
                try:
                    booking['ДатаЗаписи_формат'] = booking['ДатаЗаписи'].strftime('%d.%m.%Y')
                except:
                    booking['ДатаЗаписи_формат'] = str(booking['ДатаЗаписи'])
            else:
                booking['ДатаЗаписи_формат'] = str(booking['ДатаЗаписи'])

    # Форматируем аналитику для шаблона
    if analytics:
        analytics['общая_выручка'] = f"{analytics.get('общая_выручка', 0):.2f}"

    # Передаем данные в шаблон
    template_data = {
        'employee': employee_info,
        'all_bookings': all_bookings,
        'today_bookings': today_bookings,
        'total_amount': total_amount,
        'analytics': analytics,
        'today': today_date.strftime('%d.%m.%Y'),
        'employee_services': employee_services,
        'active_tab': active_tab,
        'today_date': today_date
    }

    print(f"[DEBUG] Данные для шаблона:")
    print(f"  - employee: {employee_info.get('Имя')} {employee_info.get('Фамилия')}")
    print(f"  - all_bookings: {len(all_bookings)} записей")
    print(f"  - today_bookings: {len(today_bookings)} записей")
    print(f"  - total_amount: {total_amount}")
    print(f"  - analytics: {analytics}")

    return render_template('employee_dashboard.html', **template_data)


# Изменение статуса записи - ИСПРАВЛЕННАЯ ВЕРСИЯ
@app.route('/booking/<int:booking_id>/status', methods=['POST'])
@login_required
def change_booking_status(booking_id):
    user_id = session['user_id']
    user_role = models.get_user_role(user_id)

    # Проверяем, что пользователь сотрудник или администратор
    if not (user_role['is_employee'] or user_role['is_admin']):
        return jsonify({'success': False, 'error': 'Доступ только для сотрудников и администраторов'}), 403

    data = request.get_json()
    new_status = data.get('status')

    if not new_status:
        return jsonify({'success': False, 'error': 'Статус не указан'})

    # Проверяем существование записи
    booking = models.Записи.get_by_id(booking_id)
    if not booking:
        return jsonify({'success': False, 'error': 'Запись не найдена'})

    # Если пользователь не администратор, проверяем, что запись принадлежит ему
    if not user_role['is_admin']:
        employee_info = models.Сотрудники.get_by_person_id(user_id)
        if not employee_info:
            return jsonify({'success': False, 'error': 'Сотрудник не найден'})

        if booking['КодСотрудника'] != employee_info['КодСотрудника']:
            return jsonify({'success': False, 'error': 'Это не ваша запись'})

    # Обновляем статус - с отладочной информацией
    try:
        print(f"🔄 Пытаюсь обновить статус записи {booking_id} на '{new_status}'")
        success = models.Записи.update_status(booking_id, new_status)

        if success:
            print(f"✅ Статус успешно обновлен")
            return jsonify({
                'success': True,
                'message': 'Статус обновлен',
                'new_status': new_status,
                'booking_id': booking_id
            })
        else:
            print(f"❌ Метод update_status вернул False")
            return jsonify({'success': False, 'error': 'Ошибка обновления статуса в базе данных'})

    except Exception as e:
        print(f"❌ Исключение при обновлении статуса: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({'success': False, 'error': f'Исключение: {str(e)}'})

# Подтверждение всех ожидающих записей
@app.route('/bookings/confirm-all', methods=['POST'])
@login_required
def confirm_all_pending():
    user_id = session['user_id']
    user_role = models.get_user_role(user_id)

    if not user_role['is_employee']:
        return jsonify({'success': False, 'error': 'Доступ только для сотрудников'})

    employee_info = models.Сотрудники.get_by_person_id(user_id)
    if not employee_info:
        return jsonify({'success': False, 'error': 'Сотрудник не найден'})

    # Получаем все ожидающие записи сотрудника
    bookings = models.Записи.get_employee_bookings(
        employee_info['КодСотрудника'],
        filters={'status': 'ожидание'}
    )

    count = 0
    for booking in bookings:
        models.Записи.update_status(booking['КодЗаписи'], 'подтверждено')
        count += 1

    return jsonify({'success': True, 'count': count})


    return render_template('edit_employee.html', employee=employee)
@app.route('/admin')
@login_required
@admin_required
def admin():
    """Главная страница админ-панели с карточками"""
    try:
        with get_db_connection() as conn:
            cursor = conn.cursor(dictionary=True)

            # Общая статистика
            stats = {}

            # Всего клиентов
            cursor.execute("SELECT COUNT(*) as total FROM Клиенты")
            stats['total_clients'] = cursor.fetchone()['total']

            # Всего сотрудников
            cursor.execute("SELECT COUNT(*) as total FROM Сотрудники")
            stats['total_employees'] = cursor.fetchone()['total']

            # Записи на сегодня
            today = datetime.now().date()
            cursor.execute("""
                SELECT COUNT(*) as total, 
                       COALESCE(SUM(ИтоговаяСтоимость), 0) as revenue_today 
                FROM Записи 
                WHERE DATE(ДатаЗаписи) = %s
            """, (today,))
            today_data = cursor.fetchone()
            stats['today_bookings'] = today_data['total'] if today_data else 0
            stats['revenue_today'] = today_data['revenue_today'] if today_data else 0

            # Статистика по статусам (все время)
            cursor.execute("""
                SELECT 
                    SUM(CASE WHEN Статус = 'ожидание' THEN 1 ELSE 0 END) as pending_bookings,
                    SUM(CASE WHEN Статус = 'подтверждено' THEN 1 ELSE 0 END) as confirmed_bookings,
                    SUM(CASE WHEN Статус = 'выполнено' THEN 1 ELSE 0 END) as completed_bookings,
                    SUM(CASE WHEN Статус = 'отменено' THEN 1 ELSE 0 END) as cancelled_bookings
                FROM Записи
            """)
            status_stats = cursor.fetchone()
            if status_stats:
                stats.update(status_stats)
            else:
                stats.update({
                    'pending_bookings': 0,
                    'confirmed_bookings': 0,
                    'completed_bookings': 0,
                    'cancelled_bookings': 0
                })

            # Последние записи (10) - обновленный запрос
            cursor.execute("""
                SELECT 
                    z.*,
                    kf.Фамилия as Клиент_Фамилия,
                    kf.Имя as Клиент_Имя,
                    sf.Фамилия as Сотрудник_Фамилия,
                    sf.Имя as Сотрудник_Имя,
                    u.НазваниеУслуги
                FROM Записи z
                LEFT JOIN Клиенты k ON z.КодКлиента = k.КодКлиента
                LEFT JOIN ФизическиеЛица kf ON k.КодФизическогоЛица = kf.КодФизическогоЛица
                LEFT JOIN Сотрудники s ON z.КодСотрудника = s.КодСотрудника
                LEFT JOIN ФизическиеЛица sf ON s.КодФизическогоЛица = sf.КодФизическогоЛица
                LEFT JOIN Услуги u ON z.КодУслуги = u.КодУслуги
                ORDER BY z.ДатаЗаписи DESC, z.ВремяНачала DESC
                LIMIT 10
            """)
            recent_bookings = cursor.fetchall()

        return render_template('admin.html',
                               stats=stats,
                               recent_bookings=recent_bookings,
                               format_time=format_time)

    except Exception as e:
        print(f"Error in admin_dashboard: {e}")
        import traceback
        traceback.print_exc()
        # Возвращаем пустые данные в случае ошибки
        return render_template('admin.html',
                               stats={
                                   'total_clients': 0,
                                   'total_employees': 0,
                                   'today_bookings': 0,
                                   'revenue_today': 0,
                                   'pending_bookings': 0,
                                   'confirmed_bookings': 0,
                                   'completed_bookings': 0,
                                   'cancelled_bookings': 0
                               },
                               recent_bookings=[],
                               format_time=format_time)


def get_db_connection():
    """Получить соединение с базой данных"""
    return models.get_db()


@app.route('/debug/employee/bookings')
@login_required
@employee_required
def debug_employee_bookings():
    """Отладочный маршрут для проверки записей сотрудника"""
    employee_info = Сотрудники.get_by_person_id(session['user_id'])

    if not employee_info:
        return jsonify({'error': 'Сотрудник не найден'})

    # Получаем все записи
    all_bookings = Сотрудники.get_employee_bookings(employee_info['КодСотрудника'])

    # Также получаем через разные методы
    completed = Сотрудники.get_completed_bookings(employee_info['КодСотрудника'])
    upcoming = Сотрудники.get_upcoming_bookings(employee_info['КодСотрудника'])

    return jsonify({
        'employee_id': employee_info['КодСотрудника'],
        'employee_name': f"{employee_info['Фамилия']} {employee_info['Имя']}",
        'all_bookings_count': len(all_bookings) if all_bookings else 0,
        'all_bookings': all_bookings[:5] if all_bookings else [],
        'completed_count': len(completed) if completed else 0,
        'upcoming_count': len(upcoming) if upcoming else 0,
        'raw_sql': f"SELECT * FROM Записи WHERE КодСотрудника = {employee_info['КодСотрудника']}"
    })

def get_db_connection():
    """Получить соединение с базой данных"""
    return models.get_db()
# Удаление записи администратором
@app.route('/admin/booking/<int:booking_id>/delete', methods=['POST'])
@login_required
@admin_required
def admin_delete_booking(booking_id):
    """Удаление записи администратором"""
    try:
        booking = models.Записи.get_by_id(booking_id)

        if not booking:
            flash('Запись не найдена', 'danger')
            return redirect(url_for('view_bookings'))

        # Удаляем запись
        success = models.Записи.delete(booking_id)

        if success:
            flash('Запись успешно удалена', 'success')
        else:
            flash('Ошибка при удалении записи', 'danger')

    except Exception as e:
        flash(f'Ошибка при удалении записи: {str(e)}', 'danger')

    return redirect(url_for('view_bookings'))

def get_top_masters(start_date, end_date, limit=5):
    """Получить топ мастеров за период"""
    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        query = """
        SELECT 
            s.КодСотрудника,
            f.Фамилия,
            f.Имя,
            p.НазваниеДолжности as Должность,
            COUNT(z.КодЗаписи) as bookings_count,
            COALESCE(SUM(z.ИтоговаяСтоимость), 0) as total_revenue,
            COALESCE(AVG(o.Оценка), 0) as rating
        FROM Записи z
        JOIN Сотрудники s ON z.КодСотрудника = s.КодСотрудника
        JOIN ФизическиеЛица f ON s.КодФизическогоЛица = f.КодФизическогоЛица
        JOIN Должности p ON s.КодДолжности = p.КодДолжности
        LEFT JOIN Отзывы o ON z.КодЗаписи = o.КодЗаписи
        WHERE z.ДатаЗаписи BETWEEN %s AND %s
        GROUP BY s.КодСотрудника, f.Фамилия, f.Имя, p.НазваниеДолжности
        ORDER BY bookings_count DESC
        LIMIT %s
        """

        cursor.execute(query, (start_date, end_date, limit))
        results = cursor.fetchall()
        cursor.close()

        # Форматируем результаты
        formatted_results = []
        for row in results:
            formatted_results.append({
                'КодСотрудника': row['КодСотрудника'],
                'Сотрудник_Фамилия': row['Фамилия'],
                'Сотрудник_Имя': row['Имя'],
                'Должность': row['Должность'],
                'bookings_count': row['bookings_count'],
                'total_revenue': row['total_revenue'],
                'rating': row['rating'] or 0
            })

        return formatted_results

    except Exception as e:
        print(f"Error in get_top_masters: {e}")
        return []


def get_daily_stats(start_date, end_date):
    """Получить ежедневную статистику"""
    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        query = """
        SELECT 
            DATE(ДатаЗаписи) as date,
            COUNT(*) as bookings,
            COALESCE(SUM(ИтоговаяСтоимость), 0) as revenue
        FROM Записи
        WHERE ДатаЗаписи BETWEEN %s AND %s
        GROUP BY DATE(ДатаЗаписи)
        ORDER BY date
        """

        cursor.execute(query, (start_date, end_date))
        daily_data = cursor.fetchall()
        cursor.close()

        # Форматируем данные для графика
        labels = []
        bookings = []
        revenue_data = []
        total_bookings = 0
        total_revenue = 0

        for day in daily_data:
            labels.append(day['date'].strftime('%d.%m'))
            bookings.append(day['bookings'])
            revenue_data.append(round(day['revenue'] / 1000, 1)) if day['revenue'] else revenue_data.append(0)
            total_bookings += day['bookings']
            total_revenue += day['revenue'] or 0

        return {
            'labels': labels,
            'bookings': bookings,
            'revenue_data': revenue_data,
            'total': total_bookings,
            'revenue': total_revenue
        }

    except Exception as e:
        print(f"Error in get_daily_stats: {e}")
        return {
            'labels': [],
            'bookings': [],
            'revenue_data': [],
            'total': 0,
            'revenue': 0
        }


def get_recent_bookings(start_date, end_date, limit=10):
    """Получить последние записи"""
    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        query = """
        SELECT 
            z.КодЗаписи,
            z.КодКлиента,
            z.КодСотрудника,
            z.КодУслуги,
            z.ДатаЗаписи,
            z.ВремяНачала,
            z.Статус,
            z.ИтоговаяСтоимость,
            kf.Фамилия as Клиент_Фамилия,
            kf.Имя as Клиент_Имя,
            sf.Фамилия as Сотрудник_Фамилия,
            sf.Имя as Сотрудник_Имя,
            u.НазваниеУслуги
        FROM Записи z
        LEFT JOIN Клиенты k ON z.КодКлиента = k.КодКлиента
        LEFT JOIN ФизическиеЛица kf ON k.КодФизическогоЛица = kf.КодФизическогоЛица
        LEFT JOIN Сотрудники s ON z.КодСотрудника = s.КодСотрудника
        LEFT JOIN ФизическиеЛица sf ON s.КодФизическогоЛица = sf.КодФизическогоЛица
        LEFT JOIN Услуги u ON z.КодУслуги = u.КодУслуги
        WHERE z.ДатаЗаписи BETWEEN %s AND %s
        ORDER BY z.ДатаЗаписи DESC, z.ВремяНачала DESC
        LIMIT %s
        """

        cursor.execute(query, (start_date, end_date, limit))
        results = cursor.fetchall()
        cursor.close()

        return results

    except Exception as e:
        print(f"Error in get_recent_bookings: {e}")
        return []
# Список клиентов
@app.route('/admin/clients')
@login_required
@admin_required
def clients_list():
    clients = models.Клиенты.get_all()
    return render_template('clients.html', clients=clients)


@app.route('/admin/employees')
@login_required
@admin_required
def employees_list():
    # Получаем параметры фильтрации из запроса
    search = request.args.get('search', '').strip()
    status_filter = request.args.get('status', '')
    position_filter = request.args.get('position', '')
    level_filter = request.args.get('level', '')
    specialization_filter = request.args.get('specialization', '').strip()
    hire_date_from = request.args.get('hire_date_from', '')
    hire_date_to = request.args.get('hire_date_to', '')
    sort_by = request.args.get('sort_by', '')

    # Базовый запрос
    query = """
        SELECT e.*, f.Фамилия, f.Имя, f.Отчество, f.Email, 
               p.НазваниеДолжности, u.НазваниеУровня
        FROM Сотрудники e
        JOIN ФизическиеЛица f ON e.КодФизическогоЛица = f.КодФизическогоЛица
        JOIN Должности p ON e.КодДолжности = p.КодДолжности
        JOIN УровниСотрудников u ON e.КодУровня = u.КодУровня
        WHERE 1=1
    """

    params = []

    # Применяем фильтры
    if search:
        query += " AND (f.Фамилия LIKE %s OR f.Имя LIKE %s OR f.Отчество LIKE %s)"
        params.extend([f'%{search}%', f'%{search}%', f'%{search}%'])

    if status_filter:
        query += " AND e.СтатусСотрудника = %s"
        params.append(status_filter)

    if position_filter:
        query += " AND e.КодДолжности = %s"
        params.append(position_filter)

    if level_filter:
        query += " AND e.КодУровня = %s"
        params.append(level_filter)

    if specialization_filter:
        query += " AND e.Специализация LIKE %s"
        params.append(f'%{specialization_filter}%')

    if hire_date_from:
        query += " AND e.ДатаПриема >= %s"
        params.append(hire_date_from)

    if hire_date_to:
        query += " AND e.ДатаПриема <= %s"
        params.append(hire_date_to)

    # Сортировка
    if sort_by == 'name_asc':
        query += " ORDER BY f.Фамилия ASC, f.Имя ASC"
    elif sort_by == 'name_desc':
        query += " ORDER BY f.Фамилия DESC, f.Имя DESC"
    elif sort_by == 'hire_date_desc':
        query += " ORDER BY e.ДатаПриема DESC"
    elif sort_by == 'hire_date_asc':
        query += " ORDER BY e.ДатаПриема ASC"
    else:
        query += " ORDER BY f.Фамилия, f.Имя"

    # Получаем сотрудников
    connection = models.get_db()
    cursor = connection.cursor(dictionary=True)
    cursor.execute(query, params)
    employees = cursor.fetchall()

    # Получаем все должности и уровни для фильтров
    cursor.execute("SELECT * FROM Должности ORDER BY НазваниеДолжности")
    positions = cursor.fetchall()

    cursor.execute("SELECT * FROM УровниСотрудников ORDER BY КоэффициентСтавки")
    levels = cursor.fetchall()

    cursor.close()

    return render_template('employees.html',
                           employees=employees,
                           positions=positions,
                           levels=levels)
# Просмотр всех записей с фильтрацией
@app.route('/bookings')
@login_required
def view_bookings():
    user_role = models.get_user_role(session['user_id'])

    # Получаем параметры фильтрации
    status_filter = request.args.get('status', 'все')
    date_from = request.args.get('date_from')
    date_to = request.args.get('date_to')
    employee_id = request.args.get('employee_id')
    client_search = request.args.get('client_search')

    # Формируем фильтры
    filters = {}

    if user_role['is_admin'] or user_role['is_employee']:
        if status_filter and status_filter != 'все':
            filters['status'] = status_filter
        if date_from:
            filters['date_from'] = date_from
        if date_to:
            filters['date_to'] = date_to
        if employee_id:
            filters['employee_id'] = employee_id
        if client_search:
            filters['client_search'] = client_search

        # Получаем записи с фильтрами
        bookings = models.Записи.get_all_with_filters(filters)

        # Получаем сотрудников для фильтра
        employees = models.Сотрудники.get_active()

    elif user_role['is_client']:
        client = models.Клиенты.get_by_person_id(session['user_id'])
        if client:
            if status_filter and status_filter != 'все':
                filters['status'] = status_filter
            if date_from:
                filters['date_from'] = date_from
            if date_to:
                filters['date_to'] = date_to

            bookings = models.Записи.get_by_client_with_filters(client['КодКлиента'], filters)
        else:
            bookings = []
        employees = []
    else:
        flash('Доступ запрещен', 'danger')
        return redirect(url_for('index'))

    # Статусы для фильтра
    statuses = [
        {'value': 'все', 'name': 'Все статусы'},
        {'value': 'ожидание', 'name': 'Ожидание'},
        {'value': 'подтверждено', 'name': 'Подтверждено'},
        {'value': 'выполнено', 'name': 'Выполнено'},
        {'value': 'отменено', 'name': 'Отменено'},
        {'value': 'неявка', 'name': 'Неявка'}
    ]

    return render_template('view_bookings.html',
                           bookings=bookings,
                           statuses=statuses,
                           employees=employees,
                           user_role=user_role,
                           current_status=status_filter,
                           current_date_from=date_from,
                           current_date_to=date_to,
                           current_employee_id=employee_id,
                           current_client_search=client_search)
# routes.py - исправленный маршрут create_booking

@app.route('/create_booking', methods=['GET', 'POST'])
@login_required
def create_booking():
    """Создание новой записи (только для клиентов)"""
    from datetime import datetime, timedelta, date

    # Получаем текущую дату
    today = date.today()

    user_role = models.get_user_role(session['user_id'])

    # Проверяем, что пользователь - КЛИЕНТ
    if not user_role['is_client']:
        flash('Только клиенты могут создавать записи', 'danger')
        return redirect(url_for('index'))

    client = models.Клиенты.get_by_person_id(session['user_id'])

    if not client:
        flash('Клиент не найден', 'danger')
        return redirect(url_for('index'))

    # GET запрос - отображение формы
    if request.method == 'GET':
        # Получаем услуги
        services = models.Услуги.get_all()

        if not services:
            flash('Нет доступных услуг', 'warning')
            return redirect(url_for('client_dashboard'))

        # Проверяем, выбрана ли услуга в GET параметрах
        selected_service_id = request.args.get('service_id')
        employees = []

        if selected_service_id:
            # Проверяем, что услуга существует
            service = models.Услуги.get_by_id(selected_service_id)
            if not service:
                flash('Услуга не найдена', 'danger')
                return redirect(url_for('create_booking'))

            # Получаем сотрудников для выбранной услуги
            employees = models.Услуги.get_available_employees(selected_service_id)

            if not employees:
                flash('Для выбранной услуги нет доступных специалистов. Пожалуйста, выберите другую услугу.', 'warning')
                return redirect(url_for('create_booking'))

            # Добавляем информацию об уровне владения
            for employee in employees:
                query = """
                    SELECT УровеньВладения 
                    FROM УслугиСотрудников 
                    WHERE КодСотрудника = %s AND КодУслуги = %s
                """
                skill_result = models.execute_query(query, (employee['КодСотрудника'], selected_service_id),
                                                    fetchone=True)
                if skill_result:
                    employee['УровеньВладения'] = skill_result['УровеньВладения']
                else:
                    employee['УровеньВладения'] = 'средний'

        return render_template('create_booking.html',
                               services=services,
                               employees=employees,
                               client=client,
                               selected_service_id=selected_service_id,
                               today=today)

    # POST запрос - создание записи
    elif request.method == 'POST':
        try:
            # Получаем данные из формы
            service_id = request.form.get('service_id')
            employee_id = request.form.get('employee_id')
            booking_date = request.form.get('booking_date')
            start_time = request.form.get('start_time')
            notes = request.form.get('notes', '')

            # Отладочная информация
            print(f"[DEBUG] Данные из формы:")
            print(f"  service_id: {service_id}")
            print(f"  employee_id: {employee_id}")
            print(f"  booking_date: {booking_date}")
            print(f"  start_time: {start_time}")
            print(f"  notes: {notes}")

            # ВАЖНО: Проверяем все обязательные поля
            if not service_id:
                flash('Не выбрана услуга', 'danger')
                return redirect(url_for('create_booking'))

            if not employee_id:
                flash('Не выбран специалист', 'danger')
                return redirect(url_for('create_booking', service_id=service_id))

            if not booking_date:
                flash('Не выбрана дата', 'danger')
                return redirect(url_for('create_booking', service_id=service_id))

            if not start_time:
                flash('Не выбрано время', 'danger')
                return redirect(url_for('create_booking', service_id=service_id))

            # Проверяем, что дата не в прошлом
            booking_date_obj = datetime.strptime(booking_date, '%Y-%m-%d').date()
            if booking_date_obj < today:
                flash('Нельзя записаться на прошедшую дату', 'danger')
                return redirect(url_for('create_booking', service_id=service_id))

            # Проверяем, что выбранный сотрудник может выполнять услугу
            print(f"[DEBUG] Проверка возможности сотрудника {employee_id} выполнять услугу {service_id}")
            can_do_service = models.СотрудникиУслуги.check_employee_can_do_service(employee_id, service_id)

            if not can_do_service:
                print(f"[DEBUG] Сотрудник {employee_id} не может выполнять услугу {service_id}")
                flash('Выбранный сотрудник не предоставляет эту услугу. Пожалуйста, выберите другого специалиста.',
                      'danger')
                return redirect(url_for('create_booking', service_id=service_id))

            # Получаем данные об услуге
            service = models.Услуги.get_by_id(service_id)
            if not service:
                flash('Услуга не найдена', 'danger')
                return redirect(url_for('create_booking', service_id=service_id))

            # Проверяем доступность времени
            print(f"[DEBUG] Проверка доступности времени для сотрудника {employee_id} на {booking_date} в {start_time}")
            existing = models.Записи.check_time_availability(employee_id, booking_date, start_time)

            if existing:
                print(f"[DEBUG] Время занято: {existing}")
                flash('Выбранное время уже занято. Пожалуйста, выберите другое время.', 'danger')
                return redirect(url_for('create_booking', service_id=service_id))

            # Проверяем, что время не в прошлом для сегодняшней даты
            if booking_date_obj == today:
                current_time = datetime.now().time()
                selected_time = datetime.strptime(start_time, '%H:%M').time()

                # Добавляем буфер 30 минут
                buffer_time = (datetime.now() + timedelta(minutes=30)).time()

                if selected_time < buffer_time:
                    flash(
                        'Нельзя записаться на прошедшее время. Выберите время как минимум на 30 минут позже текущего.',
                        'danger')
                    return redirect(url_for('create_booking', service_id=service_id))

            # Вычисляем время окончания
            start_dt = datetime.strptime(start_time, '%H:%M')
            end_time_obj = (start_dt + timedelta(minutes=service['ДлительностьМинут'])).time()

            # Рассчитываем стоимость
            price = float(service['БазоваяСтоимость'])
            discount = float(client.get('ПроцентСкидки', 0) or 0)
            discount_amount = price * (discount / 100)
            final_price = price - discount_amount

            print(f"[DEBUG] Расчет стоимости:")
            print(f"  Базовая цена: {price}")
            print(f"  Скидка клиента: {discount}%")
            print(f"  Сумма скидки: {discount_amount}")
            print(f"  Итоговая цена: {final_price}")

            # Создаем запись
            print(f"[DEBUG] Создание записи...")
            booking_id = models.Записи.create(
                client_id=client['КодКлиента'],
                employee_id=employee_id,
                service_id=service_id,
                booking_date=booking_date,
                start_time=start_time,
                end_time=end_time_obj.strftime('%H:%M'),
                price=price,
                discount_applied=discount_amount,
                final_price=final_price,
                notes=notes
            )

            print(f"[DEBUG] Запись успешно создана с ID: {booking_id}")
            flash('Запись успешно создана!', 'success')

            # Отправляем уведомления
            try:
                # Получаем данные сотрудника
                employee_query = """
                    SELECT фл.Email, фл.Фамилия, фл.Имя
                    FROM Сотрудники с
                    JOIN ФизическиеЛица фл ON с.КодФизическогоЛица = фл.КодФизическогоЛица
                    WHERE с.КодСотрудника = %s
                """
                employee_info = models.execute_query(employee_query, (employee_id,), fetchone=True)

                # Получаем данные клиента
                client_query = """
                    SELECT фл.Email, фл.Фамилия, фл.Имя
                    FROM ФизическиеЛица фл
                    WHERE фл.КодФизическогоЛица = %s
                """
                client_info = models.execute_query(client_query, (session['user_id'],), fetchone=True)

                print(f"[DEBUG] Уведомления:")
                print(
                    f"  Сотрудник: {employee_info.get('Фамилия')} {employee_info.get('Имя')} ({employee_info.get('Email')})")
                print(f"  Клиент: {client_info.get('Фамилия')} {client_info.get('Имя')} ({client_info.get('Email')})")

            except Exception as e:
                print(f"[DEBUG] Ошибка при получении данных для уведомлений: {e}")

            # Перенаправляем на dashboard клиента или страницу с записями
            return redirect(url_for('client_dashboard'))

        except ValueError as e:
            print(f"[ERROR] Ошибка формата данных: {e}")
            import traceback
            traceback.print_exc()
            flash(f'Ошибка формата данных: {str(e)}', 'danger')
            return redirect(url_for('create_booking', service_id=request.form.get('service_id')))

        except Exception as e:
            print(f"[ERROR] Ошибка при создании записи: {e}")
            import traceback
            traceback.print_exc()
            flash(f'Ошибка при создании записи: {str(e)}', 'danger')
            # Сохраняем service_id для возврата к форме
            service_id = request.form.get('service_id')
            return redirect(url_for('create_booking', service_id=service_id if service_id else None))

@app.route('/client/my_bookings')
@login_required
def client_my_bookings():
    """Просмотр записей клиента"""
    user_role = models.get_user_role(session['user_id'])

    if not user_role['is_client']:
        flash('Только клиенты могут просматривать свои записи', 'danger')
        return redirect(url_for('index'))

    try:
        # Получаем информацию о клиенте
        client = models.Клиенты.get_by_person_id(session['user_id'])
        if not client:
            flash('Клиент не найден', 'danger')
            return redirect(url_for('client'))

        print(f"[DEBUG] Получение записей для клиента ID: {client['КодКлиента']}")

        # Получаем записи клиента
        query = """
            SELECT 
                з.*,
                кл.ПроцентСкидки,
                ус.НазваниеУслуги,
                с.КодСотрудника,
                фл_с.Фамилия as Сотрудник_Фамилия,
                фл_с.Имя as Сотрудник_Имя,
                фл_с.Отчество as Сотрудник_Отчество,
                фл_кл.Фамилия as Клиент_Фамилия,
                фл_кл.Имя as Клиент_Имя,
                фл_кл.Отчество as Клиент_Отчество
            FROM Записи з
            JOIN Клиенты кл ON з.КодКлиента = кл.КодКлиента
            JOIN Услуги ус ON з.КодУслуги = ус.КодУслуги
            JOIN Сотрудники с ON з.КодСотрудника = с.КодСотрудника
            JOIN ФизическиеЛица фл_с ON с.КодФизическогоЛица = фл_с.КодФизическогоЛица
            JOIN ФизическиеЛица фл_кл ON кл.КодФизическогоЛица = фл_кл.КодФизическогоЛица
            WHERE з.КодКлиента = %s
            ORDER BY з.ДатаЗаписи DESC, з.ВремяНачала DESC
        """

        print(f"[DEBUG] Выполнение SQL запроса для клиента {client['КодКлиента']}")

        # Используем execute_query с fetchall=True
        bookings = models.execute_query(query, (client['КодКлиента'],), fetchall=True)

        if bookings is None:
            bookings = []

        print(f"[DEBUG] Найдено записей: {len(bookings)}")

        if bookings:
            for i, booking in enumerate(bookings[:3]):  # Выводим информацию о первых 3 записях
                print(f"[DEBUG] Запись #{i + 1}: "
                      f"ID: {booking.get('КодЗаписи')}, "
                      f"Дата: {booking.get('ДатаЗаписи')}, "
                      f"Услуга: {booking.get('НазваниеУслуги')}, "
                      f"Статус: {booking.get('Статус')}")

        return render_template('client_my_bookings.html',
                               bookings=bookings,
                               client=client,
                               user_role=user_role)

    except Exception as e:
        print(f"[ERROR] Ошибка при получении записей клиента: {str(e)}")
        import traceback
        traceback.print_exc()
        flash(f'Ошибка при загрузке записей: {str(e)}', 'danger')
        return redirect(url_for('client'))
# Добавление сотрудника (АДМИН)
@app.route('/admin/create_employee', methods=['GET', 'POST'])
@login_required
@admin_required
def create_employee():
    if request.method == 'POST':
        try:
            # Данные физического лица
            last_name = request.form.get('last_name', '').strip()
            first_name = request.form.get('first_name', '').strip()
            middle_name = request.form.get('middle_name', '').strip()
            email = request.form.get('email', '').strip()

            # Получаем телефон из полного форматированного поля
            phone = request.form.get('fullPhone', '').strip()
            if not phone:  # Если fullPhone пустой, используем обычное поле
                phone = request.form.get('phone', '').strip()

            phone_type = request.form.get('phone_type', '1')

            # Данные сотрудника
            position_id = request.form.get('position_id')
            level_id = request.form.get('level_id')
            hire_date = request.form.get('hire_date', date.today())
            status = request.form.get('status', 'активен')
            specialization = request.form.get('specialization', '').strip()
            password = request.form.get('password', '').strip()

            # Получаем выбранные услуги
            selected_services = request.form.getlist('services[]')

            # Проверяем обязательные поля
            if not all([last_name, first_name, email, phone, position_id, level_id]):
                flash('Пожалуйста, заполните все обязательные поля', 'danger')
                return redirect(url_for('create_employee'))

            # Проверяем существование пользователя
            existing = models.ФизическиеЛица.get_by_email(email)
            if existing:
                flash('Пользователь с таким email уже существует', 'danger')
                return redirect(url_for('create_employee'))

            # Проверяем пароль
            if not password:
                import random
                import string
                password = ''.join(random.choices(string.ascii_letters + string.digits, k=8))
                flash(f'Пароль не указан. Сгенерирован пароль: {password}', 'info')

            # ПРОСТАЯ ВАЛИДАЦИЯ ТЕЛЕФОНА - принимаем форматированный номер
            phone = phone.strip()

            # Убираем все лишние символы, оставляем только цифры для проверки
            phone_digits = ''.join(filter(str.isdigit, phone))

            # Минимальная проверка - должен быть номер
            if not phone_digits or len(phone_digits) < 6:
                flash('Введите корректный номер телефона (минимум 6 цифр)', 'danger')
                return redirect(url_for('create_employee'))

            # Сохраняем форматированный номер как есть (JavaScript уже отформатировал)
            final_phone = phone

            # Создаем пользователя
            person_id = models.ФизическиеЛица.create(
                last_name=last_name,
                first_name=first_name,
                middle_name=middle_name,
                email=email,
                password=password
            )

            # Преобразуем phone_type в int
            try:
                phone_type_id = int(phone_type)
            except (ValueError, TypeError):
                phone_type_id = 1  # Значение по умолчанию (мобильный)

            # Создаем сотрудника
            employee_id = models.Сотрудники.create(
                person_id=person_id,
                position_id=position_id,
                level_id=level_id,
                hire_date=hire_date,
                status=status,
                specialization=specialization
            )

            # Добавляем телефон
            models.Телефоны.create(
                phone_number=final_phone,
                person_id=person_id,
                phone_type_id=phone_type_id
            )

            # Добавляем связи с выбранными услугами
            if selected_services:
                connection = models.get_db()
                cursor = connection.cursor()

                for service_id in selected_services:
                    if service_id and service_id.strip():  # Проверяем что ID не пустой
                        # Определяем уровень владения в зависимости от уровня сотрудника
                        if level_id == '1':  # Начальный уровень
                            skill_level = 'начальный'
                        elif level_id == '2':  # Средний уровень
                            skill_level = 'средний'
                        elif level_id == '3':  # Эксперт
                            skill_level = 'эксперт'
                        else:
                            skill_level = 'средний'  # По умолчанию

                        # Проверяем, существует ли уже связь
                        cursor.execute("""
                            SELECT * FROM УслугиСотрудников 
                            WHERE КодСотрудника = %s AND КодУслуги = %s
                        """, (employee_id, service_id))

                        if not cursor.fetchone():
                            cursor.execute("""
                                INSERT INTO УслугиСотрудников (КодСотрудника, КодУслуги, УровеньВладения)
                                VALUES (%s, %s, %s)
                            """, (employee_id, service_id, skill_level))

                connection.commit()
                cursor.close()
                flash(f'Добавлено {len(selected_services)} услуг для сотрудника', 'success')

            flash(f'Сотрудник {last_name} {first_name} успешно создан!', 'success')
            return redirect(url_for('employees_list'))

        except Exception as e:
            flash(f'Ошибка при создании сотрудника: {str(e)}', 'danger')
            import traceback
            traceback.print_exc()
            return redirect(url_for('create_employee'))

    # GET запрос
    positions = models.Должности.get_all()
    levels = models.УровниСотрудников.get_all()

    # Получаем типы телефонов
    connection = models.get_db()
    cursor = connection.cursor(dictionary=True)
    cursor.execute("SELECT * FROM ТипыТелефонов ORDER BY КодТипаТелефона")
    phone_types = cursor.fetchall()

    # Получаем все активные услуги
    cursor.execute("""
        SELECT 
            у.*,
            к.НазваниеКатегории as Категория
        FROM Услуги у
        LEFT JOIN КатегорииУслуг к ON у.КодКатегории = к.КодКатегории
        WHERE у.Активна = TRUE 
        ORDER BY к.НазваниеКатегории, у.НазваниеУслуги
    """)
    all_services = cursor.fetchall()

    # Группируем услуги по категориям
    services_by_category = {}
    for service in all_services:
        category = service['Категория'] or 'Без категории'
        if category not in services_by_category:
            services_by_category[category] = []
        services_by_category[category].append(service)

    cursor.close()

    return render_template('create_employee.html',
                           positions=positions,
                           levels=levels,
                           phone_types=phone_types,
                           services_by_category=services_by_category,
                           today=date.today())


# Удаление сотрудника
@app.route('/admin/employee/<int:employee_id>/delete', methods=['POST'])
@login_required
@admin_required
def delete_employee(employee_id):
    try:
        connection = models.get_db()
        cursor = connection.cursor()

        # Получаем физическое лицо сотрудника
        cursor.execute("""
            SELECT КодФизическогоЛица FROM Сотрудники 
            WHERE КодСотрудника = %s
        """, (employee_id,))

        employee = cursor.fetchone()

        if not employee:
            return jsonify({'success': False, 'message': 'Сотрудник не найден'}), 404

        person_id = employee[0]

        # Удаляем связи с услугами
        cursor.execute("""
            DELETE FROM УслугиСотрудников 
            WHERE КодСотрудника = %s
        """, (employee_id,))

        # Удаляем телефоны
        cursor.execute("""
            DELETE FROM Телефоны 
            WHERE КодФизическогоЛица = %s
        """, (person_id,))

        # Удаляем записи сотрудника (или можно установить NULL)
        cursor.execute("""
            UPDATE Записи SET КодСотрудника = NULL 
            WHERE КодСотрудника = %s
        """, (employee_id,))

        # Удаляем сотрудника
        cursor.execute("""
            DELETE FROM Сотрудники 
            WHERE КодСотрудника = %s
        """, (employee_id,))

        # Проверяем, является ли пользователь также клиентом
        cursor.execute("""
            SELECT COUNT(*) FROM Клиенты 
            WHERE КодФизическогоЛица = %s
        """, (person_id,))

        is_client = cursor.fetchone()[0] > 0

        # Если не является клиентом, удаляем физическое лицо
        if not is_client:
            # Удаляем физическое лицо
            cursor.execute("""
                DELETE FROM ФизическиеЛица 
                WHERE КодФизическогоЛица = %s
            """, (person_id,))

        connection.commit()
        cursor.close()

        flash('Сотрудник успешно удален', 'success')
        return jsonify({'success': True, 'message': 'Сотрудник успешно удален'})

    except Exception as e:
        connection.rollback()
        print(f'Ошибка при удалении сотрудника: {str(e)}')
        import traceback
        traceback.print_exc()
        return jsonify({'success': False, 'message': f'Ошибка при удалении: {str(e)}'}), 500


# Редактирование сотрудника
@admin_required
@app.route('/admin/employee/<int:employee_id>/edit', methods=['GET', 'POST'])
def edit_employee(employee_id):
    """Страница редактирования сотрудника"""
    try:
        # Получаем данные сотрудника через модели
        print(f"[DEBUG] Получаем сотрудника с ID={employee_id}")
        employee = models.Сотрудники.get_by_id(employee_id)

        if not employee:
            print(f"[DEBUG] Сотрудник {employee_id} не найден")
            flash('Сотрудник не найден!', 'error')
            return redirect(url_for('employees_list'))

        print(f"[DEBUG] Сотрудник найден: {employee.get('Фамилия')} {employee.get('Имя')}")

        if request.method == 'POST':
            print(f"[DEBUG] POST запрос на редактирование сотрудника {employee_id}")
            # Получаем данные из формы
            surname = request.form.get('surname', '').strip()
            name = request.form.get('name', '').strip()
            patronymic = request.form.get('patronymic', '').strip()
            email = request.form.get('email', '').strip()
            phone = request.form.get('phone', '').strip()
            position_id = request.form.get('position_id', '')
            level_id = request.form.get('level_id', '')
            specialization = request.form.get('specialization', '').strip()
            status = request.form.get('status', '').strip()
            hire_date = request.form.get('hire_date', '')
            dismissal_date = request.form.get('dismissal_date', '') or None

            # Валидация
            errors = []
            if not surname:
                errors.append('Фамилия обязательна для заполнения')
            if not name:
                errors.append('Имя обязательно для заполнения')
            if not email:
                errors.append('Email обязателен для заполнения')
            elif not re.match(r'^[\w\.-]+@[\w\.-]+\.\w+$', email):
                errors.append('Некорректный формат email')

            if errors:
                for error in errors:
                    flash(error, 'error')
            else:
                try:
                    connection = models.get_db()
                    cursor = connection.cursor()

                    # Получаем person_id из результата запроса
                    person_id = employee.get('КодФизическогоЛица')
                    if not person_id:
                        flash('Ошибка: не найден ID физического лица', 'error')
                        return redirect(url_for('edit_employee', employee_id=employee_id))

                    print(f"[DEBUG] Person ID для обновления: {person_id}")

                    # Обновляем данные физического лица
                    print(f"[DEBUG] Обновляем ФизическиеЛица для person_id={person_id}")
                    cursor.execute("""
                        UPDATE ФизическиеЛица 
                        SET Фамилия = %s, Имя = %s, Отчество = %s, Email = %s
                        WHERE КодФизическогоЛица = %s
                    """, (surname, name, patronymic, email, person_id))

                    # Обновляем телефон
                    if phone:
                        print(f"[DEBUG] Обновляем телефон: {phone}")
                        # Проверяем, есть ли уже телефон (кортеж вместо словаря)
                        cursor.execute("""
                            SELECT COUNT(*) as count FROM Телефоны 
                            WHERE КодФизическогоЛица = %s AND Основной = TRUE
                        """, (person_id,))

                        result = cursor.fetchone()
                        print(f"[DEBUG] Результат проверки телефона (тип: {type(result)}): {result}")

                        # Обрабатываем как кортеж
                        phone_exists = False
                        if isinstance(result, tuple):
                            phone_exists = result[0] > 0  # Первый элемент кортежа
                        elif isinstance(result, dict):
                            phone_exists = result.get('count', 0) > 0
                        else:
                            phone_exists = False

                        if phone_exists:
                            # Обновляем существующий телефон
                            cursor.execute("""
                                UPDATE Телефоны 
                                SET НомерТелефона = %s
                                WHERE КодФизическогоЛица = %s AND Основной = TRUE
                            """, (phone, person_id))
                        else:
                            # Создаем новый телефон
                            cursor.execute("""
                                INSERT INTO Телефоны (НомерТелефона, КодФизическогоЛица, КодТипаТелефона, Основной)
                                VALUES (%s, %s, 1, TRUE)
                            """, (phone, person_id))

                    # Обновляем данные сотрудника
                    print(f"[DEBUG] Обновляем Сотрудники для employee_id={employee_id}")
                    cursor.execute("""
                        UPDATE Сотрудники 
                        SET КодДолжности = %s, КодУровня = %s, Специализация = %s, 
                            СтатусСотрудника = %s, ДатаПриема = %s, ДатаУвольнения = %s
                        WHERE КодСотрудника = %s
                    """, (
                        position_id if position_id else None,
                        level_id if level_id else None,
                        specialization, status,
                        hire_date if hire_date else None,
                        dismissal_date,
                        employee_id
                    ))

                    connection.commit()
                    cursor.close()

                    print(f"[DEBUG] Обновление успешно завершено")
                    flash('Данные сотрудника успешно обновлены!', 'success')
                    return redirect(url_for('employees_list'))

                except Exception as e:
                    print(f"[DEBUG] Ошибка при обновлении: {str(e)}")
                    import traceback
                    traceback.print_exc()
                    if 'connection' in locals():
                        connection.rollback()
                    flash(f'Ошибка при обновлении данных: {str(e)}', 'error')

        # Получаем справочники для формы
        positions = models.Должности.get_all()
        levels = models.УровниСотрудников.get_all()

        # Форматируем даты для формы
        hire_date_formatted = ''
        if employee.get('ДатаПриема'):
            if hasattr(employee['ДатаПриема'], 'strftime'):
                hire_date_formatted = employee['ДатаПриема'].strftime('%Y-%m-%d')
            else:
                hire_date_formatted = str(employee['ДатаПриема'])

        dismissal_date_formatted = ''
        if employee.get('ДатаУвольнения'):
            if hasattr(employee['ДатаУвольнения'], 'strftime'):
                dismissal_date_formatted = employee['ДатаУвольнения'].strftime('%Y-%m-%d')
            else:
                dismissal_date_formatted = str(employee['ДатаУвольнения'])

        return render_template('edit_employee.html',
                               employee=employee,
                               positions=positions,
                               levels=levels,
                               hire_date_formatted=hire_date_formatted,
                               dismissal_date_formatted=dismissal_date_formatted)

    except Exception as e:
        print(f"[DEBUG] Общая ошибка: {str(e)}")
        import traceback
        traceback.print_exc()
        flash(f'Ошибка: {str(e)}', 'error')
        return redirect(url_for('employees_list'))

# Быстрая смена статуса записи
@app.route('/employee/booking/<int:booking_id>/status', methods=['POST'])
@login_required
@employee_required
def employee_update_booking_status(booking_id):
    """Обновление статуса записи сотрудником"""
    status = request.json.get('status')

    if status not in ['подтверждено', 'выполнено', 'отменено']:
        return jsonify({'success': False, 'error': 'Неверный статус'}), 400

    # Проверяем, что запись принадлежит сотруднику
    employee = models.Сотрудники.get_by_person_id(session['user_id'])
    booking = models.Записи.get_by_id(booking_id)

    if not employee or not booking:
        return jsonify({'success': False, 'error': 'Запись не найдена'}), 404

    if booking['КодСотрудника'] != employee['КодСотрудника']:
        return jsonify({'success': False, 'error': 'Нет доступа к этой записи'}), 403

    try:
        models.Записи.update_status(booking_id, status)

        # Логируем действие
        print(f"📝 Сотрудник {employee['Фамилия']} {employee['Имя']} "
              f"изменил статус записи {booking_id} на {status}")

        return jsonify({'success': True, 'message': 'Статус обновлен'})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

# Обновление статуса записи (для администраторов и сотрудников)
@app.route('/booking/<int:booking_id>/status', methods=['POST'])
@login_required
def update_booking_status(booking_id):
    """Обновление статуса записи - для всех ролей"""
    try:
        user_id = session['user_id']
        user_role = models.get_user_role(user_id)
        data = request.get_json()
        new_status = data.get('status')

        if not new_status:
            return jsonify({'success': False, 'error': 'Статус не указан'}), 400

        # Проверяем существование записи
        booking = models.Записи.get_by_id(booking_id)
        if not booking:
            return jsonify({'success': False, 'error': 'Запись не найдена'}), 404

        # Проверяем права доступа
        if user_role['is_admin']:
            # Админ может менять любые статусы
            pass
        elif user_role['is_employee']:
            # Сотрудник может менять только свои записи
            employee_info = models.Сотрудники.get_by_person_id(user_id)
            if not employee_info or booking['КодСотрудника'] != employee_info['КодСотрудника']:
                return jsonify({'success': False, 'error': 'Это не ваша запись'}), 403
        elif user_role['is_client']:
            # Клиент может только отменять СВОИ записи
            client = models.Клиенты.get_by_person_id(user_id)
            if not client or booking['КодКлиента'] != client['КодКлиента']:
                return jsonify({'success': False, 'error': 'Это не ваша запись'}), 403

            # Клиент может только отменять записи
            if new_status != 'отменено':
                return jsonify({'success': False, 'error': 'Клиенты могут только отменять записи'}), 403

            # Клиент может отменять только записи в статусах 'ожидание' и 'подтверждено'
            if booking['Статус'] not in ['ожидание', 'подтверждено']:
                return jsonify({
                    'success': False,
                    'error': f'Нельзя отменить запись со статусом "{booking["Статус"]}"'
                }), 400

            # Проверяем, что запись не в прошлом
            if booking['ДатаЗаписи']:
                booking_date = booking['ДатаЗаписи']
                if isinstance(booking_date, str):
                    try:
                        booking_date = datetime.strptime(booking_date.split(' ')[0], '%Y-%m-%d').date()
                    except:
                        booking_date = datetime.strptime(booking_date, '%Y-%m-%d').date()
                elif hasattr(booking_date, 'date'):
                    booking_date = booking_date.date()

                today = date.today()
                if booking_date < today:
                    return jsonify({'success': False, 'error': 'Нельзя отменить прошедшую запись'}), 400
        else:
            return jsonify({'success': False, 'error': 'Доступ запрещен'}), 403

        # Обновляем статус
        success = models.Записи.update_status(booking_id, new_status)

        if success:
            return jsonify({
                'success': True,
                'message': 'Статус успешно обновлен',
                'new_status': new_status
            })
        else:
            return jsonify({'success': False, 'error': 'Ошибка обновления статуса в базе данных'})

    except Exception as e:
        print(f"❌ Ошибка при обновлении статуса: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({'success': False, 'error': f'Исключение: {str(e)}'}), 500

@app.route('/booking/<int:booking_id>/delete', methods=['POST'])
@login_required
def delete_booking(booking_id):
    """Удаление записи (админ может удалять любые, остальные - только свои)"""
    try:
        user_role = models.get_user_role(session['user_id'])
        booking = models.Записи.get_by_id(booking_id)

        if not booking:
            flash('Запись не найдена', 'danger')
            return redirect(url_for('view_bookings'))

        # Проверяем права
        if user_role['is_admin']:
            # Админ может удалять любые записи
            pass
        elif user_role['is_employee']:
            # Сотрудник может удалять только свои записи
            employee = models.Сотрудники.get_by_person_id(session['user_id'])
            if not employee or booking['КодСотрудника'] != employee['КодСотрудника']:
                flash('У вас нет прав для удаления этой записи', 'danger')
                return redirect(url_for('view_bookings'))
        elif user_role['is_client']:
            # Клиент может удалять только свои записи
            client = models.Клиенты.get_by_person_id(session['user_id'])
            if not client or booking['КодКлиента'] != client['КодКлиента']:
                flash('У вас нет прав для удаления этой записи', 'danger')
                return redirect(url_for('view_bookings'))
        else:
            flash('Доступ запрещен', 'danger')
            return redirect(url_for('view_bookings'))

        # Проверяем, можно ли удалить запись по статусу
        # Админ может удалять любые записи, остальные - только ожидающие или подтвержденные
        if not user_role['is_admin'] and booking['Статус'] not in ['ожидание', 'подтверждено']:
            flash('Можно удалять только записи со статусом "ожидание" или "подтверждено"', 'warning')
            return redirect(url_for('view_bookings'))

        # Удаляем запись
        success = models.Записи.delete(booking_id)

        if success:
            flash('Запись успешно удалена', 'success')
        else:
            flash('Ошибка при удалении записи', 'danger')

    except Exception as e:
        flash(f'Ошибка при удалении записи: {str(e)}', 'danger')

    return redirect(url_for('view_bookings'))



@app.route('/employee/filter', methods=['POST'])
@login_required
@employee_required
def employee_filter():
    """Обработка фильтров через POST (редирект на основной роут с GET параметрами)"""
    status_filter = request.form.get('status_filter', '')
    date_from = request.form.get('date_from', '')
    date_to = request.form.get('date_to', '')
    search = request.form.get('search', '')

    # Формируем URL с GET параметрами
    params = {}
    if status_filter:
        params['status_filter'] = status_filter
    if date_from:
        params['date_from'] = date_from
    if date_to:
        params['date_to'] = date_to
    if search:
        params['search'] = search

    # Редирект на основной роут с GET параметрами
    if params:
        return redirect(url_for('employee_dashboard', **params))
    else:
        return redirect(url_for('employee_dashboard'))
# Просмотр расписания на конкретную дату
@app.route('/employee/schedule/<string:schedule_date>')
@login_required
@employee_required
def employee_schedule_by_date(schedule_date):
    """Просмотр расписания на конкретную дату"""
    employee = models.Сотрудники.get_by_person_id(session['user_id'])

    if not employee:
        flash('Сотрудник не найден', 'danger')
        return redirect(url_for('employee_calendar'))

    try:
        # Проверяем корректность даты
        schedule_date_obj = datetime.strptime(schedule_date, '%Y-%m-%d').date()
    except ValueError:
        flash('Неверный формат даты', 'danger')
        return redirect(url_for('employee_calendar'))

    # Получаем записи на эту дату
    daily_bookings = models.Сотрудники.get_daily_schedule(
        employee['КодСотрудника'],
        schedule_date
    )

    # Получаем доступные слоты
    available_slots = models.Сотрудники.get_available_time_slots(
        employee['КодСотрудника'],
        schedule_date
    )

    return render_template('employee_schedule.html',
                           employee=employee,
                           schedule_date=schedule_date_obj,
                           daily_bookings=daily_bookings,
                           available_slots=available_slots)
@app.route('/admin/positions')
@login_required
@admin_required
def positions_list():
    positions = models.Должности.get_all()
    return render_template('positions_list.html', positions=positions)

# Добавление клиента (АДМИН)
@app.route('/admin/create_client', methods=['GET', 'POST'])
@login_required
@admin_required
def create_client():
    if request.method == 'POST':
        try:
            last_name = request.form.get('last_name', '').strip()
            first_name = request.form.get('first_name', '').strip()
            middle_name = request.form.get('middle_name', '').strip()
            email = request.form.get('email', '').strip()
            phone = request.form.get('phone', '').strip()
            phone_type = request.form.get('phone_type', '1')  # Новое поле
            client_status = request.form.get('status', 'новый')  # Изменено с client_status на status
            discount = float(request.form.get('discount', 0))
            notes = request.form.get('notes', '').strip()
            allergies = request.form.get('allergies', '').strip()
            password = request.form.get('password', '').strip()

            # Проверяем обязательные поля
            if not all([last_name, first_name, email, phone]):
                flash('Пожалуйста, заполните все обязательные поля', 'danger')
                return redirect(url_for('create_client'))

            # Проверяем существование пользователя
            existing = models.ФизическиеЛица.get_by_email(email)
            if existing:
                flash('Пользователь с таким email уже существует', 'danger')
                return redirect(url_for('create_client'))

            # Проверяем пароль
            if not password:
                import random
                import string
                password = ''.join(random.choices(string.ascii_letters + string.digits, k=8))
                flash(f'Пароль не указан. Сгенерирован пароль: {password}', 'info')

            # Создаем пользователя
            person_id = models.ФизическиеЛица.create(
                last_name=last_name,
                first_name=first_name,
                middle_name=middle_name,
                email=email,
                password=password
            )

            # Создаем клиента
            models.Клиенты.create(
                person_id=person_id,
                client_status=client_status,
                discount=discount
            )

            # Преобразуем phone_type в int
            try:
                phone_type_id = int(phone_type)
            except (ValueError, TypeError):
                phone_type_id = 1  # Значение по умолчанию (мобильный)

            # Добавляем телефон
            models.Телефоны.create(
                phone_number=phone,
                person_id=person_id,
                phone_type_id=phone_type_id
            )

            flash(f'Клиент {last_name} {first_name} успешно создан!', 'success')
            return redirect(url_for('clients_list'))

        except Exception as e:
            flash(f'Ошибка при создании клиента: {str(e)}', 'danger')

    # GET запрос
    # Получаем типы телефонов
    connection = models.get_db()
    cursor = connection.cursor(dictionary=True)
    cursor.execute("SELECT * FROM ТипыТелефонов ORDER BY КодТипаТелефона")
    phone_types = cursor.fetchall()
    cursor.close()

    return render_template('create_client.html', phone_types=phone_types)


# Добавьте этот маршрут в app.py после маршрута create_client:

# Редактирование клиента
# Редактирование клиента
@app.route('/admin/client/<int:client_id>/edit', methods=['GET', 'POST'])
@login_required
@admin_required
def edit_client(client_id):
    """Страница редактирования клиента"""
    try:
        # Получаем данные клиента
        print(f"[DEBUG] Получаем клиента с ID={client_id}")
        client = models.Клиенты.get_by_id(client_id)

        if not client:
            print(f"[DEBUG] Клиент {client_id} не найден")
            flash('Клиент не найден!', 'danger')
            return redirect(url_for('clients_list'))

        print(f"[DEBUG] Клиент найден: {client.get('Фамилия')} {client.get('Имя')}")

        if request.method == 'POST':
            print(f"[DEBUG] POST запрос на редактирование клиента {client_id}")
            # Получаем данные из формы
            last_name = request.form.get('last_name', '').strip()
            first_name = request.form.get('first_name', '').strip()
            middle_name = request.form.get('middle_name', '').strip()
            email = request.form.get('email', '').strip()

            # Получаем телефон из полного форматированного поля
            phone = request.form.get('fullPhone', '').strip()
            if not phone:  # Если fullPhone пустой, используем обычное поле
                phone = request.form.get('phone', '').strip()

            phone_type = request.form.get('phone_type', '1')
            status = request.form.get('status', 'новый')
            discount = request.form.get('discount', '0')
            notes = request.form.get('notes', '').strip()
            allergies = request.form.get('allergies', '').strip()

            # Валидация
            errors = []
            if not last_name:
                errors.append('Фамилия обязательна для заполнения')
            if not first_name:
                errors.append('Имя обязательно для заполнения')
            if not email:
                errors.append('Email обязателен для заполнения')
            elif not re.match(r'^[^\s@]+@[^\s@]+\.[^\s@]+$', email):
                errors.append('Некорректный формат email')

            # Проверка email на уникальность (кроме текущего клиента)
            existing_user = models.ФизическиеЛица.get_by_email(email)
            if existing_user and existing_user['КодФизическогоЛица'] != client['КодФизическогоЛица']:
                errors.append('Пользователь с таким email уже существует')

            if not phone:
                errors.append('Телефон обязателен для заполнения')

            # Валидация скидки
            try:
                discount_float = float(discount)
                if discount_float < 0 or discount_float > 100:
                    errors.append('Скидка должна быть в диапазоне от 0 до 100%')
            except ValueError:
                errors.append('Скидка должна быть числом')

            if errors:
                for error in errors:
                    flash(error, 'danger')
                return redirect(url_for('edit_client', client_id=client_id))

            try:
                # Обновляем данные клиента
                success = models.Клиенты.update(
                    client_id=client_id,
                    last_name=last_name,
                    first_name=first_name,
                    middle_name=middle_name,
                    email=email,
                    phone=phone,
                    phone_type=phone_type,
                    client_status=status,
                    discount=discount,
                    notes=notes,
                    allergies=allergies
                )

                if success:
                    print(f"[DEBUG] Обновление успешно завершено")
                    flash('Данные клиента успешно обновлены!', 'success')
                    return redirect(url_for('clients_list'))
                else:
                    flash('Ошибка при обновлении данных клиента', 'danger')

            except Exception as e:
                print(f"[DEBUG] Ошибка при обновлении: {str(e)}")
                import traceback
                traceback.print_exc()
                flash(f'Ошибка при обновлении данных: {str(e)}', 'danger')

        # GET запрос - показываем форму

        # Получаем типы телефонов
        connection = models.get_db()
        cursor = connection.cursor(dictionary=True)
        cursor.execute("SELECT * FROM ТипыТелефонов ORDER BY КодТипаТелефона")
        phone_types = cursor.fetchall()
        cursor.close()

        return render_template('edit_client.html',
                               client=client,
                               phone_types=phone_types)

    except Exception as e:
        print(f"[DEBUG] Общая ошибка: {str(e)}")
        import traceback
        traceback.print_exc()
        flash(f'Ошибка: {str(e)}', 'danger')
        return redirect(url_for('clients_list'))

# Также добавьте кнопку редактирования в список клиентов (templates/clients.html)
@app.route('/booking/<int:booking_id>/details')
@login_required
def get_booking_details(booking_id):
    """Получение деталей записи для модального окна"""
    try:
        # Используем исправленный метод получения данных с добавлением Email
        query = """
            SELECT 
                з.*,
                кл.ПроцентСкидки,
                фк.Фамилия as Клиент_Фамилия,
                фк.Имя as Клиент_Имя,
                фк.Отчество as Клиент_Отчество,
                фк.Email as Клиент_Email,
                фс.Фамилия as Сотрудник_Фамилия,
                фс.Имя as Сотрудник_Имя,
                фс.Отчество as Сотрудник_Отчество,
                фс.Email as Сотрудник_Email,
                у.НазваниеУслуги,
                у.БазоваяСтоимость,
                у.ДлительностьМинут,
                тк.НомерТелефона as ТелефонКлиента,
                тс.НомерТелефона as ТелефонСотрудника
            FROM Записи з
            JOIN Клиенты кл ON з.КодКлиента = кл.КодКлиента
            JOIN ФизическиеЛица фк ON кл.КодФизическогоЛица = фк.КодФизическогоЛица
            JOIN Сотрудники с ON з.КодСотрудника = с.КодСотрудника
            JOIN ФизическиеЛица фс ON с.КодФизическогоЛица = фс.КодФизическогоЛица
            JOIN Услуги у ON з.КодУслуги = у.КодУслуги
            LEFT JOIN Телефоны тк ON фк.КодФизическогоЛица = тк.КодФизическогоЛица AND тк.Основной = TRUE
            LEFT JOIN Телефоны тс ON фс.КодФизическогоЛица = тс.КодФизическогоЛица AND тс.Основной = TRUE
            WHERE з.КодЗаписи = %s
        """

        connection = models.get_db()
        cursor = connection.cursor(dictionary=True)
        cursor.execute(query, (booking_id,))
        booking = cursor.fetchone()
        cursor.close()

        print(f"[DEBUG] Запрос записи {booking_id} - найдено: {booking is not None}")

        if not booking:
            return jsonify({'success': False, 'error': 'Запись не найдена'})

        # Проверяем права доступа
        user_role = models.get_user_role(session['user_id'])

        # Админ может смотреть любые записи
        if not user_role['is_admin']:
            if user_role['is_employee']:
                # Сотрудник может смотреть только свои записи
                employee = models.Сотрудники.get_by_person_id(session['user_id'])
                if not employee or booking['КодСотрудника'] != employee['КодСотрудника']:
                    return jsonify({'success': False, 'error': 'Нет доступа к этой записи'})
            elif user_role['is_client']:
                # Клиент может смотреть только свои записи
                client = models.Клиенты.get_by_person_id(session['user_id'])
                if not client or booking['КодКлиента'] != client['КодКлиента']:
                    return jsonify({'success': False, 'error': 'Нет доступа к этой записи'})
            else:
                return jsonify({'success': False, 'error': 'Нет доступа'})

        # Функция для преобразования объектов в JSON-сериализуемые
        def convert_for_json(obj):
            if obj is None:
                return None
            elif isinstance(obj, (datetime, date)):
                return obj.isoformat()
            elif isinstance(obj, timedelta):
                # Для timedelta возвращаем строку в формате HH:MM
                total_seconds = int(obj.total_seconds())
                hours = total_seconds // 3600
                minutes = (total_seconds % 3600) // 60
                return f"{hours:02d}:{minutes:02d}"
            elif isinstance(obj, decimal.Decimal):
                return float(obj)
            elif isinstance(obj, bytes):
                try:
                    return obj.decode('utf-8', errors='ignore')
                except:
                    return str(obj)
            else:
                return obj

        # Преобразуем все поля записи
        booking_serializable = {}
        for key, value in booking.items():
            booking_serializable[key] = convert_for_json(value)

            # Дополнительное форматирование для отображения
            if key == 'ДатаЗаписи' and booking_serializable[key]:
                try:
                    if isinstance(value, (datetime, date)):
                        booking_serializable['ДатаЗаписи_формат'] = value.strftime('%d.%m.%Y')
                    else:
                        # Пытаемся распарсить строку
                        dt = datetime.strptime(str(value), '%Y-%m-%d')
                        booking_serializable['ДатаЗаписи_формат'] = dt.strftime('%d.%m.%Y')
                except:
                    booking_serializable['ДатаЗаписи_формат'] = str(value)

            elif key == 'ВремяНачала' and booking_serializable[key]:
                try:
                    if isinstance(value, (datetime, timedelta)):
                        booking_serializable['ВремяНачала_формат'] = format_time(value)
                    else:
                        booking_serializable['ВремяНачала_формат'] = str(value)
                except:
                    booking_serializable['ВремяНачала_формат'] = str(value)

        # Для отладки - проверяем, что поля Email существуют
        print(f"[DEBUG] Проверка полей Email:")
        print(f"  Клиент Email в данных: {'Клиент_Email' in booking_serializable}")
        print(f"  Сотрудник Email в данных: {'Сотрудник_Email' in booking_serializable}")
        print(f"  Клиент Email значение: {booking_serializable.get('Клиент_Email', 'НЕТ')}")
        print(f"  Сотрудник Email значение: {booking_serializable.get('Сотрудник_Email', 'НЕТ')}")

        return jsonify({
            'success': True,
            'booking': booking_serializable
        })

    except Exception as e:
        print(f"Ошибка получения деталей записи: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({'success': False, 'error': str(e)}), 500
# Удаление клиента
@app.route('/admin/client/<int:id>/delete', methods=['POST'])
@login_required
@admin_required
def delete_client(id):
    try:
        connection = models.get_db()
        cursor = connection.cursor()

        # Получаем ID физического лица перед удалением клиента
        cursor.execute("SELECT КодФизическогоЛица FROM Клиенты WHERE КодКлиента = %s", (id,))
        result = cursor.fetchone()

        if result:
            person_id = result[0]

            # Удаляем клиента
            cursor.execute("DELETE FROM Клиенты WHERE КодКлиента = %s", (id,))

            # Также удаляем физическое лицо и связанные телефоны
            cursor.execute("DELETE FROM Телефоны WHERE КодФизическогоЛица = %s", (person_id,))
            cursor.execute("DELETE FROM ФизическиеЛица WHERE КодФизическогоЛица = %s", (person_id,))

            connection.commit()
            cursor.close()

            flash('Клиент успешно удален', 'success')
        else:
            flash('Клиент не найден', 'danger')

    except Exception as e:
        flash(f'Ошибка при удалении клиента: {str(e)}', 'danger')

    return redirect(url_for('clients_list'))


# Добавление графика работы
# Добавление графика работы
@app.route('/admin/create_schedule', methods=['GET', 'POST'])
@login_required
@admin_required
def create_schedule():
    if request.method == 'POST':
        try:
            employee_id = request.form.get('employee_id')
            schedule_type = request.form.get('schedule_type', 'single')
            start_time = request.form.get('start_time')
            end_time = request.form.get('end_time')
            is_available = request.form.get('is_available') == 'on'
            max_bookings = request.form.get('max_bookings', 8)
            notes = request.form.get('notes')

            # Проверяем обязательные поля
            if not all([employee_id, start_time, end_time]):
                flash('Пожалуйста, заполните все обязательные поля', 'danger')
                return redirect(url_for('create_schedule'))

            # Проверяем корректность времени
            if start_time >= end_time:
                flash('Время начала должно быть раньше времени окончания', 'danger')
                return redirect(url_for('create_schedule'))

            connection = models.get_db()
            cursor = connection.cursor()

            # Получаем структуру таблицы
            cursor.execute("DESCRIBE ГрафикСотрудников")
            columns = [col[0] for col in cursor.fetchall()]

            # Определяем правильные имена полей
            date_field = 'РабочаяДата' if 'РабочаяДата' in columns else 'Дата' if 'Дата' in columns else 'work_date'
            available_field = 'Доступен' if 'Доступен' in columns else 'is_available'
            max_field = 'МаксЗаписей' if 'МаксЗаписей' in columns else 'max_bookings'

            # Создаем список дат в зависимости от типа графика
            dates_to_create = []

            if schedule_type == 'single':
                # Один день
                work_date = request.form.get('work_date')
                if not work_date:
                    flash('Пожалуйста, выберите дату', 'danger')
                    return redirect(url_for('create_schedule'))
                dates_to_create.append(work_date)

            elif schedule_type == 'multiple':
                # Несколько дней
                start_date = request.form.get('start_date')
                end_date = request.form.get('end_date')

                if not start_date or not end_date:
                    flash('Пожалуйста, выберите диапазон дат', 'danger')
                    return redirect(url_for('create_schedule'))

                # Преобразуем в datetime и создаем список дат
                from datetime import datetime, timedelta
                start_dt = datetime.strptime(start_date, '%Y-%m-%d')
                end_dt = datetime.strptime(end_date, '%Y-%m-%d')

                if start_dt > end_dt:
                    flash('Дата начала должна быть раньше даты окончания', 'danger')
                    return redirect(url_for('create_schedule'))

                current_dt = start_dt
                while current_dt <= end_dt:
                    dates_to_create.append(current_dt.strftime('%Y-%m-%d'))
                    current_dt += timedelta(days=1)

            elif schedule_type == 'weekly':
                # Еженедельный график
                start_date = request.form.get('work_date')
                if not start_date:
                    start_date = request.form.get('work_date', datetime.now().strftime('%Y-%m-%d'))

                week_days = request.form.getlist('week_days')
                weeks_count = int(request.form.get('weeks_count', 1))

                if not week_days:
                    flash('Пожалуйста, выберите дни недели', 'danger')
                    return redirect(url_for('create_schedule'))

                # Создаем даты для каждой недели
                from datetime import datetime, timedelta
                start_dt = datetime.strptime(start_date, '%Y-%m-%d')

                for week in range(weeks_count):
                    for day_index in week_days:
                        day_index = int(day_index)
                        # Вычисляем дату для конкретного дня недели
                        days_to_add = day_index - start_dt.weekday()
                        if days_to_add < 0:
                            days_to_add += 7
                        days_to_add += week * 7

                        target_date = start_dt + timedelta(days=days_to_add)
                        dates_to_create.append(target_date.strftime('%Y-%m-%d'))

            # Создаем графики для каждой даты
            created_count = 0
            for work_date in dates_to_create:
                try:
                    # Базовые поля
                    fields = [f'КодСотрудника', date_field, 'ВремяНачала', 'ВремяОкончания', available_field, max_field]
                    values = [employee_id, work_date, start_time, end_time, is_available, max_bookings]
                    placeholders = ['%s'] * len(fields)

                    # Добавляем примечания если есть
                    if 'Примечания' in columns and notes:
                        fields.append('Примечания')
                        values.append(notes)
                        placeholders.append('%s')

                    query = f"INSERT INTO ГрафикСотрудников ({', '.join(fields)}) VALUES ({', '.join(placeholders)})"

                    cursor.execute(query, values)
                    created_count += 1

                except Exception as e:
                    print(f"❌ Ошибка при создании графика на {work_date}: {e}")
                    # Продолжаем с другими датами

            connection.commit()
            cursor.close()

            flash(f'Успешно создано {created_count} график(ов) работы!', 'success')
            return redirect(url_for('admin'))

        except Exception as e:
            print(f"❌ Общая ошибка: {e}")
            flash(f'Ошибка при создании графика: {str(e)}', 'danger')
            return redirect(url_for('create_schedule'))

    # GET запрос
    from datetime import datetime, timedelta
    employees = models.Сотрудники.get_active()

    # Дни недели для шаблона
    days_of_week = ['Понедельник', 'Вторник', 'Среда', 'Четверг', 'Пятница', 'Суббота', 'Воскресенье']

    return render_template('create_schedule.html',
                           employees=employees,
                           today=datetime.now(),
                           days_of_week=days_of_week,
                           timedelta=timedelta)


@app.route('/statistics')
@admin_required
def statistics():
    # Получаем параметры фильтрации
    start_date_str = request.args.get('start_date', datetime.now().strftime('%Y-%m-%d'))
    end_date_str = request.args.get('end_date', datetime.now().strftime('%Y-%m-%d'))
    period = request.args.get('period', 'today')

    # Преобразуем строки в даты
    try:
        start_date_obj = datetime.strptime(start_date_str, '%Y-%m-%d')
        end_date_obj = datetime.strptime(end_date_str, '%Y-%m-%d')
    except ValueError:
        # Если даты некорректные, используем сегодняшнюю дату
        start_date_obj = datetime.now()
        end_date_obj = datetime.now()
        start_date_str = start_date_obj.strftime('%Y-%m-%d')
        end_date_str = end_date_obj.strftime('%Y-%m-%d')

    try:
        # Основная статистика
        stats = get_basic_stats(start_date_obj, end_date_obj)

        # Топ мастеров
        top_masters = get_top_masters(start_date_obj, end_date_obj)

        # Топ услуг
        top_services = get_top_services(start_date_obj, end_date_obj)

        # Ежедневная статистика
        daily_stats = get_daily_stats(start_date_obj, end_date_obj)

        # Последние записи
        recent_bookings = get_recent_bookings(start_date_obj, end_date_obj, limit=5)

        return render_template('statistics.html',
                               stats=stats,
                               top_masters=top_masters,
                               top_services=top_services,
                               daily_stats=daily_stats,
                               recent_bookings=recent_bookings,
                               period=period,
                               default_start_date=start_date_str,
                               default_end_date=end_date_str)

    except Exception as e:
        print(f"Error in statistics route: {e}")
        import traceback
        traceback.print_exc()

        # Возвращаем пустой шаблон в случае ошибки
        return render_template('statistics.html',
                               stats={
                                   'total_bookings': 0,
                                   'pending_bookings': 0,
                                   'confirmed_bookings': 0,
                                   'completed_bookings': 0,
                                   'cancelled_bookings': 0,
                                   'revenue': 0,
                                   'avg_check': 0,
                                   'new_clients': 0
                               },
                               top_masters=[],
                               top_services=[],
                               daily_stats={
                                   'labels': [],
                                   'bookings': [],
                                   'revenue_data': [],
                                   'total': 0,
                                   'revenue': 0
                               },
                               recent_bookings=[],
                               period=period,
                               default_start_date=start_date_str,
                               default_end_date=end_date_str)

def get_basic_stats(start_date, end_date):
    """Получить основную статистику за период"""
    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        # Основная статистика записей
        query = """
        SELECT 
            COUNT(*) as total_bookings,
            SUM(CASE WHEN Статус = 'ожидание' THEN 1 ELSE 0 END) as pending_bookings,
            SUM(CASE WHEN Статус = 'подтверждено' THEN 1 ELSE 0 END) as confirmed_bookings,
            SUM(CASE WHEN Статус = 'выполнено' THEN 1 ELSE 0 END) as completed_bookings,
            SUM(CASE WHEN Статус = 'отменено' THEN 1 ELSE 0 END) as cancelled_bookings,
            COALESCE(SUM(ИтоговаяСтоимость), 0) as revenue,
            COALESCE(AVG(ИтоговаяСтоимость), 0) as avg_check
        FROM Записи
        WHERE ДатаЗаписи BETWEEN %s AND %s
        """

        cursor.execute(query, (start_date, end_date))
        stats = cursor.fetchone()

        if not stats:
            stats = {
                'total_bookings': 0,
                'pending_bookings': 0,
                'confirmed_bookings': 0,
                'completed_bookings': 0,
                'cancelled_bookings': 0,
                'revenue': 0,
                'avg_check': 0
            }

        # Новые клиенты
        cursor.execute("""
            SELECT COUNT(*) as new_clients 
            FROM Клиенты 
            WHERE ДатаРегистрации BETWEEN %s AND %s
        """, (start_date, end_date))
        new_clients_result = cursor.fetchone()

        stats['new_clients'] = new_clients_result['new_clients'] if new_clients_result else 0

        cursor.close()
        return stats

    except Exception as e:
        print(f"Error in get_basic_stats: {e}")
        return {
            'total_bookings': 0,
            'pending_bookings': 0,
            'confirmed_bookings': 0,
            'completed_bookings': 0,
            'cancelled_bookings': 0,
            'revenue': 0,
            'avg_check': 0,
            'new_clients': 0
        }


def get_top_services(start_date, end_date, limit=5):
    """Получить топ услуг за период"""
    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        query = """
        SELECT 
            u.КодУслуги,
            u.НазваниеУслуги,
            COALESCE(c.НазваниеКатегории, 'Без категории') as Категория,
            COUNT(z.КодЗаписи) as bookings_count,
            COALESCE(SUM(z.ИтоговаяСтоимость), 0) as total_revenue,
            COALESCE(AVG(z.ИтоговаяСтоимость), 0) as avg_price
        FROM Записи z
        JOIN Услуги u ON z.КодУслуги = u.КодУслуги
        LEFT JOIN КатегорииУслуг c ON u.КодКатегории = c.КодКатегории
        WHERE z.ДатаЗаписи BETWEEN %s AND %s
        GROUP BY u.КодУслуги, u.НазваниеУслуги, c.НазваниеКатегории
        ORDER BY bookings_count DESC
        LIMIT %s
        """

        cursor.execute(query, (start_date, end_date, limit))
        results = cursor.fetchall()
        cursor.close()

        return results

    except Exception as e:
        print(f"Error in get_top_services: {e}")
        return []


@app.route('/debug/schedule_structure')
def debug_schedule_structure():
    connection = models.get_db()
    cursor = connection.cursor(dictionary=True)
    cursor.execute("DESCRIBE ГрафикСотрудников")
    columns = cursor.fetchall()

    result = "<h1>Структура таблицы ГрафикСотрудников</h1>"
    result += "<table border='1'><tr><th>Field</th><th>Type</th><th>Null</th><th>Key</th><th>Default</th><th>Extra</th></tr>"
    for col in columns:
        result += f"<tr><td>{col['Field']}</td><td>{col['Type']}</td><td>{col['Null']}</td><td>{col['Key']}</td><td>{col.get('Default', '')}</td><td>{col.get('Extra', '')}</td></tr>"
    result += "</table>"

    cursor.close()
    return result
# Добавление должности
@app.route('/admin/create_position', methods=['GET', 'POST'])
@login_required
@admin_required
def create_position():
    print(f"🔍 [create_position] Метод запроса: {request.method}")

    if request.method == 'POST':
        print(f"📋 [create_position] Полученные данные формы: {dict(request.form)}")

        try:
            position_name = request.form.get('name', '').strip()
            salary_range = request.form.get('salary_range', '').strip()
            description = request.form.get('description', '').strip()

            print(f"🔍 [create_position] Извлеченные данные:")
            print(f"   position_name: '{position_name}'")
            print(f"   salary_range: '{salary_range}'")
            print(f"   description: '{description}'")

            # Проверяем обязательные поля
            if not position_name:
                flash('Название должности обязательно', 'danger')
                return redirect(url_for('create_position'))

            if not salary_range:
                flash('Диапазон зарплаты обязателен', 'danger')
                return redirect(url_for('create_position'))

            # Проверяем существование должности
            connection = models.get_db()
            cursor = connection.cursor(dictionary=True)
            cursor.execute("SELECT * FROM Должности WHERE НазваниеДолжности = %s", (position_name,))
            existing = cursor.fetchone()

            if existing:
                flash(f'Должность "{position_name}" уже существует', 'warning')
                cursor.close()
                return redirect(url_for('create_position'))

            # Создаем должность
            cursor.execute("""
                INSERT INTO Должности (НазваниеДолжности, ДиапазонЗарплаты, Описание)
                VALUES (%s, %s, %s)
            """, (position_name, salary_range, description))

            position_id = cursor.lastrowid
            connection.commit()
            cursor.close()

            flash(f'✅ Должность "{position_name}" успешно добавлена!', 'success')
            return redirect(url_for('admin'))

        except Exception as e:
            print(f"❌ [create_position] Ошибка: {e}")
            import traceback
            traceback.print_exc()
            flash(f'Ошибка при создании должности: {str(e)}', 'danger')
            return redirect(url_for('create_position'))

    # GET запрос
    print("🔍 [create_position] GET запрос, отображаем форму")
    return render_template('create_position.html')


# Отладочная функция для проверки структуры таблицы Должности
@app.route('/debug/positions')
def debug_positions():
    connection = models.get_db()
    cursor = connection.cursor(dictionary=True)
    cursor.execute("DESCRIBE Должности")
    columns = cursor.fetchall()
    cursor.close()

    result = []
    for col in columns:
        result.append(f"{col['Field']} - {col['Type']}")

    return "<br>".join(result)
# Список услуг
@app.route('/services')
def services():
    categories = models.КатегорииУслуг.get_all()
    services_list = models.Услуги.get_all()
    return render_template('services.html', categories=categories, services=services_list)


# API для получения доступных времен
@app.route('/api/available_times')
def available_times():
    employee_id = request.args.get('employee_id')
    service_id = request.args.get('service_id')
    booking_date = request.args.get('booking_date')

    if not all([employee_id, service_id, booking_date]):
        return jsonify({'error': 'Не все параметры указаны'}), 400

    try:
        times = models.get_available_times(employee_id, service_id, booking_date)
        return jsonify({'available_times': times})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


# Тестовый маршрут для проверки обновления статуса
@app.route('/test_update_status/<int:booking_id>')
@login_required
@admin_required
def test_update_status(booking_id):
    """Тестовый маршрут для проверки обновления статуса"""
    try:
        # Проверяем существование записи
        booking = models.Записи.get_by_id(booking_id)

        if not booking:
            return f"❌ Запись {booking_id} не найдена"

        # Пробуем обновить статус
        new_status = 'подтверждено' if booking['Статус'] != 'подтверждено' else 'выполнено'

        print(f"🔄 Тестирую обновление статуса записи {booking_id} на '{new_status}'")

        success = models.Записи.update_status(booking_id, new_status)

        if success:
            # Обновляем данные записи
            booking = models.Записи.get_by_id(booking_id)
            return f"""
            ✅ Статус успешно обновлен!<br>
            ID записи: {booking_id}<br>
            Новый статус: {booking['Статус']}<br>
            Клиент: {booking.get('ФамилияКлиента', 'N/A')} {booking.get('ИмяКлиента', 'N/A')}<br>
            Услуга: {booking.get('НазваниеУслуги', 'N/A')}<br>
            Дата: {booking.get('ДатаЗаписи', 'N/A')}
            """
        else:
            return f"❌ Ошибка при обновлении статуса записи {booking_id}"

    except Exception as e:
        return f"❌ Исключение: {str(e)}"



# Создание тестовых пользователей
@app.route('/create_test_users', methods=['GET', 'POST'])
def create_test_users():
    if request.method == 'GET':
        return '''
        <html>
        <head><title>Создание тестовых данных</title></head>
        <body>
            <h1>Создание тестовых пользователей</h1>
            <form method="POST">
                <p>Будут созданы тестовые пользователи (админ, сотрудники, клиенты)</p>
                <button type="submit">Создать тестовые данные</button>
            </form>
        </body>
        </html>
        '''

    try:
        from werkzeug.security import generate_password_hash

        connection = models.get_db()
        cursor = connection.cursor(dictionary=True)

        # Создаем тестовых пользователей
        test_users = [
            # Администратор
            ('Администратор', 'Системы', '', 'admin@salon.ru', 'admin123'),
            # Сотрудники
            ('Иванова', 'Анна', 'Сергеевна', 'ivanova@salon.ru', 'password123'),
            ('Козлов', 'Алексей', 'Иванович', 'kozlov@salon.ru', 'password123'),
            ('Морозова', 'Елена', 'Петровна', 'morozova@salon.ru', 'password123'),
            # Клиенты
            ('Кузнецова', 'Мария', 'Алексеевна', 'kuznetsova@client.ru', 'client123'),
            ('Петров', 'Сергей', 'Викторович', 'petrov@client.ru', 'client123'),
            ('Сидорова', 'Ольга', 'Дмитриевна', 'sidorova@client.ru', 'client123'),
        ]

        # Получаем первую должность и уровень
        cursor.execute("SELECT КодДолжности FROM Должности LIMIT 1")
        position = cursor.fetchone()
        position_id = position['КодДолжности'] if position else 1

        cursor.execute("SELECT КодУровня FROM УровниСотрудников LIMIT 1")
        level = cursor.fetchone()
        level_id = level['КодУровня'] if level else 1

        for i, (last_name, first_name, middle_name, email, password) in enumerate(test_users):
            # Проверяем, существует ли пользователь
            cursor.execute("SELECT * FROM ФизическиеЛица WHERE Email = %s", (email,))
            if cursor.fetchone():
                continue

            # Создаем физическое лицо
            hashed_password = generate_password_hash(password)
            cursor.execute("""
                INSERT INTO ФизическиеЛица (Фамилия, Имя, Отчество, Email, Пароль)
                VALUES (%s, %s, %s, %s, %s)
            """, (last_name, first_name, middle_name, email, hashed_password))
            person_id = cursor.lastrowid

            # Создаем сотрудника или клиента
            if i == 0:  # Администратор
                cursor.execute("""
                    INSERT INTO Сотрудники (КодФизическогоЛица, КодДолжности, КодУровня, 
                                           СтатусСотрудника, ДатаПриема, Специализация)
                    VALUES (%s, %s, %s, 'активен', CURDATE(), 'Администратор')
                """, (person_id, position_id, level_id))
            elif i < 4:  # Сотрудники (кроме администратора)
                cursor.execute("""
                    INSERT INTO Сотрудники (КодФизическогоЛица, КодДолжности, КодУровня, 
                                           СтатусСотрудника, ДатаПриема, Специализация)
                    VALUES (%s, %s, %s, 'активен', CURDATE(), 'Мастер')
                """, (person_id, position_id, level_id))
            else:  # Клиенты
                cursor.execute("""
                    INSERT INTO Клиенты (КодФизическогоЛица, СтатусКлиента, ДатаРегистрации, ПроцентСкидки)
                    VALUES (%s, 'новый', CURDATE(), 0)
                """, (person_id,))

            # Добавляем телефон
            phone = f"+7 (999) {111 + i}{111 + i}-{111 + i}{111 + i}"
            cursor.execute("""
                INSERT INTO Телефоны (НомерТелефона, КодФизическогоЛица, КодТипаТелефона, Основной)
                VALUES (%s, %s, 1, TRUE)
            """, (phone, person_id))

        connection.commit()
        cursor.close()

        return '''
        <h1>Тестовые пользователи созданы!</h1>
        <p>Созданы следующие пользователи:</p>
        <ul>
            <li>Администратор: admin@salon.ru / admin123</li>
            <li>Сотрудники: ivanova@salon.ru, kozlov@salon.ru, morozova@salon.ru / password123</li>
            <li>Клиенты: kuznetsova@client.ru, petrov@client.ru, sidorova@client.ru / client123</li>
        </ul>
        <p><a href="/">Вернуться на главную</a></p>
        '''
    except Exception as e:
        return f'<h1>Ошибка</h1><p>{str(e)}</p>'


# Тестовый маршрут для проверки пользователей
@app.route('/test_users')
def test_users():
    users = models.ФизическиеЛица.get_all()
    result = []
    for user in users:
        result.append({
            'id': user['КодФизическогоЛица'],
            'name': f"{user['Фамилия']} {user['Имя']}",
            'email': user['Email'],
            'password_hash': user['Пароль'][:50] + '...'
        })
    return jsonify(result)


@app.route('/booking/<int:booking_id>/cancel_by_client', methods=['POST'])
@login_required
def cancel_booking_by_client(booking_id):
    """Отмена записи клиентом"""
    try:
        user_id = session['user_id']
        user_role = models.get_user_role(user_id)

        # Проверяем, что пользователь - клиент
        if not user_role['is_client']:
            return jsonify({'success': False, 'error': 'Доступ только для клиентов'}), 403

        # Получаем клиента
        client = models.Клиенты.get_by_person_id(user_id)
        if not client:
            return jsonify({'success': False, 'error': 'Клиент не найден'}), 404

        # Проверяем существование записи
        booking = models.Записи.get_by_id(booking_id)
        if not booking:
            return jsonify({'success': False, 'error': 'Запись не найдена'}), 404

        # Проверяем, что запись принадлежит этому клиенту
        if booking['КодКлиента'] != client['КодКлиента']:
            return jsonify({'success': False, 'error': 'Вы не можете отменить чужую запись'}), 403

        # Проверяем статус - можно отменять только ожидающие или подтвержденные записи
        if booking['Статус'] not in ['ожидание', 'подтверждено']:
            return jsonify({
                'success': False,
                'error': f'Нельзя отменить запись со статусом "{booking["Статус"]}"'
            }), 400

        # Проверяем, что запись не в прошлом
        if booking['ДатаЗаписи']:
            booking_date = booking['ДатаЗаписи']
            if isinstance(booking_date, str):
                try:
                    booking_date = datetime.strptime(booking_date.split(' ')[0], '%Y-%m-%d').date()
                except:
                    booking_date = datetime.strptime(booking_date, '%Y-%m-%d').date()
            elif hasattr(booking_date, 'date'):
                booking_date = booking_date.date()

            today = date.today()
            if booking_date < today:
                return jsonify({'success': False, 'error': 'Нельзя отменить прошедшую запись'}), 400

        # Обновляем статус на "отменено"
        success = models.Записи.update_status(booking_id, 'отменено')

        if success:
            return jsonify({
                'success': True,
                'message': 'Запись успешно отменена',
                'new_status': 'отменено'
            })
        else:
            return jsonify({'success': False, 'error': 'Ошибка обновления статуса в базе данных'})

    except Exception as e:
        print(f"❌ Ошибка при отмене записи клиентом: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({'success': False, 'error': f'Исключение: {str(e)}'}), 500
# Обработчик ошибок
@app.errorhandler(404)
def page_not_found(e):
    return render_template('404.html'), 404


from flask import send_file, make_response
import csv
from io import BytesIO
import json
from datetime import datetime


@app.route('/download_report/<format>')
@admin_required
def download_report(format):
    """Скачивание отчета в различных форматах"""
    start_date = request.args.get('start_date', datetime.now().strftime('%Y-%m-%d'))
    end_date = request.args.get('end_date', datetime.now().strftime('%Y-%m-%d'))

    try:
        start_date_obj = datetime.strptime(start_date, '%Y-%m-%d')
        end_date_obj = datetime.strptime(end_date, '%Y-%m-%d')
    except ValueError:
        start_date_obj = datetime.now()
        end_date_obj = datetime.now()
        start_date = start_date_obj.strftime('%Y-%m-%d')
        end_date = end_date_obj.strftime('%Y-%m-%d')

    # Получаем данные
    stats = get_basic_stats(start_date_obj, end_date_obj)
    top_masters = get_top_masters(start_date_obj, end_date_obj, limit=10)
    top_services = get_top_services(start_date_obj, end_date_obj, limit=10)

    if format == 'csv':
        # Создаем CSV отчет
        output = BytesIO()
        writer = csv.writer(output, delimiter=',', quotechar='"', quoting=csv.QUOTE_MINIMAL)

        # Заголовок
        writer.writerow(['Отчет по статистике салона красоты'])
        writer.writerow([f'Период: {start_date} - {end_date}'])
        writer.writerow([f'Дата формирования: {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}'])
        writer.writerow([])

        # Общая статистика
        writer.writerow(['ОБЩАЯ СТАТИСТИКА'])
        writer.writerow(['Показатель', 'Значение'])
        writer.writerow(['Всего записей', stats.get('total_bookings', 0)])
        writer.writerow(['Выручка', f"{stats.get('revenue', 0):.2f} руб."])
        writer.writerow(['Средний чек', f"{stats.get('avg_check', 0):.2f} руб."])
        writer.writerow(['Ожидание', stats.get('pending_bookings', 0)])
        writer.writerow(['Подтверждено', stats.get('confirmed_bookings', 0)])
        writer.writerow(['Выполнено', stats.get('completed_bookings', 0)])
        writer.writerow(['Отменено', stats.get('cancelled_bookings', 0)])
        writer.writerow(['Новых клиентов', stats.get('new_clients', 0)])
        writer.writerow([])

        # Топ мастеров
        writer.writerow(['ТОП МАСТЕРОВ'])
        writer.writerow(['№', 'Мастер', 'Должность', 'Количество записей', 'Выручка'])
        for i, master in enumerate(top_masters, 1):
            writer.writerow([
                i,
                f"{master.get('Сотрудник_Фамилия', '')} {master.get('Сотрудник_Имя', '')}",
                master.get('Должность', ''),
                master.get('bookings_count', 0),
                f"{master.get('total_revenue', 0):.2f} руб."
            ])
        writer.writerow([])

        # Топ услуг
        writer.writerow(['ТОП УСЛУГ'])
        writer.writerow(['№', 'Услуга', 'Категория', 'Количество', 'Выручка', 'Средняя цена'])
        for i, service in enumerate(top_services, 1):
            writer.writerow([
                i,
                service.get('НазваниеУслуги', ''),
                service.get('Категория', ''),
                service.get('bookings_count', 0),
                f"{service.get('total_revenue', 0):.2f} руб.",
                f"{service.get('avg_price', 0):.2f} руб."
            ])

        output.seek(0)

        response = make_response(output.getvalue())
        response.headers['Content-Type'] = 'text/csv; charset=utf-8'
        response.headers['Content-Disposition'] = f'attachment; filename=статистика_{start_date}_по_{end_date}.csv'

        return response

    elif format == 'excel':
        try:
            import pandas as pd

            # Создаем DataFrame с общей статистикой
            general_data = [
                ['Всего записей', stats.get('total_bookings', 0)],
                ['Выручка', stats.get('revenue', 0)],
                ['Средний чек', stats.get('avg_check', 0)],
                ['Ожидание', stats.get('pending_bookings', 0)],
                ['Подтверждено', stats.get('confirmed_bookings', 0)],
                ['Выполнено', stats.get('completed_bookings', 0)],
                ['Отменено', stats.get('cancelled_bookings', 0)],
                ['Новых клиентов', stats.get('new_clients', 0)]
            ]

            general_df = pd.DataFrame(general_data, columns=['Показатель', 'Значение'])

            # Создаем DataFrame с топом мастеров
            masters_data = []
            for i, master in enumerate(top_masters, 1):
                masters_data.append([
                    i,
                    f"{master.get('Сотрудник_Фамилия', '')} {master.get('Сотрудник_Имя', '')}",
                    master.get('Должность', ''),
                    master.get('bookings_count', 0),
                    master.get('total_revenue', 0)
                ])

            top_masters_df = pd.DataFrame(
                masters_data,
                columns=['№', 'Мастер', 'Должность', 'Количество записей', 'Выручка']
            )

            # Создаем DataFrame с топом услуг
            services_data = []
            for i, service in enumerate(top_services, 1):
                services_data.append([
                    i,
                    service.get('НазваниеУслуги', ''),
                    service.get('Категория', ''),
                    service.get('bookings_count', 0),
                    service.get('total_revenue', 0),
                    service.get('avg_price', 0)
                ])

            top_services_df = pd.DataFrame(
                services_data,
                columns=['№', 'Услуга', 'Категория', 'Количество', 'Выручка', 'Средняя цена']
            )

            # Создаем Excel файл с несколькими листами
            output = BytesIO()
            with pd.ExcelWriter(output, engine='openpyxl') as writer:
                general_df.to_excel(writer, sheet_name='Общая статистика', index=False)
                top_masters_df.to_excel(writer, sheet_name='Топ мастеров', index=False)
                top_services_df.to_excel(writer, sheet_name='Топ услуг', index=False)

            output.seek(0)

            response = make_response(output.getvalue())
            response.headers['Content-Type'] = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
            response.headers['Content-Disposition'] = f'attachment; filename=статистика_{start_date}_по_{end_date}.xlsx'

            return response

        except ImportError:
            flash('Для Excel отчетов требуется установить pandas и openpyxl. Установите: pip install pandas openpyxl',
                  'warning')
            return redirect(url_for('statistics', start_date=start_date, end_date=end_date))

    elif format == 'pdf':
        try:
            # Используем простой HTML отчет с возможностью печати
            html_content = f"""
            <!DOCTYPE html>
            <html lang="ru">
            <head>
                <meta charset="UTF-8">
                <meta name="viewport" content="width=device-width, initial-scale=1.0">
                <title>Статистика салона красоты</title>
                <style>
                    * {{ margin: 0; padding: 0; box-sizing: border-box; }}
                    body {{ font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif; line-height: 1.6; color: #333; background: #f5f5f5; padding: 20px; }}

                    .report-container {{ max-width: 1000px; margin: 0 auto; background: white; padding: 30px; border-radius: 10px; box-shadow: 0 0 20px rgba(0,0,0,0.1); }}

                    .header {{ text-align: center; margin-bottom: 30px; padding-bottom: 20px; border-bottom: 2px solid #4CAF50; }}
                    .header h1 {{ color: #2c3e50; font-size: 28px; margin-bottom: 10px; }}
                    .header .period {{ color: #7f8c8d; font-size: 16px; margin-bottom: 5px; }}
                    .header .date {{ color: #95a5a6; font-size: 14px; }}

                    .section {{ margin-bottom: 30px; }}
                    .section-title {{ color: #2c3e50; font-size: 20px; margin-bottom: 15px; padding-bottom: 10px; border-bottom: 1px solid #ecf0f1; }}

                    .stats-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 15px; margin-bottom: 20px; }}
                    .stat-card {{ background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); color: white; padding: 20px; border-radius: 8px; text-align: center; }}
                    .stat-card .value {{ font-size: 32px; font-weight: bold; margin-bottom: 5px; }}
                    .stat-card .label {{ font-size: 14px; opacity: 0.9; }}

                    .table-container {{ overflow-x: auto; }}
                    table {{ width: 100%; border-collapse: collapse; margin-top: 10px; }}
                    th {{ background-color: #4CAF50; color: white; padding: 12px; text-align: left; font-weight: 600; }}
                    td {{ padding: 10px; border-bottom: 1px solid #ddd; }}
                    tr:nth-child(even) {{ background-color: #f9f9f9; }}
                    tr:hover {{ background-color: #f5f5f5; }}

                    .status-stats {{ display: grid; grid-template-columns: repeat(2, 1fr); gap: 10px; }}
                    .status-item {{ display: flex; justify-content: space-between; padding: 10px; background: #f8f9fa; border-radius: 5px; }}

                    .footer {{ margin-top: 40px; text-align: center; color: #95a5a6; font-size: 12px; padding-top: 20px; border-top: 1px solid #ecf0f1; }}

                    @media print {{
                        body {{ background: white; padding: 0; }}
                        .report-container {{ box-shadow: none; padding: 0; }}
                        .no-print {{ display: none; }}
                    }}

                    .print-btn {{ 
                        display: block; 
                        width: 100%; 
                        max-width: 200px; 
                        margin: 20px auto; 
                        padding: 12px 20px; 
                        background: #4CAF50; 
                        color: white; 
                        border: none; 
                        border-radius: 5px; 
                        cursor: pointer; 
                        font-size: 16px; 
                        text-align: center;
                    }}
                    .print-btn:hover {{ background: #45a049; }}
                </style>
            </head>
            <body>
                <div class="report-container">
                    <div class="header">
                        <h1>Статистика салона красоты</h1>
                        <div class="period">Период: {start_date} - {end_date}</div>
                        <div class="date">Дата формирования: {datetime.now().strftime('%d.%m.%Y %H:%M')}</div>
                    </div>

                    <div class="section">
                        <h2 class="section-title">Общая статистика</h2>

                        <div class="stats-grid">
                            <div class="stat-card">
                                <div class="value">{stats.get('total_bookings', 0)}</div>
                                <div class="label">Всего записей</div>
                            </div>
                            <div class="stat-card" style="background: linear-gradient(135deg, #f093fb 0%, #f5576c 100%);">
                                <div class="value">{stats.get('revenue', 0):,.0f} руб.</div>
                                <div class="label">Выручка</div>
                            </div>
                            <div class="stat-card" style="background: linear-gradient(135deg, #4facfe 0%, #00f2fe 100%);">
                                <div class="value">{stats.get('avg_check', 0):,.0f} руб.</div>
                                <div class="label">Средний чек</div>
                            </div>
                            <div class="stat-card" style="background: linear-gradient(135deg, #43e97b 0%, #38f9d7 100%);">
                                <div class="value">{stats.get('new_clients', 0)}</div>
                                <div class="label">Новых клиентов</div>
                            </div>
                        </div>

                        <div class="status-stats">
                            <div class="status-item">
                                <span>Ожидание</span>
                                <strong>{stats.get('pending_bookings', 0)}</strong>
                            </div>
                            <div class="status-item">
                                <span>Подтверждено</span>
                                <strong>{stats.get('confirmed_bookings', 0)}</strong>
                            </div>
                            <div class="status-item">
                                <span>Выполнено</span>
                                <strong>{stats.get('completed_bookings', 0)}</strong>
                            </div>
                            <div class="status-item">
                                <span>Отменено</span>
                                <strong>{stats.get('cancelled_bookings', 0)}</strong>
                            </div>
                        </div>
                    </div>

                    <div class="section">
                        <h2 class="section-title">Топ мастеров</h2>
                        <div class="table-container">
                            <table>
                                <thead>
                                    <tr>
                                        <th>№</th>
                                        <th>Мастер</th>
                                        <th>Должность</th>
                                        <th>Количество записей</th>
                                        <th>Выручка</th>
                                    </tr>
                                </thead>
                                <tbody>
            """

            # Добавляем данные мастеров
            for i, master in enumerate(top_masters, 1):
                html_content += f"""
                                    <tr>
                                        <td>{i}</td>
                                        <td>{master.get('Сотрудник_Фамилия', '')} {master.get('Сотрудник_Имя', '')}</td>
                                        <td>{master.get('Должность', 'Мастер')}</td>
                                        <td>{master.get('bookings_count', 0)}</td>
                                        <td>{master.get('total_revenue', 0):,.0f} руб.</td>
                                    </tr>
                """

            html_content += """
                                </tbody>
                            </table>
                        </div>
                    </div>

                    <div class="section">
                        <h2 class="section-title">Топ услуг</h2>
                        <div class="table-container">
                            <table>
                                <thead>
                                    <tr>
                                        <th>№</th>
                                        <th>Услуга</th>
                                        <th>Категория</th>
                                        <th>Количество</th>
                                        <th>Выручка</th>
                                        <th>Средняя цена</th>
                                    </tr>
                                </thead>
                                <tbody>
            """

            # Добавляем данные услуг
            for i, service in enumerate(top_services, 1):
                html_content += f"""
                                    <tr>
                                        <td>{i}</td>
                                        <td>{service.get('НазваниеУслуги', '')}</td>
                                        <td>{service.get('Категория', 'Услуга')}</td>
                                        <td>{service.get('bookings_count', 0)}</td>
                                        <td>{service.get('total_revenue', 0):,.0f} руб.</td>
                                        <td>{service.get('avg_price', 0):,.0f} руб.</td>
                                    </tr>
                """

            html_content += """
                                </tbody>
                            </table>
                        </div>
                    </div>

                    <button class="print-btn no-print" onclick="window.print()">🖨️ Печать отчета</button>

                    <div class="footer">
                        <p>Отчет сгенерирован автоматически. © Салон красоты {datetime.now().year}</p>
                    </div>
                </div>

                <script>
                    // Автоматическая печать при открытии
                    window.onload = function() {{
                        setTimeout(function() {{
                            window.print();
                        }}, 1000);
                    }};

                    // После печати закрываем окно
                    window.onafterprint = function() {{
                        setTimeout(function() {{
                            window.close();
                        }}, 500);
                    }};
                </script>
            </body>
            </html>
            """

            # Отправляем HTML страницу
            response = make_response(html_content)
            response.headers['Content-Type'] = 'text/html; charset=utf-8'
            return response

        except Exception as e:
            print(f"Error generating PDF report: {e}")
            import traceback
            traceback.print_exc()

            # Если ошибка, возвращаем CSV как fallback
            flash('Ошибка генерации PDF отчета. Скачиваем CSV вместо PDF.', 'warning')
            return redirect(url_for('download_report', format='csv',
                                    start_date=start_date, end_date=end_date))

    else:
        flash('Неизвестный формат отчета', 'danger')
        return redirect(url_for('statistics'))

from flask import send_file
@app.errorhandler(500)
def internal_server_error(e):
    return render_template('500.html'), 500



if __name__ == '__main__':
    print("=" * 50)
    print("🚀 Запуск приложения записи в салон красоты")
    print("=" * 50)

    # Проверяем подключение к базе
    try:
        connection = models.get_db()
        print("✅ Подключение к базе данных успешно")

        # Проверяем есть ли пользователи
        cursor = connection.cursor(dictionary=True)
        cursor.execute("SELECT COUNT(*) as count FROM ФизическиеЛица")
        result = cursor.fetchone()
        print(f"👥 Пользователей в системе: {result['count']}")

        cursor.close()
    except Exception as e:
        print(f"❌ Ошибка подключения к базе: {e}")
        print("Проверьте настройки подключения в models.py")

    print("\n📋 Доступные логины из вашей базы:")
    print("-" * 40)

    users = models.ФизическиеЛица.get_all()
    for user in users[:5]:  # Показываем первые 5
        print(f"📧 {user['Email']} - {user['Фамилия']} {user['Имя']}")

    if len(users) > 5:
        print(f"... и еще {len(users) - 5} пользователей")

    print("\n🌐 Сервер запущен: http://localhost:5001")
    print("   Для входа используйте любой email из списка выше")
    print("   Пароль тот же, что был в базе (admin123, пароль123 и т.д.)")
    print("=" * 50)

    app.run(debug=True, host='0.0.0.0', port=5001)