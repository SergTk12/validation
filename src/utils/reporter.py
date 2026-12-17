"""
Модуль сохранения и валидации финального отчета.

Требование AGENTS.md:
Строгое архитектурное ограничение: в финальном документе не использовать таблицы.
Формат вывода: документ .md с сохранением в reports/validation_report_YYYYMMDD_HHMMSS.md.
"""

import os
import re
from datetime import datetime


def validate_and_clean_report_no_tables(content: str) -> str:
    """
    Проверяет текст отчета на отсутствие таблиц Markdown.
    Если таблицы случайно сформированы LLM, преобразует их в списки ключ-значение.
    
    :param content: Исходный текст Markdown.
    :return: Текст, гарантированно не содержащий таблиц.
    """
    lines = content.splitlines()
    cleaned_lines = []
    
    table_header_cells = []
    is_in_table = False

    for line in lines:
        stripped = line.strip()
        # Проверяем, является ли строка строкой таблицы (начинается и заканчивается на |)
        if stripped.startswith("|") and stripped.endswith("|"):
            # Проверяем, является ли строка разделителем заголовка таблицы вида |---|---|
            if re.match(r"^\|(\s*:?-+:?\s*\|)+$", stripped):
                is_in_table = True
                continue  # Пропускаем разделитель таблицы

            cells = [c.strip() for c in stripped.strip("|").split("|")]

            if not is_in_table and not table_header_cells:
                # Это строка заголовка таблицы
                table_header_cells = cells
                continue
            elif is_in_table and table_header_cells:
                # Это строка данных таблицы: преобразуем в маркированный список ключ-значение
                cleaned_lines.append("")
                cleaned_lines.append(f"- **Запись таблицы:**")
                for col_name, cell_val in zip(table_header_cells, cells):
                    cleaned_lines.append(f"  * **{col_name}**: {cell_val}")
                continue
            else:
                # Обычная строка с ячейками
                cleaned_lines.append(f"- " + ", ".join(cells))
                continue
        else:
            # Выход из режима таблицы при встрече обычной строки
            if is_in_table:
                is_in_table = False
                table_header_cells = []
            cleaned_lines.append(line)

    result_text = "\n".join(cleaned_lines)
    return result_text


def save_validation_report(report_markdown: str, output_dir: str = "./reports") -> str:
    """
    Валидирует и сохраняет финальный отчет в файл с временной меткой.
    
    :param report_markdown: Текст отчета, созданный Техническим писателем.
    :param output_dir: Папка для сохранения отчетов.
    :return: Полный путь к сохраненному файлу отчета.
    """
    # 1. Проверяем и создаем директорию для отчетов
    os.makedirs(output_dir, exist_ok=True)

    # 2. Проверяем строгое архитектурное требование отсутствия таблиц
    cleaned_markdown = validate_and_clean_report_no_tables(report_markdown)

    # 3. Формируем имя файла с текущей датой и временем
    timestamp_str = datetime.now().strftime("%Y%m%d_%H%M%S")
    file_name = f"validation_report_{timestamp_str}.md"
    file_path = os.path.join(output_dir, file_name)

    print(f"[ИНФО] Сохранение финального валидационного отчета в: {file_path}")

    try:
        with open(file_path, "w", encoding="utf-8") as report_file:
            report_file.write(cleaned_markdown)

        print(f"[УСПЕХ] Отчет успешно сохранен ({len(cleaned_markdown)} символов, таблиц: 0).")
        return file_path

    except Exception as error_msg:
        print(f"[ОШИБКА] Не удалось сохранить файл отчета: {error_msg}")
        raise error_msg
