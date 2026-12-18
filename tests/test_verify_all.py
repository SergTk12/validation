"""
Интеграционный тест скрипта верификации Excel-книги verify_all.py.
"""

import os
import unittest

import verify_all


PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestVerifyAllWorkbook(unittest.TestCase):
    """Проверка соответствия книги data/std_fum.xlsx формулам SymPy из normative_formulas.md."""

    def test_verify_std_fum_workbook(self):
        """Независимая верификация листов Конц_раств, Неопр_раств и Неопр_проба через SymPy."""
        workbook_path = os.path.join(PROJECT_ROOT, "data", "std_fum.xlsx")
        formulas_path = os.path.join(PROJECT_ROOT, "references", "normative_formulas.md")
        rm_yaml_path = os.path.join(PROJECT_ROOT, "references", "rm.yaml")

        verify_all.verify_workbook(
            workbook_path=workbook_path,
            formulas_path=formulas_path,
            rm_yaml_path=rm_yaml_path,
            delta_t=5.0,
        )


if __name__ == "__main__":
    unittest.main()
