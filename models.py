import hashlib
import secrets

import bcrypt
import mysql.connector
from flask import app
from mysql.connector import Error
from datetime import datetime, date, timedelta
from werkzeug.security import generate_password_hash, check_password_hash


class Database:
    _instance = None

    @classmethod
    def get_instance(cls):
        if cls._instance is None:
            cls._instance = Database()
        return cls._instance

    def __init__(self):
        self.connection = None
        self.connect()

    def connect(self):
        try:
            self.connection = mysql.connector.connect(
                host="127.0.0.1",
                user="root",
                password="nika1234",
                database="beauty_salon",
                port=3306,
                charset='utf8mb4'
            )
        except Error as e:
            print(f"❌ Ошибка подключения к базе данных: {e}")
            raise

    def get_connection(self):
        if not self.connection or not self.connection.is_connected():
            self.connect()
        return self.connection

    def close(self):
        if self.connection and self.connection.is_connected():
            self.connection.close()

    def query(self, sql, params=None, fetchone=False, fetchall=False, commit=False):
        """Универсальный метод для выполнения SQL запросов"""
        cursor = None
        try:
            connection = self.get_connection()
            cursor = connection.cursor(dictionary=True)

            # Логируем запрос (первые 100 символов для краткости)
            sql_preview = sql[:100] + "..." if len(sql) > 100 else sql
            print(f"🔍 [Database.query] SQL: {sql_preview}")
            print(f"🔍 [Database.query] Параметры: {params}")

            # Выполняем запрос
            cursor.execute(sql, params or ())

            if commit:
                connection.commit()
                result = cursor.lastrowid
            elif fetchone:
                result = cursor.fetchone()
            elif fetchall:
                result = cursor.fetchall()
            else:
                result = None

            cursor.close()
            return result

        except Exception as e:
            print(f"❌ [Database.query] Ошибка: {e}")
            if cursor:
                cursor.close()
            raise e

    def execute_query_safe(self, query, params=None):
        """
        Безопасное выполнение запроса с параметрами
        """
        try:
            cursor = self.conn.cursor(dictionary=True)
            if params:
                cursor.execute(query, params)
            else:
                cursor.execute(query)

            if query.strip().upper().startswith('SELECT'):
                result = cursor.fetchall()
            else:
                self.conn.commit()
                result = cursor.lastrowid

            cursor.close()
            return result
        except Exception as e:
            self.conn.rollback()
            print(f"❌ Ошибка выполнения запроса: {str(e)}")
            raise
# Создаем глобальный экземпляр базы данных
db = Database.get_instance()


def get_db():
    return db.get_connection()
def get_user_role_safe(user_id):
    """
    Безопасное получение роли пользователя
    """
    query = """
    SELECT 
        EXISTS(SELECT 1 FROM Клиенты WHERE КодФизическогоЛица = %s) as is_client,
        EXISTS(SELECT 1 FROM Сотрудники WHERE КодФизическогоЛица = %s) as is_employee,
        EXISTS(SELECT 1 FROM Сотрудники с 
               JOIN Должности д ON с.КодДолжности = д.КодДолжности 
               WHERE с.КодФизическогоЛица = %s 
               AND (д.НазваниеДолжности LIKE '%админ%' OR 
                    д.НазваниеДолжности LIKE '%руковод%' OR
                    д.НазваниеДолжности LIKE '%менеджер%')) as is_admin,
        COALESCE((SELECT КодКлиента FROM Клиенты WHERE КодФизическогоЛица = %s), NULL) as client_id,
        COALESCE((SELECT КодСотрудника FROM Сотрудники WHERE КодФизическогоЛица = %s), NULL) as employee_id
    """
    result = execute_query(query, (user_id, user_id, user_id, user_id, user_id), fetchone=True)
    return result if result else {
        'is_client': False,
        'is_employee': False,
        'is_admin': False,
        'client_id': None,
        'employee_id': None
    }

def execute_query(query, params=None, fetchone=False, fetchall=False, commit=False):
    """Выполнение SQL запроса с правильной обработкой соединений"""
    connection = None
    cursor = None
    result = None

    try:
        # Получаем соединение
        connection = get_db()
        if not connection:
            print(f"❌ Не удалось получить соединение с базой данных")
            return None if fetchone or not fetchall else []

        # Создаем курсор
        cursor = connection.cursor(dictionary=True, buffered=True)  # buffered=True важно!

        # Логирование для отладки
        print(f"🔍 SQL запрос: {query[:200]}...")
        print(f"🔍 Параметры: {params}")

        # Проверка на опасные конструкции
        if query and isinstance(query, str):
            dangerous_keywords = ['DROP ', 'DELETE FROM', 'TRUNCATE', '--', '/*', '*/', '; ', 'UNION ']
            upper_query = query.upper()
            for keyword in dangerous_keywords:
                if keyword in upper_query:
                    # Проверяем, что это не часть нормального запроса
                    if 'DROP TABLE' in upper_query or 'DELETE FROM' in upper_query:
                        print(f"⚠️  Предупреждение: В запросе обнаружено ключевое слово {keyword}")

        # Выполняем запрос
        if params:
            cursor.execute(query, params)
        else:
            cursor.execute(query)

        # Обработка результата
        if commit:
            connection.commit()
            result = cursor.lastrowid
            print(f"✅ Запрос выполнен, lastrowid: {result}")

        elif fetchone:
            result = cursor.fetchone()
            # Если есть еще не прочитанные результаты, читаем их
            try:
                while cursor.fetchone():
                    pass
            except:
                pass

        elif fetchall:
            result = cursor.fetchall()

        else:
            # Для запросов без результата (INSERT/UPDATE/DELETE без commit)
            result = cursor.rowcount

        # Для операций изменения данных, но без явного commit
        if not commit and query.strip().upper().startswith(('INSERT', 'UPDATE', 'DELETE')):
            connection.commit()

        return result

    except Error as e:
        print(f"❌ Ошибка выполнения запроса: {e}")
        print(f"   Запрос: {query[:200]}")
        print(f"   Параметры: {params}")

        if connection:
            try:
                connection.rollback()
            except:
                pass

        # Возвращаем соответствующий результат в зависимости от типа запроса
        if fetchone:
            return None
        elif fetchall:
            return []
        else:
            return None

    finally:
        # ВАЖНО: Закрываем курсор и соединение в правильном порядке
        if cursor:
            try:
                # Убедимся, что все результаты прочитаны
                try:
                    cursor.fetchall()
                except:
                    pass  # Игнорируем, если нет результатов

                cursor.close()
            except Exception as e:
                print(f"⚠️  Ошибка при закрытии курсора: {e}")

        # СОЕДИНЕНИЕ НЕ ЗАКРЫВАЕМ здесь - это делает get_db() в контексте Flask

        # Дополнительная проверка на не прочитанные результаты
        if connection and connection.unread_result:
            try:
                # Пытаемся очистить не прочитанные результаты
                cursor2 = connection.cursor()
                cursor2.fetchall()
                cursor2.close()
            except:
                pass
# Безопасные вспомогательные функции
def sanitize_string(value):
    """Очистка строки от опасных символов"""
    if value is None:
        return None
    if not isinstance(value, str):
        value = str(value)
    # Удаляем опасные символы
    dangerous_chars = [';', "'", '"', '--', '/*', '*/', '=', '<', '>']
    for char in dangerous_chars:
        value = value.replace(char, '')
    return value.strip()

def sanitize_int(value):
    """Преобразование в целое число"""
    try:
        return int(value)
    except (ValueError, TypeError):
        return 0

def sanitize_float(value):
    """Преобразование в число с плавающей точкой"""
    try:
        return float(value)
    except (ValueError, TypeError):
        return 0.0

def sanitize_bool(value):
    """Преобразование в булево значение"""
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.lower() in ['true', '1', 'yes', 'да', 'on']
    return bool(value)
# Модель ФизическиеЛица
class ФизическиеЛица:
    @staticmethod
    def create(last_name, first_name, middle_name, email, password):
        hashed_password = generate_password_hash(password)
        query = """
        INSERT INTO ФизическиеЛица (Фамилия, Имя, Отчество, Email, Пароль)
        VALUES (%s, %s, %s, %s, %s)
        """
        return execute_query(query, (last_name, first_name, middle_name, email, hashed_password), commit=True)

    # В класс ФизическиеЛица добавьте:
    # В классе ФизическиеЛица добавьте:
    @staticmethod
    def get_by_id(person_id):
        """Получить пользователя по ID"""
        try:
            connection = get_db()
            cursor = connection.cursor(dictionary=True)
            cursor.execute("SELECT * FROM ФизическиеЛица WHERE КодФизическогоЛица = %s", (person_id,))
            user = cursor.fetchone()
            cursor.close()
            return user
        except Exception as e:
            print(f"Error in get_by_id: {e}")
            return None

    # Функция для хэширования пароля (если нет)
    def hash_password_secure(password):
        """Безопасное хэширование пароля"""
        try:
            password_bytes = password.encode('utf-8')
            salt = bcrypt.gensalt()
            hashed = bcrypt.hashpw(password_bytes, salt)
            return hashed.decode('utf-8')
        except Exception:
            # Fallback: SHA256 с солью
            salt = secrets.token_hex(16)
            password_with_salt = (password + salt).encode('utf-8')
            return hashlib.sha256(password_with_salt).hexdigest() + ':' + salt

    @staticmethod
    def get_by_email_safe(email):
        """
        Безопасное получение пользователя по email
        """
        query = "SELECT * FROM ФизическиеЛица WHERE Email = %s"
        return execute_query(query, (email,), fetchone=True)

    @staticmethod
    def get_by_email(email):
        query = "SELECT * FROM ФизическиеЛица WHERE Email = %s"
        return execute_query(query, (email,), fetchone=True)

    @staticmethod
    def get_all():
        query = "SELECT * FROM ФизическиеЛица ORDER BY Фамилия, Имя"
        return execute_query(query, fetchall=True)


# Модель Клиенты
class Клиенты:
    @staticmethod
    def create(person_id, client_status='новый', discount=0):
        query = """
        INSERT INTO Клиенты (КодФизическогоЛица, СтатусКлиента, ДатаРегистрации, ПроцентСкидки)
        VALUES (%s, %s, CURDATE(), %s)
        """
        return execute_query(query, (person_id, client_status, discount), commit=True)

    @staticmethod
    def get_by_id(client_id):
        """Получить клиента по ID"""
        connection = get_db()
        cursor = connection.cursor(dictionary=True)

        query = """
            SELECT 
                к.*,
                ф.Фамилия,
                ф.Имя,
                ф.Отчество,
                ф.Email,
                т.НомерТелефона,
                т.КодТипаТелефона,
                ф.КодФизическогоЛица
            FROM Клиенты к
            JOIN ФизическиеЛица ф ON к.КодФизическогоЛица = ф.КодФизическогоЛица
            LEFT JOIN Телефоны т ON ф.КодФизическогоЛица = т.КодФизическогоЛица AND т.Основной = TRUE
            WHERE к.КодКлиента = %s
        """

        cursor.execute(query, (client_id,))
        client = cursor.fetchone()
        cursor.close()

        return client

    @staticmethod
    def update(client_id, **kwargs):
        """Обновить данные клиента"""
        try:
            connection = get_db()
            cursor = connection.cursor()

            # Получаем person_id из клиента
            cursor.execute("SELECT КодФизическогоЛица FROM Клиенты WHERE КодКлиента = %s", (client_id,))
            result = cursor.fetchone()

            if not result:
                return False

            person_id = result[0]

            # Обновляем данные физического лица
            if 'last_name' in kwargs or 'first_name' in kwargs or 'middle_name' in kwargs or 'email' in kwargs:
                update_parts = []
                update_values = []

                if 'last_name' in kwargs:
                    update_parts.append("Фамилия = %s")
                    update_values.append(kwargs['last_name'])

                if 'first_name' in kwargs:
                    update_parts.append("Имя = %s")
                    update_values.append(kwargs['first_name'])

                if 'middle_name' in kwargs:
                    update_parts.append("Отчество = %s")
                    update_values.append(kwargs['middle_name'])

                if 'email' in kwargs:
                    update_parts.append("Email = %s")
                    update_values.append(kwargs['email'])

                if update_parts:
                    update_values.append(person_id)
                    update_query = f"UPDATE ФизическиеЛица SET {', '.join(update_parts)} WHERE КодФизическогоЛица = %s"
                    cursor.execute(update_query, update_values)

            # Обновляем данные клиента
            update_parts = []
            update_values = []

            if 'client_status' in kwargs:
                update_parts.append("СтатусКлиента = %s")
                update_values.append(kwargs['client_status'])

            if 'discount' in kwargs:
                update_parts.append("ПроцентСкидки = %s")
                update_values.append(float(kwargs['discount']))

            if 'notes' in kwargs:
                update_parts.append("Примечания = %s")
                update_values.append(kwargs['notes'])

            if 'allergies' in kwargs:
                update_parts.append("Аллергии = %s")
                update_values.append(kwargs['allergies'])

            if update_parts:
                update_values.append(client_id)
                update_query = f"UPDATE Клиенты SET {', '.join(update_parts)} WHERE КодКлиента = %s"
                cursor.execute(update_query, update_values)

            # Обновляем телефон
            if 'phone' in kwargs and 'phone_type' in kwargs:
                phone = kwargs['phone']
                phone_type = kwargs['phone_type']

                # Проверяем, есть ли телефон
                cursor.execute("""
                    SELECT COUNT(*) as count FROM Телефоны 
                    WHERE КодФизическогоЛица = %s AND Основной = TRUE
                """, (person_id,))

                result = cursor.fetchone()
                exists = result[0] > 0

                if exists:
                    # Обновляем существующий
                    cursor.execute("""
                        UPDATE Телефоны 
                        SET НомерТелефона = %s, КодТипаТелефона = %s
                        WHERE КодФизическогоЛица = %s AND Основной = TRUE
                    """, (phone, phone_type, person_id))
                else:
                    # Создаем новый
                    cursor.execute("""
                        INSERT INTO Телефоны (НомерТелефона, КодФизическогоЛица, КодТипаТелефона, Основной)
                        VALUES (%s, %s, %s, TRUE)
                    """, (phone, person_id, phone_type))

            connection.commit()
            cursor.close()
            return True

        except Exception as e:
            print(f"Ошибка при обновлении клиента: {e}")
            if 'connection' in locals():
                connection.rollback()
            return False

    @staticmethod
    def get_by_person_id(person_id):
        query = "SELECT * FROM Клиенты WHERE КодФизическогоЛица = %s"
        return execute_query(query, (person_id,), fetchone=True)

    @staticmethod
    def get_all():
        query = """
        SELECT 
            c.КодКлиента,
            c.СтатусКлиента,
            c.ПроцентСкидки,
            c.ДатаРегистрации,
            c.Примечания,
            c.Предпочтения,
            c.Аллергии,
            f.Фамилия,
            f.Имя,
            f.Отчество,
            f.Email,
            f.КодФизическогоЛица
        FROM Клиенты c
        JOIN ФизическиеЛица f ON c.КодФизическогоЛица = f.КодФизическогоЛица
        ORDER BY f.Фамилия, f.Имя
        """
        result = execute_query(query, fetchall=True)

        # Преобразуем время в строку для удобства
        for booking in result:
            if 'ВремяНачала_форматированное' in booking and booking['ВремяНачала_форматированное']:
                booking['ВремяНачала'] = booking['ВремяНачала_форматированное']

        return result

# Модель Сотрудники
class Сотрудники:
    @staticmethod
    def create(person_id, position_id, level_id, hire_date, status='активен', specialization=None):
        query = """
        INSERT INTO Сотрудники (КодФизическогоЛица, КодДолжности, КодУровня, СтатусСотрудника, ДатаПриема, Специализация)
        VALUES (%s, %s, %s, %s, %s, %s)
        """
        return execute_query(query, (person_id, position_id, level_id, status, hire_date, specialization), commit=True)

    @staticmethod
    def get_by_id(client_id):
        """Получить клиента по ID"""
        connection = get_db()
        cursor = connection.cursor(dictionary=True)

        query = """
            SELECT 
                к.*,
                ф.Фамилия,
                ф.Имя,
                ф.Отчество,
                ф.Email,
                т.НомерТелефона,
                т.КодТипаТелефона,
                ф.КодФизическогоЛица
            FROM Клиенты к
            JOIN ФизическиеЛица ф ON к.КодФизическогоЛица = ф.КодФизическогоЛица
            LEFT JOIN Телефоны т ON ф.КодФизическогоЛица = т.КодФизическогоЛица AND т.Основной = TRUE
            WHERE к.КодКлиента = %s
        """

        cursor.execute(query, (client_id,))
        client = cursor.fetchone()
        cursor.close()

        return client

    @staticmethod
    def update(client_id, **kwargs):
        """Обновить данные клиента"""
        try:
            connection = get_db()
            cursor = connection.cursor()

            # Получаем person_id из клиента
            cursor.execute("SELECT КодФизическогоЛица FROM Клиенты WHERE КодКлиента = %s", (client_id,))
            result = cursor.fetchone()

            if not result:
                return False

            person_id = result[0]

            # Обновляем данные физического лица
            if 'last_name' in kwargs or 'first_name' in kwargs or 'middle_name' in kwargs or 'email' in kwargs:
                update_parts = []
                update_values = []

                if 'last_name' in kwargs:
                    update_parts.append("Фамилия = %s")
                    update_values.append(kwargs['last_name'])

                if 'first_name' in kwargs:
                    update_parts.append("Имя = %s")
                    update_values.append(kwargs['first_name'])

                if 'middle_name' in kwargs:
                    update_parts.append("Отчество = %s")
                    update_values.append(kwargs['middle_name'])

                if 'email' in kwargs:
                    update_parts.append("Email = %s")
                    update_values.append(kwargs['email'])

                if update_parts:
                    update_values.append(person_id)
                    update_query = f"UPDATE ФизическиеЛица SET {', '.join(update_parts)} WHERE КодФизическогоЛица = %s"
                    cursor.execute(update_query, update_values)

            # Обновляем данные клиента
            update_parts = []
            update_values = []

            if 'client_status' in kwargs:
                update_parts.append("СтатусКлиента = %s")
                update_values.append(kwargs['client_status'])

            if 'discount' in kwargs:
                update_parts.append("ПроцентСкидки = %s")
                update_values.append(float(kwargs['discount']))

            if 'notes' in kwargs:
                update_parts.append("Примечания = %s")
                update_values.append(kwargs['notes'])

            if 'allergies' in kwargs:
                update_parts.append("Аллергии = %s")
                update_values.append(kwargs['allergies'])

            if update_parts:
                update_values.append(client_id)
                update_query = f"UPDATE Клиенты SET {', '.join(update_parts)} WHERE КодКлиента = %s"
                cursor.execute(update_query, update_values)

            # Обновляем телефон
            if 'phone' in kwargs and 'phone_type' in kwargs:
                phone = kwargs['phone']
                phone_type = kwargs['phone_type']

                # Проверяем, есть ли телефон
                cursor.execute("""
                    SELECT COUNT(*) as count FROM Телефоны 
                    WHERE КодФизическогоЛица = %s AND Основной = TRUE
                """, (person_id,))

                result = cursor.fetchone()
                exists = result[0] > 0

                if exists:
                    # Обновляем существующий
                    cursor.execute("""
                        UPDATE Телефоны 
                        SET НомерТелефона = %s, КодТипаТелефона = %s
                        WHERE КодФизическогоЛица = %s AND Основной = TRUE
                    """, (phone, phone_type, person_id))
                else:
                    # Создаем новый
                    cursor.execute("""
                        INSERT INTO Телефоны (НомерТелефона, КодФизическогоЛица, КодТипаТелефона, Основной)
                        VALUES (%s, %s, %s, TRUE)
                    """, (phone, person_id, phone_type))

            connection.commit()
            cursor.close()
            return True

        except Exception as e:
            print(f"Ошибка при обновлении клиента: {e}")
            if 'connection' in locals():
                connection.rollback()
            return False

    # Модель Сотрудники - обновленный метод get_by_person_id
    @staticmethod
    def get_by_person_id(person_id):
        query = """
        SELECT e.*, f.Фамилия, f.Имя, f.Отчество, f.Email,
               p.НазваниеДолжности, u.НазваниеУровня,
               CASE 
                   WHEN p.НазваниеДолжности LIKE '%админ%' OR 
                        p.НазваниеДолжности LIKE '%руковод%' OR
                        e.КодСотрудника = 1  -- или другой критерий
                   THEN TRUE 
                   ELSE FALSE 
               END as является_администратором
        FROM Сотрудники e
        JOIN ФизическиеЛица f ON e.КодФизическогоЛица = f.КодФизическогоЛица
        JOIN Должности p ON e.КодДолжности = p.КодДолжности
        JOIN УровниСотрудников u ON e.КодУровня = u.КодУровня
        WHERE e.КодФизическогоЛица = %s
        """
        return execute_query(query, (person_id,), fetchone=True)

    @staticmethod
    def get_by_id(employee_id):
        """Получить сотрудника по ID сотрудника"""
        query = """
            SELECT 
                e.*, 
                f.Фамилия, 
                f.Имя, 
                f.Отчество, 
                f.Email,
                f.КодФизическогоЛица,
                p.НазваниеДолжности, 
                p.КодДолжности,
                u.НазваниеУровня,
                u.КодУровня,
                (SELECT t.НомерТелефона FROM Телефоны t 
                 WHERE t.КодФизическогоЛица = f.КодФизическогоЛица 
                 AND t.Основной = TRUE LIMIT 1) as Телефон
            FROM Сотрудники e
            JOIN ФизическиеЛица f ON e.КодФизическогоЛица = f.КодФизическогоЛица
            LEFT JOIN Должности p ON e.КодДолжности = p.КодДолжности
            LEFT JOIN УровниСотрудников u ON e.КодУровня = u.КодУровня
            WHERE e.КодСотрудника = %s
            """
        result = execute_query(query, (employee_id,), fetchone=True)

        # Проверяем результат
        if not result:
            return None

        # Добавляем отладочный вывод
        print(
            f"[DEBUG] Сотрудник получен: ID={result.get('КодСотрудника')}, ФИО={result.get('Фамилия')} {result.get('Имя')}")
        print(f"[DEBUG] КодФизическогоЛица: {result.get('КодФизическогоЛица')}")
        print(f"[DEBUG] Телефон: {result.get('Телефон')}")

        return result

    @staticmethod
    def get_all():
        query = """
        SELECT e.*, f.Фамилия, f.Имя, f.Отчество, f.Email, 
               p.НазваниеДолжности, u.НазваниеУровня
        FROM Сотрудники e
        JOIN ФизическиеЛица f ON e.КодФизическогоЛица = f.КодФизическогоЛица
        JOIN Должности p ON e.КодДолжности = p.КодДолжности
        JOIN УровниСотрудников u ON e.КодУровня = u.КодУровня
        ORDER BY f.Фамилия, f.Имя
        """
        return execute_query(query, fetchall=True)

    @staticmethod
    def get_active():
        query = """
        SELECT e.*, f.Фамилия, f.Имя, f.Отчество, 
               p.НазваниеДолжности, u.НазваниеУровня
        FROM Сотрудники e
        JOIN ФизическиеЛица f ON e.КодФизическогоЛица = f.КодФизическогоЛица
        JOIN Должности p ON e.КодДолжности = p.КодДолжности
        JOIN УровниСотрудников u ON e.КодУровня = u.КодУровня
        WHERE e.СтатусСотрудника = 'активен'
        ORDER BY f.Фамилия, f.Имя
        """
        return execute_query(query, fetchall=True)

    @staticmethod
    def get_by_service(service_id):
        """Получить сотрудников, которые могут выполнять услугу"""
        query = """
            SELECT DISTINCT
                с.*,
                фл.Фамилия,
                фл.Имя,
                фл.Отчество,
                д.НазваниеДолжности,
                у.НазваниеУровня,
                у.КоэффициентСтавки,
                ус.УровеньВладения
            FROM Сотрудники с
            JOIN ФизическиеЛица фл ON с.КодФизическогоЛица = фл.КодФизическогоЛица
            JOIN Должности д ON с.КодДолжности = д.КодДолжности
            JOIN УровниСотрудников у ON с.КодУровня = у.КодУровня
            JOIN УслугиСотрудников ус ON с.КодСотрудника = ус.КодСотрудника
            JOIN Услуги усл ON ус.КодУслуги = усл.КодУслуги
            WHERE ус.КодУслуги = %s
            AND с.СтатусСотрудника = 'активен'
            AND усл.Активна = TRUE
            ORDER BY 
                CASE ус.УровеньВладения
                    WHEN 'эксперт' THEN 1
                    WHEN 'средний' THEN 2
                    WHEN 'начальный' THEN 3
                    ELSE 4
                END,
                фл.Фамилия, фл.Имя
        """
        return execute_query(query, (service_id,), fetchall=True)

class СотрудникиУслуги:
    @staticmethod
    def check_employee_can_do_service(employee_id, service_id):
        """Проверяет, может ли сотрудник выполнять услугу"""
        query = """
                SELECT COUNT(*) as count 
                FROM УслугиСотрудников 
                WHERE КодСотрудника = %s AND КодУслуги = %s
            """
        try:
            result = execute_query(query, (employee_id, service_id), fetchone=True)
            print(f"[DEBUG] Проверка услуги {service_id} для сотрудника {employee_id}: {result}")
            return result and result['count'] > 0
        except Exception as e:
            print(f"[ERROR] Ошибка при проверке возможности сотрудника: {e}")
            return False
    @staticmethod
    def get_by_employee(employee_id):
        """Получить услуги, которые предоставляет сотрудник"""
        query = """
            SELECT 
                ус.*,
                у.НазваниеУслуги,
                у.БазоваяСтоимость,
                у.ДлительностьМинут,
                к.НазваниеКатегории as Категория,
                ус.УровеньВладения
            FROM УслугиСотрудников ус
            JOIN Услуги у ON ус.КодУслуги = у.КодУслуги
            JOIN КатегорииУслуг к ON у.КодКатегории = к.КодКатегории
            WHERE ус.КодСотрудника = %s
            AND у.Активна = TRUE
            ORDER BY к.НазваниеКатегории, у.НазваниеУслуги
        """
        return execute_query(query, (employee_id,), fetchall=True)

    @staticmethod
    def get_by_service(service_id):
        """Получить сотрудников, которые предоставляют услугу"""
        query = """
            SELECT 
                ус.*,
                с.КодСотрудника,
                с.СтатусСотрудника,
                фл.Фамилия,
                фл.Имя,
                фл.Отчество,
                д.НазваниеДолжности,
                у.НазваниеУровня,
                у.КоэффициентСтавки
            FROM УслугиСотрудников ус
            JOIN Сотрудники с ON ус.КодСотрудника = с.КодСотрудника
            JOIN ФизическиеЛица фл ON с.КодФизическогоЛица = фл.КодФизическогоЛица
            JOIN Должности д ON с.КодДолжности = д.КодДолжности
            JOIN УровниСотрудников у ON с.КодУровня = у.КодУровня
            JOIN Услуги усл ON ус.КодУслуги = усл.КодУслуги
            WHERE ус.КодУслуги = %s
            AND с.СтатусСотрудника = 'активен'
            AND усл.Активна = TRUE
            ORDER BY фл.Фамилия, фл.Имя
        """
        return execute_query(query, (service_id,), fetchall=True)

    @staticmethod
    def add_service_to_employee(employee_id, service_id, skill_level='средний'):
        """Добавить услугу сотруднику"""
        query = """
            INSERT INTO УслугиСотрудников (КодСотрудника, КодУслуги, УровеньВладения)
            VALUES (%s, %s, %s)
            ON DUPLICATE KEY UPDATE УровеньВладения = VALUES(УровеньВладения)
        """
        try:
            execute_query(query, (employee_id, service_id, skill_level), commit=True)
            return True
        except Exception as e:
            print(f"[ERROR add_service_to_employee] {e}")
            return False

    @staticmethod
    def remove_service_from_employee(employee_id, service_id):
        """Удалить услугу у сотрудника"""
        query = """
            DELETE FROM УслугиСотрудников 
            WHERE КодСотрудника = %s AND КодУслуги = %s
        """
        try:
            execute_query(query, (employee_id, service_id), commit=True)
            return True
        except Exception as e:
            print(f"[ERROR remove_service_from_employee] {e}")
            return False

    @staticmethod
    def get_all_employee_services():
        """Получить все связи сотрудников и услуг"""
        query = """
            SELECT 
                ус.*,
                фл.Фамилия,
                фл.Имя,
                фл.Отчество,
                д.НазваниеДолжности,
                у.НазваниеУслуги,
                к.НазваниеКатегории
            FROM УслугиСотрудников ус
            JOIN Сотрудники с ON ус.КодСотрудника = с.КодСотрудника
            JOIN ФизическиеЛица фл ON с.КодФизическогоЛица = фл.КодФизическогоЛица
            JOIN Должности д ON с.КодДолжности = д.КодДолжности
            JOIN Услуги у ON ус.КодУслуги = у.КодУслуги
            JOIN КатегорииУслуг к ON у.КодКатегории = к.КодКатегории
            ORDER BY фл.Фамилия, к.НазваниеКатегории, у.НазваниеУслуги
        """
        return execute_query(query, fetchall=True)

    @staticmethod
    def check_employee_can_do_service(employee_id, service_id):
        """Проверить, может ли сотрудник выполнять услугу"""
        query = """
            SELECT COUNT(*) as count 
            FROM УслугиСотрудников 
            WHERE КодСотрудника = %s AND КодУслуги = %s
        """
        result = execute_query(query, (employee_id, service_id), fetchone=True)
        return result and result['count'] > 0


    @staticmethod
    def get_work_schedule(employee_id, start_date, end_date):
        """Получает график работы сотрудника на указанный период"""
        conn = db.get_connection()
        cursor = conn.cursor(dictionary=True)

        try:
            cursor.execute("""
                    SELECT * FROM ГрафикРаботы 
                    WHERE КодСотрудника = %s AND Дата >= %s AND Дата <= %s
                """, (employee_id, start_date, end_date))

            schedule = cursor.fetchall()
            return schedule
        except Exception as e:
            app.logger.error(f"Ошибка получения графика работы: {str(e)}")
            return []
        finally:
            conn.close()

    @staticmethod
    def get_booking_dates(employee_id, start_date, end_date):
        """Получает даты, на которые есть записи у сотрудника"""
        conn = db.get_connection()
        cursor = conn.cursor(dictionary=True)

        try:
            cursor.execute("""
                    SELECT DISTINCT DATE(ДатаЗаписи) as Дата
                    FROM Записи 
                    WHERE КодСотрудника = %s 
                    AND ДатаЗаписи >= %s 
                    AND ДатаЗаписи <= %s
                    AND Статус IN ('ожидание', 'подтверждено')
                """, (employee_id, start_date, end_date))

            dates = cursor.fetchall()
            # Преобразуем в множество дат
            date_set = set()
            for row in dates:
                if row['Дата']:
                    date_set.add(row['Дата'])
            return date_set
        except Exception as e:
            app.logger.error(f"Ошибка получения дат записей: {str(e)}")
            return set()
        finally:
            conn.close()

    @staticmethod
    def get_bookings_for_dates(employee_id, start_date, end_date):
        """Получает записи сотрудника на указанные даты"""
        conn = db.get_connection()
        cursor = conn.cursor(dictionary=True)

        try:
            cursor.execute("""
                    SELECT ДатаЗаписи, ВремяНачала, Статус
                    FROM Записи 
                    WHERE КодСотрудника = %s 
                    AND ДатаЗаписи >= %s 
                    AND ДатаЗаписи <= %s
                    AND Статус IN ('ожидание', 'подтверждено')
                """, (employee_id, start_date, end_date))

            bookings = cursor.fetchall()
            return bookings
        except Exception as e:
            app.logger.error(f"Ошибка получения записей: {str(e)}")
            return []
        finally:
            conn.close()

    @staticmethod
    def get_week_slots(employee_id):
        """Получает свободные окна на ближайшую неделю"""
        try:
            from datetime import datetime, date, timedelta
            import calendar

            today = date.today()

            # Генерируем даты на ближайшие 7 дней
            week_days = []
            for i in range(7):
                day_date = today + timedelta(days=i)
                day_name = ['Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Вс'][day_date.weekday()]
                week_days.append({
                    'date': day_date,
                    'day_name': day_name
                })

            # Получаем график работы сотрудника
            work_schedule_data = Сотрудники.get_work_schedule(employee_id, today, today + timedelta(days=6))
            work_schedule = {}
            for item in work_schedule_data:
                # Преобразуем дату из строки в datetime.date если нужно
                if isinstance(item['Дата'], str):
                    item['Дата'] = datetime.strptime(item['Дата'], '%Y-%m-%d').date()
                work_schedule[item['Дата']] = item

            # Получаем записи на эти дни
            bookings = Сотрудники.get_bookings_for_dates(employee_id, today, today + timedelta(days=6))

            # Создаем структуру для слотов времени
            time_slots = {}
            for day in week_days:
                day_date = day['date']
                time_slots[day_date] = {}

                # Проверяем рабочий ли это день
                if day_date in work_schedule:
                    schedule = work_schedule[day_date]
                    is_work_day = schedule.get('Доступен', 1) == 1
                    work_start = schedule.get('ВремяНачала', '09:00')
                    work_end = schedule.get('ВремяОкончания', '20:00')
                else:
                    # По умолчанию рабочий день с 9 до 20 в Пн-Пт
                    is_work_day = day_date.weekday() < 5  # Пн-Пт
                    work_start = '09:00'
                    work_end = '20:00'

                # Генерируем слоты времени для рабочих дней
                if is_work_day:
                    start_hour = int(work_start.split(':')[0])
                    end_hour = int(work_end.split(':')[0])

                    for hour in range(start_hour, end_hour):
                        for minute in ['00', '30']:
                            time_slot = f"{hour:02d}:{minute}"
                            time_slots[day_date][time_slot] = 'free'

                # Отмечаем занятые слоты
                day_bookings = []
                for booking in bookings:
                    booking_date = None
                    if isinstance(booking['ДатаЗаписи'], datetime):
                        booking_date = booking['ДатаЗаписи'].date()
                    elif isinstance(booking['ДатаЗаписи'], str):
                        try:
                            booking_date = datetime.strptime(booking['ДатаЗаписи'], '%Y-%m-%d').date()
                        except:
                            continue
                    elif hasattr(booking['ДатаЗаписи'], 'date'):
                        booking_date = booking['ДатаЗаписи'].date()

                    if booking_date == day_date:
                        day_bookings.append(booking)

                for booking in day_bookings:
                    booking_time = None
                    if booking['ВремяНачала']:
                        if isinstance(booking['ВремяНачала'], datetime):
                            booking_time = booking['ВремяНачала'].strftime('%H:%M')
                        elif isinstance(booking['ВремяНачала'], timedelta):
                            # Конвертируем timedelta в строку времени
                            hours = booking['ВремяНачала'].seconds // 3600
                            minutes = (booking['ВремяНачала'].seconds % 3600) // 60
                            booking_time = f"{hours:02d}:{minutes:02d}"
                        else:
                            booking_time = str(booking['ВремяНачала'])

                    if booking_time and booking_time in time_slots[day_date]:
                        time_slots[day_date][booking_time] = 'busy'

            week_start = week_days[0]['date'].strftime('%d.%m')
            week_end = week_days[-1]['date'].strftime('%d.%m')

            return {
                'week_days': week_days,
                'time_slots': time_slots,
                'week_start': week_start,
                'week_end': week_end
            }

        except Exception as e:
            print(f'Ошибка получения свободных окон: {str(e)}')
            import traceback
            traceback.print_exc()
            return {
                'week_days': [],
                'time_slots': {},
                'week_start': '',
                'week_end': ''
            }

    @staticmethod
    def get_month_calendar(employee_id, year, month):
        """Генерирует календарь на месяц с отметками о рабочих днях и записях"""
        try:
            from datetime import datetime, date
            import calendar

            # Получаем первый и последний день месяца
            first_day = date(year, month, 1)
            last_day = date(year, month, calendar.monthrange(year, month)[1])

            # Получаем график работы на месяц
            work_schedule_data = Сотрудники.get_work_schedule(employee_id, first_day, last_day)
            work_schedule = {}
            for item in work_schedule_data:
                # Преобразуем дату из строки в datetime.date если нужно
                if isinstance(item['Дата'], str):
                    item['Дата'] = datetime.strptime(item['Дата'], '%Y-%m-%d').date()
                work_schedule[item['Дата']] = item

            # Получаем даты с записями
            booking_dates = Сотрудники.get_booking_dates(employee_id, first_day, last_day)

            # Создаем календарь
            cal = calendar.Calendar()
            month_cal = []
            today = date.today()

            for week in cal.monthdatescalendar(year, month):
                for day in week:
                    # Проверяем, относится ли день к текущему месяцу
                    if day.month == month:
                        # Проверяем рабочий ли это день
                        work_day = False
                        if day in work_schedule:
                            work_day = work_schedule[day].get('Доступен', 1) == 1
                        else:
                            # По умолчанию рабочий день Пн-Пт
                            work_day = day.weekday() < 5

                        # Проверяем есть ли записи
                        has_bookings = day in booking_dates

                        month_cal.append({
                            'date': day,
                            'day': day.day,
                            'work_day': work_day,
                            'has_bookings': has_bookings,
                            'is_today': day == today
                        })
                    else:
                        # День из другого месяца
                        month_cal.append({
                            'date': None,
                            'day': None,
                            'work_day': False,
                            'has_bookings': False,
                            'is_today': False
                        })

            return month_cal
        except Exception as e:
            print(f'Ошибка генерации календаря: {str(e)}')
            import traceback
            traceback.print_exc()
            return []

    @staticmethod
    def get_employee_clients(employee_id):
        """Получает клиентов, которые записывались к сотруднику"""
        conn = db.get_connection()
        cursor = conn.cursor(dictionary=True)

        try:
            cursor.execute("""
                    SELECT DISTINCT 
                        k.КодКлиента,
                        f.Фамилия,
                        f.Имя,
                        f.Отчество,
                        t.НомерТелефона as Телефон,
                        f.Email,
                        COUNT(z.КодЗаписи) as КоличествоЗаписей,
                        MAX(z.ДатаЗаписи) as ПоследнийВизит,
                        SUM(z.ИтоговаяСтоимость) as ОбщаяСумма
                    FROM Клиенты k
                    JOIN ФизическиеЛица f ON k.КодФизическогоЛица = f.КодФизическогоЛица
                    LEFT JOIN Телефоны t ON f.КодФизическогоЛица = t.КодФизическогоЛица
                    JOIN Записи z ON k.КодКлиента = z.КодКлиента
                    WHERE z.КодСотрудника = %s
                    GROUP BY k.КодКлиента, f.Фамилия, f.Имя, f.Отчество, t.НомерТелефона, f.Email
                    ORDER BY f.Фамилия, f.Имя
                """, (employee_id,))

            clients = cursor.fetchall()

            # Форматируем даты и суммы
            for client in clients:
                if client['ПоследнийВизит']:
                    if isinstance(client['ПоследнийВизит'], datetime):
                        client['ПоследнийВизит'] = client['ПоследнийВизит'].strftime('%d.%m.%Y')

                if client['ОбщаяСумма'] is None:
                    client['ОбщаяСумма'] = 0
                else:
                    client['ОбщаяСумма'] = float(client['ОбщаяСумма'])

                if client['КоличествоЗаписей'] is None:
                    client['КоличествоЗаписей'] = 0

                # Если нет телефона, ставим прочерк
                if not client['Телефон']:
                    client['Телефон'] = 'Не указан'

            return clients
        except Exception as e:
            print(f"Ошибка получения клиентов: {str(e)}")
            import traceback
            traceback.print_exc()
            return []
        finally:
            conn.close()
    @staticmethod
    def get_work_schedule(employee_id, start_date, end_date):
        """Получает график работы сотрудника на указанный период"""
        conn = db.get_connection()
        cursor = conn.cursor(dictionary=True)

        try:
            cursor.execute("""
                    SELECT * FROM ГрафикРаботы 
                    WHERE КодСотрудника = %s AND Дата >= %s AND Дата <= %s
                    ORDER BY Дата
                """, (employee_id, start_date, end_date))

            schedule = cursor.fetchall()
            return schedule
        except Exception as e:
            app.logger.error(f"Ошибка получения графика работы: {str(e)}")
            return []
        finally:
            conn.close()

    @staticmethod
    def get_booking_dates(employee_id, start_date, end_date):
        """Получает даты, на которые есть записи у сотрудника"""
        conn = db.get_connection()
        cursor = conn.cursor(dictionary=True)

        try:
            cursor.execute("""
                    SELECT DISTINCT DATE(ДатаЗаписи) as Дата
                    FROM Записи 
                    WHERE КодСотрудника = %s 
                    AND ДатаЗаписи >= %s 
                    AND ДатаЗаписи <= %s
                    AND Статус IN ('ожидание', 'подтверждено')
                    ORDER BY Дата
                """, (employee_id, start_date, end_date))

            dates = cursor.fetchall()
            # Преобразуем в множество дат
            date_set = set()
            for row in dates:
                if row['Дата']:
                    if isinstance(row['Дата'], datetime):
                        date_set.add(row['Дата'].date())
                    else:
                        date_set.add(row['Дата'])
            return date_set
        except Exception as e:
            app.logger.error(f"Ошибка получения дат записей: {str(e)}")
            return set()
        finally:
            conn.close()
    @staticmethod
    def get_completed_bookings(employee_id, limit=50):
        """Получает завершенные записи сотрудника"""
        query = """
                SELECT 
                    з.*,
                    ус.НазваниеУслуги,
                    ус.ДлительностьМинут,
                    ус.БазоваяСтоимость,
                    фл_кл.Фамилия as ФамилияКлиента,
                    фл_кл.Имя as ИмяКлиента
                    -- кт.НазваниеКатегории убрано, т.к. нет колонки КодКатегорииУслуг
                FROM Записи з
                JOIN Услуги ус ON з.КодУслуги = ус.КодУслуги
                -- JOIN КатегорииУслуг кт ON ус.КодКатегорииУслуг = кт.КодКатегорииУслуг -- Убрано
                JOIN Клиенты кл ON з.КодКлиента = кл.КодКлиента
                JOIN ФизическиеЛица фл_кл ON кл.КодФизическогоЛица = фл_кл.КодФизическогоЛица
                WHERE з.КодСотрудника = %s 
                AND з.Статус IN ('выполнено', 'отменено', 'неявка')
                ORDER BY з.ДатаЗаписи DESC, з.ВремяНачала DESC
                LIMIT %s
                """
        return execute_query(query, (employee_id, limit), fetchall=True)

    @staticmethod
    def get_upcoming_bookings(employee_id, limit=50):
        """Получает предстоящие записи сотрудника"""
        query = """
                SELECT 
                    з.*,
                    ус.НазваниеУслуги,
                    ус.ДлительностьМинут,
                    ус.БазоваяСтоимость,
                    фл_кл.Фамилия as ФамилияКлиента,
                    фл_кл.Имя as ИмяКлиента
                    -- кт.НазваниеКатегории убрано, т.к. нет колонки КодКатегорииУслуг
                FROM Записи з
                JOIN Услуги ус ON з.КодУслуги = ус.КодУслуги
                -- JOIN КатегорииУслуг кт ON ус.КодКатегорииУслуг = кт.КодКатегорииУслуг -- Убрано
                JOIN Клиенты кл ON з.КодКлиента = кл.КодКлиента
                JOIN ФизическиеЛица фл_кл ON кл.КодФизическогоЛица = фл_кл.КодФизическогоЛица
                WHERE з.КодСотрудника = %s 
                AND з.Статус IN ('ожидание', 'подтверждено')
                AND (з.ДатаЗаписи >= CURDATE())
                ORDER BY з.ДатаЗаписи ASC, з.ВремяНачала ASC
                LIMIT %s
                """
        return execute_query(query, (employee_id, limit), fetchall=True)
    @staticmethod
    def get_booking_statistics(employee_id, days=30):
        """Получает статистику по записям сотрудника за последние N дней"""
        query = """
            SELECT 
                COUNT(*) as всего_записей,
                SUM(CASE WHEN Статус = 'ожидание' THEN 1 ELSE 0 END) as ожидает,
                SUM(CASE WHEN Статус = 'подтверждено' THEN 1 ELSE 0 END) as подтверждено,
                SUM(CASE WHEN Статус = 'выполнено' THEN 1 ELSE 0 END) as выполнено,
                SUM(CASE WHEN Статус = 'отменено' THEN 1 ELSE 0 END) as отменено,
                SUM(CASE WHEN Статус = 'неявка' THEN 1 ELSE 0 END) as неявка,
                SUM(ИтоговаяСтоимость) as общая_выручка,
                AVG(ИтоговаяСтоимость) as средний_чек
            FROM Записи
            WHERE КодСотрудника = %s
            AND ДатаЗаписи >= DATE_SUB(CURDATE(), INTERVAL %s DAY)
            """
        return execute_query(query, (employee_id, days), fetchone=True)

    @staticmethod
    def get_monthly_stats(employee_id):
        """Получает статистику по месяцам"""
        query = """
            SELECT 
                DATE_FORMAT(ДатаЗаписи, '%Y-%m') as месяц,
                COUNT(*) as количество_записей,
                SUM(ИтоговаяСтоимость) as выручка,
                SUM(CASE WHEN Статус = 'выполнено' THEN 1 ELSE 0 END) as выполнено,
                SUM(CASE WHEN Статус = 'отменено' THEN 1 ELSE 0 END) as отменено
            FROM Записи
            WHERE КодСотрудника = %s
            AND ДатаЗаписи >= DATE_SUB(CURDATE(), INTERVAL 6 MONTH)
            GROUP BY DATE_FORMAT(ДатаЗаписи, '%Y-%m')
            ORDER BY месяц DESC
            """
        return execute_query(query, (employee_id,), fetchall=True)

    @staticmethod
    def get_daily_schedule(employee_id, target_date):
        """Получает расписание сотрудника на конкретную дату"""
        query = """
            SELECT 
                з.*,
                ус.НазваниеУслуги,
                фл_кл.Фамилия as ФамилияКлиента,
                фл_кл.Имя as ИмяКлиента
            FROM Записи з
            JOIN Услуги ус ON з.КодУслуги = ус.КодУслуги
            JOIN Клиенты кл ON з.КодКлиента = кл.КодКлиента
            JOIN ФизическиеЛица фл_кл ON кл.КодФизическогоЛица = фл_кл.КодФизическогоЛица
            WHERE з.КодСотрудника = %s 
            AND з.ДатаЗаписи = %s
            ORDER BY з.ВремяНачала ASC
            """
        return execute_query(query, (employee_id, target_date), fetchall=True)

    @staticmethod
    def get_available_time_slots(employee_id, target_date):
        """Получает доступные временные слоты для записи на конкретную дату"""
        query = """
            SELECT 
                г.ВремяНачала,
                г.ВремяОкончания,
                COUNT(з.КодЗаписи) as занятые_записи,
                г.МаксЗаписей
            FROM ГрафикСотрудников г
            LEFT JOIN Записи з ON г.КодСотрудника = з.КодСотрудника 
                AND г.РабочаяДата = з.ДатаЗаписи
                AND з.Статус NOT IN ('отменено', 'неявка')
            WHERE г.КодСотрудника = %s 
            AND г.РабочаяДата = %s
            AND г.Доступен = TRUE
            GROUP BY г.ВремяНачала, г.ВремяОкончания, г.МаксЗаписей
            HAVING COUNT(з.КодЗаписи) < г.МаксЗаписей
            ORDER BY г.ВремяНачала
            """
        return execute_query(query, (employee_id, target_date), fetchall=True)

    @staticmethod
    def get_employee_statistics(employee_id, days=30):
        """Получить статистику сотрудника за последние N дней"""
        query = """
                SELECT 
                    COUNT(*) as всего_записей,
                    SUM(CASE WHEN Статус = 'ожидание' THEN 1 ELSE 0 END) as ожидает,
                    SUM(CASE WHEN Статус = 'подтверждено' THEN 1 ELSE 0 END) as подтверждено,
                    SUM(CASE WHEN Статус = 'выполнено' THEN 1 ELSE 0 END) as выполнено,
                    SUM(CASE WHEN Статус = 'отменено' THEN 1 ELSE 0 END) as отменено,
                    SUM(CASE WHEN Статус = 'неявка' THEN 1 ELSE 0 END) as неявка,
                    SUM(ИтоговаяСтоимость) as общая_выручка
                FROM Записи
                WHERE КодСотрудника = %s 
                  AND ДатаЗаписи >= DATE_SUB(CURDATE(), INTERVAL %s DAY)
                  AND ДатаЗаписи <= CURDATE()
            """
        result = execute_query(query, (employee_id, days), fetchone=True)
        return result if result else {}
# Модель Должности
class Должности:
    @staticmethod
    def get_all():
        query = "SELECT * FROM Должности ORDER BY НазваниеДолжности"
        return execute_query(query, fetchall=True)


# Модель УровниСотрудников
class УровниСотрудников:
    @staticmethod
    def get_all():
        query = "SELECT * FROM УровниСотрудников ORDER BY КоэффициентСтавки"
        return execute_query(query, fetchall=True)


# Модель Услуги
class Услуги:
    """Модель для работы с услугами"""

    @classmethod
    def get_all(cls):
        query = """
            SELECT u.*, k.НазваниеКатегории as Категория
            FROM Услуги u
            LEFT JOIN КатегорииУслуг k ON u.КодКатегории = k.КодКатегории
            ORDER BY u.НазваниеУслуги
        """
        # Используем глобальную функцию execute_query
        return execute_query(query, fetchall=True)

    @classmethod
    def get_by_id(cls, service_id):
        query = """
            SELECT u.*, k.НазваниеКатегории as Категория
            FROM Услуги u
            LEFT JOIN КатегорииУслуг k ON u.КодКатегории = k.КодКатегории
            WHERE u.КодУслуги = %s
        """
        return execute_query(query, (service_id,), fetchone=True)

    @classmethod
    def get_available_employees(cls, service_id):
        """Получение сотрудников, которые могут выполнять услугу"""
        query = """
            SELECT DISTINCT
                с.КодСотрудника,
                фл.Фамилия,
                фл.Имя,
                фл.Отчество,
                п.НазваниеДолжности
            FROM Сотрудники с
            JOIN ФизическиеЛица фл ON с.КодФизическогоЛица = фл.КодФизическогоЛица
            JOIN Должности п ON с.КодДолжности = п.КодДолжности
            JOIN УслугиСотрудников ус ON с.КодСотрудника = ус.КодСотрудника
            WHERE ус.КодУслуги = %s
            AND с.СтатусСотрудника = 'активен'
            ORDER BY фл.Фамилия, фл.Имя
        """
        return execute_query(query, (service_id,), fetchall=True)

    """Модель для работы с услугами"""

    @staticmethod
    def create(data):
        """Создание новой услуги"""
        query = """
               INSERT INTO Услуги (
                   НазваниеУслуги, ОписаниеУслуги, БазоваяСтоимость, 
                   ДлительностьМинут, КодКатегории
               ) VALUES (%s, %s, %s, %s, %s)
           """
        return execute_query(query, data, commit=True)

    @staticmethod
    def update(service_id, data):
        """Обновление услуги"""
        query = """
               UPDATE Услуги SET
                   НазваниеУслуги = %s,
                   ОписаниеУслуги = %s,
                   БазоваяСтоимость = %s,
                   ДлительностьМинут = %s,
                   КодКатегории = %s
               WHERE КодУслуги = %s
           """
        data = list(data) + [service_id]
        return execute_query(query, data, commit=True)

    @staticmethod
    def delete(service_id):
        """Удаление услуги"""
        # Сначала удаляем связи с сотрудниками
        execute_query(
            "DELETE FROM УслугиСотрудников WHERE КодУслуги = %s",
            (service_id,),
            commit=True
        )
        # Затем удаляем услугу
        query = "DELETE FROM Услуги WHERE КодУслуги = %s"
        return execute_query(query, (service_id,), commit=True)

    @classmethod
    def get_by_category(cls, category_id):
        """Получение услуг по категории"""
        query = """
               SELECT u.*, k.НазваниеКатегории as Категория
               FROM Услуги u
               LEFT JOIN КатегорииУслуг k ON u.КодКатегории = k.КодКатегории
               WHERE u.КодКатегории = %s
               ORDER BY u.НазваниеУслуги
           """
        return execute_query(query, (category_id,), fetchall=True)
# Модель КатегорииУслуг
class КатегорииУслуг:
    @staticmethod
    def get_all():
        query = "SELECT * FROM КатегорииУслуг ORDER BY НазваниеКатегории"
        return execute_query(query, fetchall=True)


# Модель Записи
class Записи:
    @staticmethod
    def get_client_bookings(client_id):
        """Получить все записи клиента"""
        query = """
            SELECT з.*, 
                   кл.ПроцентСкидки,
                   ус.НазваниеУслуги,
                   ус.БазоваяСтоимость,
                   с.КодСотрудника,
                   флс.Фамилия as Сотрудник_Фамилия,
                   флс.Имя as Сотрудник_Имя,
                   флс.Отчество as Сотрудник_Отчество,
                   флк.Фамилия as Клиент_Фамилия,
                   флк.Имя as Клиент_Имя,
                   флк.Отчество as Клиент_Отчество
            FROM Записи з
            JOIN Клиенты кл ON з.КодКлиента = кл.КодКлиента
            JOIN Услуги ус ON з.КодУслуги = ус.КодУслуги
            JOIN Сотрудники с ON з.КодСотрудника = с.КодСотрудника
            JOIN ФизическиеЛица флс ON с.КодФизическогоЛица = флс.КодФизическогоЛица
            JOIN ФизическиеЛица флк ON кл.КодФизическогоЛица = флк.КодФизическогоЛица
            WHERE з.КодКлиента = %s
            ORDER BY з.ДатаЗаписи DESC, з.ВремяНачала
        """
        return execute_query(query, (client_id,), fetchall=True)


    @staticmethod
    def create(client_id, employee_id, service_id, booking_date, start_time,
               end_time, price, discount_applied, final_price, notes=None):
        query = """
        INSERT INTO Записи (
            КодКлиента, КодСотрудника, КодУслуги, ДатаЗаписи, 
            ВремяНачала, ВремяОкончания, Статус, Стоимость, 
            ПримененнаяСкидка, ИтоговаяСтоимость, Примечания
        ) VALUES (%s, %s, %s, %s, %s, %s, 'ожидание', %s, %s, %s, %s)
        """
        params = (client_id, employee_id, service_id, booking_date, start_time,
                  end_time, price, discount_applied, final_price, notes)
        return execute_query(query, params, commit=True)

    @staticmethod
    def get_employee_bookings(employee_id, filters=None):
        """
        Получить все записи сотрудника с возможностью фильтрации
        """
        try:
            query = """
                    SELECT 
                        з.*,
                        кл.ПроцентСкидки,
                        ус.НазваниеУслуги,
                        ус.БазоваяСтоимость,
                        ус.ДлительностьМинут,
                        фл_кл.Фамилия as ФамилияКлиента,
                        фл_кл.Имя as ИмяКлиента,
                        фл_кл.Отчество as ОтчествоКлиента,
                        фл_кл.Email as EmailКлиента,
                        (SELECT т.НомерТелефона FROM Телефоны т 
                         WHERE т.КодФизическогоЛица = кл.КодФизическогоЛица 
                         AND т.Основной = TRUE LIMIT 1) as ТелефонКлиента,
                        ROUND(
                            ус.БазоваяСтоимость * (1 - COALESCE(кл.ПроцентСкидки, 0) / 100),
                            2
                        ) as ИтоговаяСтоимость
                    FROM Записи з
                    JOIN Услуги ус ON з.КодУслуги = ус.КодУслуги
                    JOIN Клиенты кл ON з.КодКлиента = кл.КодКлиента
                    JOIN ФизическиеЛица фл_кл ON кл.КодФизическогоЛица = фл_кл.КодФизическогоЛица
                    WHERE з.КодСотрудника = %s
                """

            params = [employee_id]

            # Применяем фильтры
            if filters:
                if filters.get('status'):
                    query += " AND з.Статус = %s"
                    params.append(filters['status'])

                if filters.get('date'):
                    query += " AND DATE(з.ДатаЗаписи) = %s"
                    params.append(filters['date'])

                if filters.get('search'):
                    query += " AND (фл_кл.Фамилия LIKE %s OR фл_кл.Имя LIKE %s OR ус.НазваниеУслуги LIKE %s)"
                    params.append(f'%{filters["search"]}%')
                    params.append(f'%{filters["search"]}%')
                    params.append(f'%{filters["search"]}%')

                if filters.get('period'):
                    today = date.today()
                    if filters['period'] == 'today':
                        query += " AND DATE(з.ДатаЗаписи) = %s"
                        params.append(today.isoformat())
                    elif filters['period'] == 'week':
                        week_ago = today - timedelta(days=7)
                        query += " AND з.ДатаЗаписи >= %s"
                        params.append(week_ago)
                    elif filters['period'] == 'month':
                        month_ago = today - timedelta(days=30)
                        query += " AND з.ДатаЗаписи >= %s"
                        params.append(month_ago)
                    elif filters['period'] == 'future':
                        query += " AND з.ДатаЗаписи >= %s"
                        params.append(today)
                    elif filters['period'] == 'past':
                        query += " AND з.ДатаЗаписи < %s"
                        params.append(today)

            # Сортировка
            query += " ORDER BY з.ДатаЗаписи DESC, з.ВремяНачала DESC"

            print(f"[DEBUG get_employee_bookings] SQL: {query[:200]}...")
            print(f"[DEBUG get_employee_bookings] Params: {params}")

            result = execute_query(query, params, fetchall=True)
            print(f"[DEBUG get_employee_bookings] Найдено записей: {len(result)}")

            return result

        except Exception as e:
            print(f"[ERROR get_employee_bookings] {e}")
            import traceback
            traceback.print_exc()
            return []

    @staticmethod
    def get_employee_analytics(employee_id, days=30):
        """
        Получить аналитику по записям сотрудника за указанный период
        """
        try:
            query = """
                    SELECT 
                        COUNT(*) as всего_записей,
                        SUM(CASE WHEN з.Статус = 'подтверждено' THEN 1 ELSE 0 END) as подтверждено,
                        SUM(CASE WHEN з.Статус = 'выполнено' THEN 1 ELSE 0 END) as выполнено,
                        SUM(CASE WHEN з.Статус = 'ожидание' THEN 1 ELSE 0 END) as ожидает,
                        SUM(CASE WHEN з.Статус = 'отменено' THEN 1 ELSE 0 END) as отменено,
                        SUM(CASE WHEN з.Статус = 'выполнено' THEN ус.БазоваяСтоимость * (1 - COALESCE(кл.ПроцентСкидки, 0) / 100) ELSE 0 END) as общая_выручка
                    FROM Записи з
                    JOIN Услуги ус ON з.КодУслуги = ус.КодУслуги
                    JOIN Клиенты кл ON з.КодКлиента = кл.КодКлиента
                    WHERE з.КодСотрудника = %s 
                        AND з.ДатаЗаписи >= DATE_SUB(CURDATE(), INTERVAL %s DAY)
                """

            result = execute_query(query, (employee_id, days), fetchone=True)
            print(f"[DEBUG get_employee_analytics] Результат: {result}")

            if result:
                return {
                    'всего_записей': result.get('всего_записей', 0) or 0,
                    'подтверждено': result.get('подтверждено', 0) or 0,
                    'выполнено': result.get('выполнено', 0) or 0,
                    'ожидает': result.get('ожидает', 0) or 0,
                    'отменено': result.get('отменено', 0) or 0,
                    'общая_выручка': float(result.get('общая_выручка', 0) or 0)
                }

            return {
                'всего_записей': 0,
                'подтверждено': 0,
                'выполнено': 0,
                'ожидает': 0,
                'отменено': 0,
                'общая_выручка': 0
            }

        except Exception as e:
            print(f"[ERROR get_employee_analytics] {e}")
            import traceback
            traceback.print_exc()
            return {
                'всего_записей': 0,
                'подтверждено': 0,
                'выполнено': 0,
                'ожидает': 0,
                'отменено': 0,
                'общая_выручка': 0
            }

    @staticmethod
    def get_by_id(booking_id):
        """
        Получить запись по ID
        """
        try:
            query = """
                SELECT 
                    з.*,
                    кл.ПроцентСкидки,
                    ус.НазваниеУслуги,
                    ус.БазоваяСтоимость,
                    ус.ДлительностьМинут,
                    фл_кл.Фамилия as ФамилияКлиента,
                    фл_кл.Имя as ИмяКлиента,
                    фл_кл.Отчество as ОтчествоКлиента,
                    фл_кл.Email as EmailКлиента,
                    (SELECT т.НомерТелефона FROM Телефоны т 
                     WHERE т.КодФизическогоЛица = кл.КодФизическогоЛица 
                     AND т.Основной = TRUE LIMIT 1) as ТелефонКлиента,
                    ROUND(
                        ус.БазоваяСтоимость * (1 - COALESCE(кл.ПроцентСкидки, 0) / 100),
                        2
                    ) as ИтоговаяСтоимость
                FROM Записи з
                JOIN Услуги ус ON з.КодУслуги = ус.КодУслуги
                JOIN Клиенты кл ON з.КодКлиента = кл.КодКлиента
                JOIN ФизическиеЛица фл_кл ON кл.КодФизическогоЛица = фл_кл.КодФизическогоЛица
                WHERE з.КодЗаписи = %s
            """
            result = execute_query(query, (booking_id,), fetchone=True)
            return result
        except Exception as e:
            print(f"[ERROR get_by_id] {e}")
            return None

    @staticmethod
    def get_all_with_filters(filters=None):
        """Получение всех записей с фильтрацией"""
        try:
            query = """
                SELECT 
                    з.*,
                    кл.КодКлиента,
                    с.КодСотрудника,
                    фл_кл.Фамилия as Клиент_Фамилия,
                    фл_кл.Имя as Клиент_Имя,
                    фл_кл.Отчество as Клиент_Отчество,
                    фл_сот.Фамилия as Сотрудник_Фамилия,
                    фл_сот.Имя as Сотрудник_Имя,
                    ус.НазваниеУслуги,
                    ус.БазоваяСтоимость,
                    ус.ДлительностьМинут,
                    (SELECT т.НомерТелефона FROM Телефоны т 
                     WHERE т.КодФизическогоЛица = кл.КодФизическогоЛица 
                     AND т.Основной = TRUE LIMIT 1) as ТелефонКлиента,
                    ROUND(
                        ус.БазоваяСтоимость * (1 - COALESCE(кл.ПроцентСкидки, 0) / 100),
                        2
                    ) as ИтоговаяСтоимость
                FROM Записи з
                JOIN Клиенты кл ON з.КодКлиента = кл.КодКлиента
                JOIN Сотрудники с ON з.КодСотрудника = с.КодСотрудника
                JOIN ФизическиеЛица фл_кл ON кл.КодФизическогоЛица = фл_кл.КодФизическогоЛица
                JOIN ФизическиеЛица фл_сот ON с.КодФизическогоЛица = фл_сот.КодФизическогоЛица
                JOIN Услуги ус ON з.КодУслуги = ус.КодУслуги
                WHERE 1=1
            """

            params = []

            if filters:
                if 'status' in filters and filters['status'] != 'все':
                    query += " AND з.Статус = %s"
                    params.append(filters['status'])

                if 'date_from' in filters:
                    query += " AND з.ДатаЗаписи >= %s"
                    params.append(filters['date_from'])

                if 'date_to' in filters:
                    query += " AND з.ДатаЗаписи <= %s"
                    params.append(filters['date_to'])

                if 'employee_id' in filters:
                    query += " AND з.КодСотрудника = %s"
                    params.append(filters['employee_id'])

                if 'client_search' in filters:
                    query += " AND (фл_кл.Фамилия LIKE %s OR фл_кл.Имя LIKE %s)"
                    params.append(f'%{filters["client_search"]}%')
                    params.append(f'%{filters["client_search"]}%')

            query += " ORDER BY з.ДатаЗаписи DESC, з.ВремяНачала DESC"

            result = execute_query(query, params, fetchall=True)
            return result

        except Exception as e:
            print(f"[ERROR get_all_with_filters] {e}")
            import traceback
            traceback.print_exc()
            return []

    @staticmethod
    def get_by_client_with_filters(client_id, filters=None):
        """Получение записей клиента с фильтрацией"""
        try:
            query = """
                SELECT 
                    з.*,
                    с.КодСотрудника,
                    фл_сот.Фамилия as Сотрудник_Фамилия,
                    фл_сот.Имя as Сотрудник_Имя,
                    ус.НазваниеУслуги,
                    ус.БазоваяСтоимость,
                    ус.ДлительностьМинут,
                    (SELECT т.НомерТелефона FROM Телефоны т 
                     WHERE т.КодФизическогоЛица = с.КодФизическогоЛица 
                     AND т.Основной = TRUE LIMIT 1) as ТелефонСотрудника,
                    ROUND(
                        ус.БазоваяСтоимость * (1 - COALESCE(кл.ПроцентСкидки, 0) / 100),
                        2
                    ) as ИтоговаяСтоимость
                FROM Записи з
                JOIN Клиенты кл ON з.КодКлиента = кл.КодКлиента
                JOIN Сотрудники с ON з.КодСотрудника = с.КодСотрудника
                JOIN ФизическиеЛица фл_сот ON с.КодФизическогоЛица = фл_сот.КодФизическогоЛица
                JOIN Услуги ус ON з.КодУслуги = ус.КодУслуги
                WHERE з.КодКлиента = %s
            """

            params = [client_id]

            if filters:
                if 'status' in filters and filters['status'] != 'все':
                    query += " AND з.Статус = %s"
                    params.append(filters['status'])

                if 'date_from' in filters:
                    query += " AND з.ДатаЗаписи >= %s"
                    params.append(filters['date_from'])

                if 'date_to' in filters:
                    query += " AND з.ДатаЗаписи <= %s"
                    params.append(filters['date_to'])

            query += " ORDER BY з.ДатаЗаписи DESC, з.ВремяНачала DESC"

            result = execute_query(query, params, fetchall=True)
            return result

        except Exception as e:
            print(f"[ERROR get_by_client_with_filters] {e}")
            import traceback
            traceback.print_exc()
            return []

    @staticmethod
    def update_status(booking_id, status):
        """
        Обновить статус записи
        """
        try:
            print(f"[DEBUG] Обновление статуса записи {booking_id} на '{status}'")

            query = "UPDATE Записи SET Статус = %s WHERE КодЗаписи = %s"
            result = execute_query(query, (status, booking_id), commit=True)

            print(f"[DEBUG] Статус записи {booking_id} обновлен на '{status}'")
            return True

        except Exception as e:
            print(f"[ERROR] Ошибка обновления статуса записи {booking_id}: {e}")
            import traceback
            traceback.print_exc()
            return False

    @staticmethod
    def delete(booking_id):
        """Удаление записи"""
        try:
            query = "DELETE FROM Записи WHERE КодЗаписи = %s"
            execute_query(query, (booking_id,), commit=True)
            return True
        except Exception as e:
            print(f"[ERROR delete] {e}")
            return False

    @staticmethod
    def get_all():
        query = """
        SELECT z.*, 
               f1.Фамилия as Клиент_Фамилия, f1.Имя as Клиент_Имя, f1.Отчество as Клиент_Отчество,
               f2.Фамилия as Сотрудник_Фамилия, f2.Имя as Сотрудник_Имя, f2.Отчество as Сотрудник_Отчество,
               u.НазваниеУслуги,
               (SELECT т.НомерТелефона FROM Телефоны т 
                WHERE т.КодФизическогоЛица = k.КодФизическогоЛица 
                AND т.Основной = TRUE LIMIT 1) as ТелефонКлиента,
               (SELECT т.НомерТелефона FROM Телефоны т 
                WHERE т.КодФизическогоЛица = s.КодФизическогоЛица 
                AND т.Основной = TRUE LIMIT 1) as ТелефонСотрудника,
               TIME_FORMAT(z.ВремяНачала, '%H:%i') as ВремяНачала_форматированное,
               TIME_FORMAT(z.ВремяОкончания, '%H:%i') as ВремяОкончания_форматированное
        FROM Записи z
        JOIN Клиенты k ON z.КодКлиента = k.КодКлиента
        JOIN ФизическиеЛица f1 ON k.КодФизическогоЛица = f1.КодФизическогоЛица
        JOIN Сотрудники s ON z.КодСотрудника = s.КодСотрудника
        JOIN ФизическиеЛица f2 ON s.КодФизическогоЛица = f2.КодФизическогоЛица
        JOIN Услуги u ON z.КодУслуги = u.КодУслуги
        ORDER BY z.ДатаЗаписи DESC, z.ВремяНачала DESC
        """
        result = execute_query(query, fetchall=True)

        # Заменяем исходные значения времени на отформатированные
        for booking in result:
            if 'ВремяНачала_форматированное' in booking:
                booking['ВремяНачала'] = booking['ВремяНачала_форматированное']
            if 'ВремяОкончания_форматированное' in booking:
                booking['ВремяОкончания'] = booking['ВремяОкончания_форматированное']

        return result

    @staticmethod
    def get_by_client(client_id):
        query = """
        SELECT z.*, 
               f2.Фамилия as Сотрудник_Фамилия, f2.Имя as Сотрудник_Имя, f2.Отчество as Сотрудник_Отчество,
               u.НазваниеУслуги,
               (SELECT т.НомерТелефона FROM Телефоны т 
                WHERE т.КодФизическогоЛица = s.КодФизическогоЛица 
                AND т.Основной = TRUE LIMIT 1) as ТелефонСотрудника
        FROM Записи z
        JOIN Сотрудники s ON z.КодСотрудника = s.КодСотрудника
        JOIN ФизическиеЛица f2 ON s.КодФизическогоЛица = f2.КодФизическогоЛица
        JOIN Услуги u ON z.КодУслуги = u.КодУслуги
        WHERE z.КодКлиента = %s
        ORDER BY z.ДатаЗаписи DESC, z.ВремяНачала DESC
        """
        return execute_query(query, (client_id,), fetchall=True)

    @staticmethod
    def get_by_employee(employee_id):
        query = """
        SELECT z.*, 
               f1.Фамилия as Клиент_Фамилия, f1.Имя as Клиент_Имя, f1.Отчество as Клиент_Отчество,
               u.НазваниеУслуги,
               (SELECT т.НомерТелефона FROM Телефоны т 
                WHERE т.КодФизическогоЛица = k.КодФизическогоЛица 
                AND т.Основной = TRUE LIMIT 1) as ТелефонКлиента
        FROM Записи z
        JOIN Клиенты k ON z.КодКлиента = k.КодКлиента
        JOIN ФизическиеЛица f1 ON k.КодФизическогоЛица = f1.КодФизическогоЛица
        JOIN Услуги u ON z.КодУслуги = u.КодУслуги
        WHERE z.КодСотрудника = %s
        ORDER BY z.ДатаЗаписи, z.ВремяНачала
        """
        return execute_query(query, (employee_id,), fetchall=True)

    @staticmethod
    def get_today_by_employee(employee_id, date=None):
        """Получает записи сотрудника на конкретную дату (по умолчанию сегодня)"""
        if date is None:
            date = date.today()

        query = """
            SELECT 
                з.*,
                ус.НазваниеУслуги,
                фл.Фамилия as ФамилияКлиента,
                фл.Имя as ИмяКлиента
            FROM Записи з
            JOIN Услуги ус ON з.КодУслуги = ус.КодУслуги
            JOIN Клиенты кл ON з.КодКлиента = кл.КодКлиента
            JOIN ФизическиеЛица фл ON кл.КодФизическогоЛица = фл.КодФизическогоЛица
            WHERE з.КодСотрудника = %s 
            AND з.ДатаЗаписи = %s
            ORDER BY з.ВремяНачала ASC
            """
        return execute_query(query, (employee_id, date), fetchall=True)

    @staticmethod
    def check_time_availability(employee_id, booking_date, start_time):
        query = """
        SELECT * FROM Записи 
        WHERE КодСотрудника = %s 
        AND ДатаЗаписи = %s 
        AND ВремяНачала = %s
        AND Статус IN ('ожидание', 'подтверждено')
        """
        return execute_query(query, (employee_id, booking_date, start_time), fetchone=True)

    @staticmethod
    def get_by_employee_and_period(employee_id, start_date, end_date):
        """Получает записи сотрудника за период"""
        query = """
            SELECT 
                з.*,
                ус.НазваниеУслуги,
                фл.Фамилия as ФамилияКлиента,
                фл.Имя as ИмяКлиента
            FROM Записи з
            JOIN Услуги ус ON з.КодУслуги = ус.КодУслуги
            JOIN Клиенты кл ON з.КодКлиента = кл.КодКлиента
            JOIN ФизическиеЛица фл ON кл.КодФизическогоЛица = фл.КодФизическогоЛица
            WHERE з.КодСотрудника = %s 
            AND з.ДатаЗаписи BETWEEN %s AND %s
            ORDER BY з.ДатаЗаписи ASC, з.ВремяНачала ASC
            """
        return execute_query(query, (employee_id, start_date, end_date), fetchall=True)

# Модель Телефоны
class Телефоны:
    @staticmethod
    def create(phone_number, person_id, phone_type_id=1, is_primary=True):
        query = """
        INSERT INTO Телефоны (НомерТелефона, КодФизическогоЛица, КодТипаТелефона, Основной)
        VALUES (%s, %s, %s, %s)
        """
        return execute_query(query, (phone_number, person_id, phone_type_id, is_primary), commit=True)

    @staticmethod
    def get_by_phone_number(phone_number):
        """Найти телефон по номеру"""
        query = """
            SELECT * FROM Телефоны 
            WHERE НомерТелефона = %s
            """
        return execute_query(query, (phone_number,), fetchone=True)
# Модель ТипыТелефонов (добавьте после существующих классов)
# Модель ТипыТелефонов
class ТипыТелефонов:
    @staticmethod
    def get_all():
        """Получить все типы телефонов"""
        query = "SELECT * FROM ТипыТелефонов ORDER BY КодТипаТелефона"
        return execute_query(query, fetchall=True)

    @staticmethod
    def get_by_id(type_id):
        """Получить тип телефона по ID"""
        query = "SELECT * FROM ТипыТелефонов WHERE КодТипаТелефона = %s"
        return execute_query(query, (type_id,), fetchone=True)

    @staticmethod
    def create(name, description=None):
        """Создать новый тип телефона"""
        query = """
        INSERT INTO ТипыТелефонов (НазваниеТипа, Описание)
        VALUES (%s, %s)
        """
        return execute_query(query, (name, description), commit=True)

    @staticmethod
    def update(type_id, name, description=None):
        """Обновить тип телефона"""
        query = """
        UPDATE ТипыТелефонов 
        SET НазваниеТипа = %s, Описание = %s
        WHERE КодТипаТелефона = %s
        """
        return execute_query(query, (name, description, type_id), commit=True)

    @staticmethod
    def delete(type_id):
        """Удалить тип телефона"""
        query = "DELETE FROM ТипыТелефонов WHERE КодТипаТелефона = %s"
        return execute_query(query, (type_id,), commit=True)

    @staticmethod
    def get_default():
        """Получить тип телефона по умолчанию (мобильный)"""
        query = """
        SELECT * FROM ТипыТелефонов 
        WHERE НазваниеТипа LIKE '%мобил%' 
        OR НазваниеТипа LIKE '%сотов%'
        OR НазваниеТипа LIKE '%mobile%'
        LIMIT 1
        """
        result = execute_query(query, fetchone=True)
        if result:
            return result

        # Если не нашли, возвращаем первый тип
        query = "SELECT * FROM ТипыТелефонов ORDER BY КодТипаТелефона LIMIT 1"
        return execute_query(query, fetchone=True)

    @staticmethod
    def get_by_name(name):
        """Получить тип телефона по названию"""
        query = "SELECT * FROM ТипыТелефонов WHERE НазваниеТипа = %s"
        return execute_query(query, (name,), fetchone=True)

    @staticmethod
    def get_active():
        """Получить активные типы телефонов"""
        query = """
        SELECT * FROM ТипыТелефонов 
        WHERE Статус = 'активен' OR Статус IS NULL
        ORDER BY НазваниеТипа
        """
        return execute_query(query, fetchall=True)

    @staticmethod
    def check_exists(name):
        """Проверить существование типа телефона по названию"""
        query = "SELECT COUNT(*) as count FROM ТипыТелефонов WHERE НазваниеТипа = %s"
        result = execute_query(query, (name,), fetchone=True)
        return result and result['count'] > 0

    @staticmethod
    def get_types_with_counts():
        """Получить типы телефонов с количеством телефонов каждого типа"""
        query = """
        SELECT 
            тт.КодТипаТелефона,
            тт.НазваниеТипа,
            COUNT(т.КодТелефона) as количество_телефонов
        FROM ТипыТелефонов тт
        LEFT JOIN Телефоны т ON тт.КодТипаТелефона = т.КодТипаТелефона
        GROUP BY тт.КодТипаТелефона, тт.НазваниеТипа
        ORDER BY тт.НазваниеТипа
        """
        return execute_query(query, fetchall=True)
# Утилитные функции
def get_user_role(person_id):
    """Определяет роль пользователя (клиент, сотрудник, администратор)"""
    result = {
        'is_client': False,
        'is_employee': False,
        'is_admin': False,  # ← Добавляем флаг администратора
        'client_id': None,
        'employee_id': None
    }

    # Проверяем клиента
    query = "SELECT КодКлиента FROM Клиенты WHERE КодФизическогоЛица = %s"
    client = execute_query(query, (person_id,), fetchone=True)
    if client:
        result['is_client'] = True
        result['client_id'] = client['КодКлиента']

    # Проверяем сотрудника и администратора
    query = """
    SELECT 
        e.КодСотрудника,
        p.НазваниеДолжности,
        CASE 
            WHEN p.НазваниеДолжности LIKE '%админ%' OR 
                 p.НазваниеДолжности LIKE '%руковод%' OR
                 p.НазваниеДолжности LIKE '%администратор%' OR
                 p.НазваниеДолжности LIKE '%менеджер%' OR
                 e.КодСотрудника = 1  -- или первый сотрудник считается админом
            THEN TRUE 
            ELSE FALSE 
        END as является_администратором
    FROM Сотрудники e
    JOIN Должности p ON e.КодДолжности = p.КодДолжности
    WHERE e.КодФизическогоЛица = %s
    """
    employee = execute_query(query, (person_id,), fetchone=True)

    if employee:
        result['is_employee'] = True
        result['employee_id'] = employee['КодСотрудника']
        result['is_admin'] = bool(employee['является_администратором'])

    return result

def get_statistics():
    """Получает статистику для админ-панели"""
    stats = {}

    try:
        # Общее количество клиентов
        query = "SELECT COUNT(*) as count FROM Клиенты"
        result = execute_query(query, fetchone=True)
        stats['total_clients'] = result['count'] if result else 0

        # Общее количество сотрудников
        query = "SELECT COUNT(*) as count FROM Сотрудники"
        result = execute_query(query, fetchone=True)
        stats['total_employees'] = result['count'] if result else 0

        # Общее количество услуг
        query = "SELECT COUNT(*) as count FROM Услуги WHERE Активна = TRUE"
        result = execute_query(query, fetchone=True)
        stats['total_services'] = result['count'] if result else 0

        # Записи на сегодня
        query = """
        SELECT COUNT(*) as count FROM Записи 
        WHERE ДатаЗаписи = CURDATE() AND Статус IN ('ожидание', 'подтверждено')
        """
        result = execute_query(query, fetchone=True)
        stats['today_bookings'] = result['count'] if result else 0

        # Ожидающие подтверждения записи
        query = "SELECT COUNT(*) as count FROM Записи WHERE Статус = 'ожидание'"
        result = execute_query(query, fetchone=True)
        stats['pending_bookings'] = result['count'] if result else 0

        # Выручка за сегодня
        query = """
        SELECT SUM(ИтоговаяСтоимость) as total FROM Записи 
        WHERE ДатаЗаписи = CURDATE() AND Статус = 'выполнено'
        """
        result = execute_query(query, fetchone=True)
        stats['revenue_today'] = float(result['total']) if result and result['total'] else 0

    except Exception as e:
        print(f"Ошибка при получении статистики: {e}")

    return stats


def get_available_times(employee_id, service_id, booking_date):
    """Получает доступные времена для записи"""
    # Получаем услугу для определения длительности
    service = Услуги.get_by_id(service_id)
    if not service:
        return []

    # Преобразуем дату
    from datetime import datetime
    booking_date_obj = datetime.strptime(booking_date, '%Y-%m-%d').date()

    # Предполагаем рабочий день 9:00-18:00 если нет графика
    start_time = "09:00"
    end_time = "18:00"

    # Генерируем доступные времена каждые 30 минут
    available_times = []

    for hour in range(9, 18):  # с 9 до 18 часов
        for minute in [0, 30]:  # каждые 30 минут
            time_str = f"{hour:02d}:{minute:02d}"

            # Проверяем, не занято ли это время
            existing = Записи.check_time_availability(employee_id, booking_date, time_str)
            if not existing:
                available_times.append(time_str)

    return available_times[:10]  # Возвращаем первые 10 доступных времен


# Инициализация базы данных (не создает пользователей, только проверяет)
def check_database():
    """Проверка подключения к базе данных"""
    try:
        connection = get_db()
        cursor = connection.cursor(dictionary=True)

        # Проверяем таблицы
        cursor.execute("SHOW TABLES")
        tables = [list(t.values())[0] for t in cursor.fetchall()]

        print("✅ База данных подключена")
        print(f"📊 Таблиц в базе: {len(tables)}")

        # Проверяем пользователей
        cursor.execute("SELECT COUNT(*) as count FROM ФизическиеЛица")
        users_count = cursor.fetchone()['count']
        print(f"👥 Пользователей: {users_count}")

        # Показываем доступные логины
        if users_count > 0:
            cursor.execute("SELECT Email, Фамилия, Имя FROM ФизическиеЛица LIMIT 5")
            users = cursor.fetchall()
            print("\n📋 Доступные для входа пользователи:")
            for user in users:
                print(f"   📧 {user['Email']} - {user['Фамилия']} {user['Имя']}")

            if users_count > 5:
                print(f"   ... и еще {users_count - 5} пользователей")

        cursor.close()
        return True

    except Exception as e:
        print(f"❌ Ошибка проверки базы данных: {e}")
        return False