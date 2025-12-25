# Временный скрипт для проверки дубликатов
import re

with open('app.py', 'r', encoding='utf-8') as f:
    content = f.read()

# Найти все определения функций с декораторами @app.route
pattern = r'@app\.route\([^)]+\)\s*\n.*?\s*def\s+(\w+)'
matches = re.findall(pattern, content, re.DOTALL)

print("Найденные функции:")
for i, func in enumerate(matches):
    print(f"{i+1}. {func}")

# Найти дубликаты
from collections import Counter
counter = Counter(matches)
duplicates = [func for func, count in counter.items() if count > 1]

if duplicates:
    print("\n⚠️  ДУБЛИКАТЫ:")
    for func in duplicates:
        print(f"  - {func}")
else:
    print("\n✅ Дубликатов не найдено")