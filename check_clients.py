import models


def check_clients():
    print("🔍 Проверка клиентов в базе данных:")
    print("=" * 50)

    try:
        # Получаем клиентов через модель
        clients = models.Клиенты.get_all()
        print(f"✅ Количество клиентов из модели: {len(clients) if clients else 0}")

        if clients:
            print("\n📋 Первые 5 клиентов:")
            print("-" * 40)
            for i, client in enumerate(clients[:5], 1):
                print(f"Клиент #{i}:")
                for key, value in client.items():
                    print(f"  {key}: {value}")
                print("-" * 40)
        else:
            print("\n❌ Клиенты не найдены через модель")

            # Проверим прямо через SQL
            print("\n🔍 Проверка через прямой SQL запрос:")
            connection = models.get_db()
            cursor = connection.cursor(dictionary=True)

            # Проверяем таблицу Клиенты
            cursor.execute("SELECT COUNT(*) as count FROM Клиенты")
            result = cursor.fetchone()
            print(f"Клиенты в таблице: {result['count']}")

            # Проверяем таблицу ФизическиеЛица
            cursor.execute("SELECT COUNT(*) as count FROM ФизическиеЛица")
            result = cursor.fetchone()
            print(f"Физические лица: {result['count']}")

            # Покажем первые 5 клиентов
            cursor.execute("""
                SELECT c.*, f.Фамилия, f.Имя, f.Отчество, f.Email
                FROM Клиенты c
                JOIN ФизическиеЛица f ON c.КодФизическогоЛица = f.КодФизическогоЛица
                LIMIT 5
            """)
            clients_raw = cursor.fetchall()

            if clients_raw:
                print("\n📋 Необработанные клиенты из SQL:")
                for client in clients_raw:
                    print(client)

            cursor.close()

    except Exception as e:
        print(f"❌ Ошибка: {e}")


if __name__ == "__main__":
    check_clients()