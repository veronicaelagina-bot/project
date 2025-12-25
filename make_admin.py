import mysql.connector


def make_admin():
    try:
        connection = mysql.connector.connect(
            host="127.0.0.1",
            user="root",
            password="nika1234",
            database="beauty_salon",
            port=3306
        )

        cursor = connection.cursor(dictionary=True)

        print("👑 Назначение администратора\n")

        # Показываем всех сотрудников
        cursor.execute("""
            SELECT e.КодСотрудника, f.Фамилия, f.Имя, f.Email, p.НазваниеДолжности
            FROM Сотрудники e
            JOIN ФизическиеЛица f ON e.КодФизическогоЛица = f.КодФизическогоЛица
            JOIN Должности p ON e.КодДолжности = p.КодДолжности
            ORDER BY f.Фамилия, f.Имя
        """)

        employees = cursor.fetchall()

        print("Доступные сотрудники:")
        print("-" * 50)
        for i, emp in enumerate(employees, 1):
            print(f"{i}. {emp['Фамилия']} {emp['Имя']} - {emp['НазваниеДолжности']} ({emp['Email']})")

        print("\n" + "-" * 50)
        choice = input("\nВведите номер сотрудника для назначения администратором: ")

        try:
            choice_num = int(choice) - 1
            if 0 <= choice_num < len(employees):
                selected = employees[choice_num]

                # Обновляем должность на администратора
                cursor.execute("SELECT КодДолжности FROM Должности WHERE НазваниеДолжности LIKE '%админ%' LIMIT 1")
                admin_position = cursor.fetchone()

                if not admin_position:
                    # Создаем должность администратора
                    cursor.execute("""
                        INSERT INTO Должности (НазваниеДолжности, Описание, ДиапазонЗарплаты)
                        VALUES ('Администратор', 'Главный администратор системы', '50000-90000')
                    """)
                    admin_position_id = cursor.lastrowid
                else:
                    admin_position_id = admin_position['КодДолжности']

                # Обновляем сотрудника
                cursor.execute("""
                    UPDATE Сотрудники 
                    SET КодДолжности = %s 
                    WHERE КодСотрудника = %s
                """, (admin_position_id, selected['КодСотрудника']))

                connection.commit()

                print(f"\n✅ {selected['Фамилия']} {selected['Имя']} назначен администратором!")
                print(f"   Email для входа: {selected['Email']}")

            else:
                print("❌ Неверный номер")
        except ValueError:
            print("❌ Введите число")

        cursor.close()
        connection.close()

    except Exception as e:
        print(f"Ошибка: {e}")


if __name__ == "__main__":
    make_admin()