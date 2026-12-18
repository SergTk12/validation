"""
Модуль сохранения и валидации финального отчета.

Требование AGENTS.md:
Строгое архитектурное ограничение: в финальном документе не использовать таблицы.
Формат вывода: документ .md с сохранением в reports/validation_report_YYYYMMDD_HHMMSS.md.
"""

import os
import sys
from datetime import datetime

_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_REPORT_SKILL_DIR = os.path.join(_PROJECT_ROOT, ".agents", "skills", "report_generation")
if _REPORT_SKILL_DIR not in sys.path:
    sys.path.insert(0, _REPORT_SKILL_DIR)

from md_formatter import strip_markdown_tables


def validate_and_clean_report_no_tables(content: str) -> str:
    """
    Проверяет текст отчета на отсутствие таблиц Markdown (с сохранением формул LaTeX).
    Делегирует очистку каноническому модулю `md_formatter.strip_markdown_tables`.
    """
    return strip_markdown_tables(content)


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
