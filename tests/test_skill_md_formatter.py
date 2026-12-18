"""
Модульные тесты для навыка .agents/skills/report_generation/md_formatter.py.
"""

import os
import sys
import tempfile
import unittest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPORT_SKILL_DIR = os.path.join(PROJECT_ROOT, ".agents", "skills", "report_generation")
if REPORT_SKILL_DIR not in sys.path:
    sys.path.insert(0, REPORT_SKILL_DIR)

from md_formatter import (
    build_latex_formula_block,
    dict_to_hierarchical_list,
    save_formatted_report,
    strip_markdown_tables,
    verify_report_compliance,
)


class TestSkillMdFormatter(unittest.TestCase):
    """Тестирование форматирования отчетов, защиты LaTeX и удаления таблиц."""

    def test_preserves_latex_abs_pipes_while_checking_and_cleaning(self):
        """Символы модуля |...| внутри $...$ и $$...$$ сохраняются и проходят проверку."""
        raw = (
            "# Раздел статистики\n\n"
            "Формула Граббса:\n\n"
            "$$G_{calc} = \\frac{|\\bar{y} - x|}{s}$$\n\n"
            "В строке также допустим модуль $|a - b|$.\n"
        )
        cleaned = strip_markdown_tables(raw)
        self.assertIn(r"|\bar{y} - x|", cleaned)
        self.assertIn("$|a - b|$", cleaned)

        check = verify_report_compliance(cleaned)
        self.assertTrue(check["is_valid"])
        self.assertEqual(check["pipe_characters_found"], 0)
        self.assertTrue(check["latex_delimiters_balanced"])
        self.assertEqual(check["latex_blocks_count"], 1)

    def test_table_with_math_and_orphan_pipe_lines(self):
        """Таблицы с формулами и одиночные строки с | преобразуются без потери данных."""
        raw = (
            "| Показатель | Значение |\n"
            "| :--- | :--- |\n"
            "| $|a - b|$ | 0.05 |\n\n"
            "| Одиночная строка без разделителя |\n"
            "Случайный символ | в тексте\n"
            "<table><tr><td>HTML</td></tr></table>\n"
        )
        cleaned = strip_markdown_tables(raw)
        self.assertIn("**Показатель**: $|a - b|$", cleaned)
        self.assertIn("**Значение**: 0.05", cleaned)
        self.assertIn("Одиночная строка без разделителя", cleaned)
        self.assertIn("Случайный символ / в тексте", cleaned)
        self.assertNotIn("<table>", cleaned)

        check = verify_report_compliance(cleaned)
        self.assertTrue(check["is_valid"])

    def test_unbalanced_latex_and_pipes_outside_math_fail_check(self):
        """Несбалансированный блок $$ или табличный | вне формул проваливают проверку."""
        bad_pipes = "Колонка 1 | Колонка 2"
        self.assertFalse(verify_report_compliance(bad_pipes)["is_valid"])

        unbalanced_latex = "$$a + b = c"
        check = verify_report_compliance(unbalanced_latex)
        self.assertFalse(check["is_valid"])
        self.assertFalse(check["latex_delimiters_balanced"])

    def test_builders_and_save_report(self):
        """Проверка генераторов списков, формульных блоков и сохранения в файл."""
        block = build_latex_formula_block(
            "Критерий Кохрена",
            "C = \\frac{s_{\\max}^2}{\\sum s_i^2}",
            {"s_{\\max}^2": "максимальная дисперсия"},
            "0.40",
        )
        nested = dict_to_hierarchical_list({"уровень_1": [{"серия": 1, "a": 0.12}]})
        combined = f"{block}\n\n{nested}"

        with tempfile.TemporaryDirectory() as tmp_dir:
            path = save_formatted_report(combined, output_dir=tmp_dir)
            self.assertTrue(os.path.exists(path))
            with open(path, "r", encoding="utf-8") as f:
                content = f.read()
            self.assertTrue(verify_report_compliance(content)["is_valid"])


if __name__ == "__main__":
    unittest.main()
