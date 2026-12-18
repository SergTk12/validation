"""
Тесты для модуля reporter: проверка запрета таблиц в Markdown и сохранения отчетов.
"""

import os
import tempfile
import unittest
from src.utils.reporter import validate_and_clean_report_no_tables, save_validation_report


class TestReporter(unittest.TestCase):
    """Тестирование соблюдения архитектурного ограничения AGENTS.md (отсутствие таблиц)."""

    def test_table_conversion_to_bullet_points(self):
        """
        Проверяет, что случайно сгенерированная markdown-таблица
        преобразуется в структурированный список без символов '|'.
        """
        table_markdown = (
            "# Отчет о валидации\n\n"
            "## Уровни испытаний\n"
            "| Уровень | Диапазон, мкг/кг | Обоснование |\n"
            "| :--- | :--- | :--- |\n"
            "| Нижний | 1.0 - 1.5 | По СТБ ИСО 5725-1 |\n"
            "| Средний | 20.0 - 30.0 | Середина диапазона |\n"
            "| Верхний | 37.5 - 45.0 | 75-90% от C_max |\n\n"
            "Текст после таблицы."
        )

        cleaned = validate_and_clean_report_no_tables(table_markdown)
        
        # В результирующем тексте не должно остаться строк таблицы с разделителями '|'
        self.assertNotIn("| :--- |", cleaned)
        self.assertNotIn("| Нижний |", cleaned)
        
        # Данные таблицы должны быть сохранены в виде списков
        self.assertIn("**Уровень**: Нижний", cleaned)
        self.assertIn("**Диапазон, мкг/кг**: 1.0 - 1.5", cleaned)
        self.assertIn("**Обоснование**: По СТБ ИСО 5725-1", cleaned)

    def test_preserves_latex_pipes_in_reporter(self):
        """Проверка, что validate_and_clean_report_no_tables сохраняет модуль |...| в LaTeX."""
        md = "# Формула\n\n$$s = \\frac{|a - b|}{\\sqrt{2}}$$\n"
        cleaned = validate_and_clean_report_no_tables(md)
        self.assertIn("|a - b|", cleaned)

    def test_save_report(self):
        """Проверка физического сохранения файла отчета."""
        sample_report = (
            "# Отчет по валидации методики ИФА\n\n"
            "- Дата: 2026-09-20\n"
            "- Метод: ИФА Афлатоксин B1\n"
            "- Статус: Верифицировано\n"
        )
        with tempfile.TemporaryDirectory() as tmp_dir:
            saved_path = save_validation_report(sample_report, output_dir=tmp_dir)
            self.assertTrue(os.path.exists(saved_path))
            self.assertTrue(saved_path.endswith(".md"))


if __name__ == "__main__":
    unittest.main()
