import mysql.connector
from werkzeug.security import generate_password_hash


def fix_passwords():
    try:
        connection = mysql.connector.connect(
            host="127.0.0.1",
            user="root",
            password="nika1234",
            database="beauty_salon",
            port=3306
        )

        cursor = connection.cursor(dictionary=True)

        # Получаем всех пользователей
        cursor.execute("SELECT КодФизическогоЛица, Пароль FROM ФизическиеЛица")
        users = cursor.fetchall()

        updated_count = 0

        for user in users:
            password = user['Пароль']

            # Проверяем, не хеширован ли уже пароль
            if not password.startswith('pbkdf2:'):
                # Хешируем пароль
                hashed_password = generate_password_hash(password)

                # Обновляем в базе данных
                update_query = "UPDATE ФизическиеЛица SET Пароль = %s WHERE КодФизическогоЛица = %s"
                cursor.execute(update_query, (hashed_password, user['КодФизическогоЛица']))
                updated_count += 1
                print(f"Обновлен пароль для пользователя ID: {user['КодФизическогоЛица']}")

        connection.commit()
        cursor.close()
        connection.close()

        print(f"\nОбновлено {updated_count} паролей")
        print("\nТеперь пароли хешированы. Можно входить с теми же паролями:")
        print("admin@salon.ru / admin123")
        print("client@salon.ru / пароль123")
        print("employee@salon.ru / пароль123")

    except Exception as e:
        print(f"Ошибка: {e}")


if __name__ == "__main__":
    fix_passwords()