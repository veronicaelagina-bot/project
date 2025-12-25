import mysql.connector

try:
    connection = mysql.connector.connect(
        host="127.0.0.1",
        user="root",
        password="nika1234",
        database="beauty_salon",
        port=3306
    )

    cursor = connection.cursor(dictionary=True)

    # Проверяем таблицы
    cursor.execute("SHOW TABLES")
    tables = cursor.fetchall()

    print("Таблицы в базе данных beauty_salon:")
    for table in tables:
        print(f"  - {list(table.values())[0]}")

    # Проверяем пользователей
    cursor.execute("SELECT * FROM ФизическиеЛица")
    users = cursor.fetchall()

    print(f"\nПользователей в системе: {len(users)}")

    # Проверяем хеши паролей
    for user in users:
        print(f"\nПользователь: {user['Фамилия']} {user['Имя']}")
        print(f"Email: {user['Email']}")
        print(f"Пароль (хеш): {user['Пароль'][:50]}...")

    cursor.close()
    connection.close()

except Exception as e:
    print(f"Ошибка: {e}")
    print("\nВозможные проблемы:")
    print("1. База данных 'beauty_salon' не существует")
    print("2. Неправильные учетные данные MySQL")
    print("3. MySQL сервер не запущен")