import mysql.connector


def check_admins():
    try:
        connection = mysql.connector.connect(
            host="127.0.0.1",
            user="root",
            password="nika1234",
            database="beauty_salon",
            port=3306
        )

        cursor = connection.cursor(dictionary=True)

        print("👑 Поиск администраторов в системе:\n")

        # Находим всех сотрудников и их должности
        cursor.execute("""
            SELECT 
                f.КодФизическогоЛица,
                f.Фамилия,
                f.Имя,
                f.Email,
                e.КодСотрудника,
                p.НазваниеДолжности,
                CASE 
                    WHEN p.НазваниеДолжности LIKE '%админ%' THEN '✅ АДМИНИСТРАТОР'
                    WHEN p.НазваниеДолжности LIKE '%руковод%' THEN '✅ РУКОВОДИТЕЛЬ'
                    ELSE '👤 СОТРУДНИК'
                END as Статус
            FROM ФизическиеЛица f
            JOIN Сотрудники e ON f.КодФизическогоЛица = e.КодФизическогоЛица
            JOIN Должности p ON e.КодДолжности = p.КодДолжности
            ORDER BY 
                CASE 
                    WHEN p.НазваниеДолжности LIKE '%админ%' THEN 1
                    WHEN p.НазваниеДолжности LIKE '%руковод%' THEN 2
                    ELSE 3
                END,
                f.Фамилия, f.Имя
        """)

        employees = cursor.fetchall()

        print("=" * 80)
        print(f"{'ФИО':<30} {'Email':<25} {'Должность':<20} {'Статус':<15}")
        print("=" * 80)

        admins_found = 0
        for emp in employees:
            print(
                f"{emp['Фамилия']} {emp['Имя']:<25} {emp['Email']:<25} {emp['НазваниеДолжности']:<20} {emp['Статус']:<15}")
            if 'АДМИНИСТРАТОР' in emp['Статус'] or 'РУКОВОДИТЕЛЬ' in emp['Статус']:
                admins_found += 1

        print("=" * 80)
        print(f"\n✅ Найдено администраторов/руководителей: {admins_found}")
        print(f"👤 Всего сотрудников: {len(employees)}")

        if admins_found == 0:
            print("\n⚠️  Администраторы не найдены!")
            print("   Для создания администратора выполните:")
            print("   python create_admin.py")

        cursor.close()
        connection.close()

    except Exception as e:
        print(f"Ошибка: {e}")


if __name__ == "__main__":
    check_admins()