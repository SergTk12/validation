"""
Модульные тесты для навыка .agents/skills/data_simulation/matrix_generator.py.
"""

import os
import sys
import unittest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SIM_SKILL_DIR = os.path.join(PROJECT_ROOT, ".agents", "skills", "data_simulation")
MATH_SKILL_DIR = os.path.join(PROJECT_ROOT, ".agents", "skills", "metrology_math")
REPORT_SKILL_DIR = os.path.join(PROJECT_ROOT, ".agents", "skills", "report_generation")
for p in (SIM_SKILL_DIR, MATH_SKILL_DIR, REPORT_SKILL_DIR):
    if p not in sys.path:
        sys.path.insert(0, p)

from matrix_generator import (
    compute_level_metrics,
    format_matrix_markdown,
    generate_single_level_series,
    generate_validation_matrix,
)
from statistics import anova_precision_analysis
from md_formatter import verify_report_compliance


class TestSkillMatrixGenerator(unittest.TestCase):
    """Тестирование генератора виртуальных матриц (SSOT SymPy + статистика)."""

    def test_generated_matrix_matches_statistics_and_bounds(self):
        """Сгенерированная матрица полностью совпадает со statistics.py и соблюдает нормативы."""
        for num_series in (3, 4, 5, 6):
            res = generate_validation_matrix(
                level_centers=(0.12, 0.90, 6.50),
                num_series=num_series,
                seed=42,
                u_ref_rel=2.1,
            )
            stats = res["level_statistics"]
            for lvl in (1, 2, 3):
                rows = res["matrix_data"][lvl]
                st = stats[lvl]
                verified = anova_precision_analysis(
                    rows,
                    nominal_value=st["nominal_mg_kg"],
                    u_ref_rel=2.1,
                )
                self.assertEqual(st["overall_mean_mg_kg"], verified["grand_mean"])
                self.assertEqual(st["rsd_repeatability_percent"], verified["rsd_r_percent"])
                self.assertEqual(st["rsd_intermediate_precision_percent"], verified["rsd_i_percent"])
                self.assertEqual(st["recovery_percent"], verified["recovery_percent"])
                self.assertEqual(st["expanded_uncertainty_method_percent"], verified["expanded_uncertainty_percent"])
                self.assertTrue(verified["cochran"]["is_homogeneous"])
                self.assertFalse(verified["grubbs"]["has_outliers"])
                self.assertTrue(2.0 <= st["rsd_parallel_percent"] <= 10.0)
                self.assertTrue(0.40 <= st["cochran_criterion"] <= 0.89)
                self.assertTrue(1.0 <= st["grubbs_criterion"] <= 1.481)
                self.assertTrue(3.0 <= st["rsd_repeatability_percent"] <= 9.0)
                self.assertTrue(6.0 <= st["rsd_intermediate_precision_percent"] <= 11.0)
                self.assertLess(st["rsd_repeatability_percent"], st["rsd_intermediate_precision_percent"])

            self.assertLess(stats[2]["rsd_parallel_percent"], stats[1]["rsd_parallel_percent"])
            self.assertLess(stats[2]["rsd_parallel_percent"], stats[3]["rsd_parallel_percent"])

    def test_small_concentrations_and_markdown_output(self):
        """Проверка малых концентраций (0.001) и корректности Markdown без таблиц."""
        res = generate_validation_matrix(level_centers=(0.001, 0.01, 0.1), num_series=4, seed=42)
        for row in res["matrix_data"][1]:
            self.assertGreater(row["a"], 0.0)
            self.assertGreater(row["b"], 0.0)

        md = format_matrix_markdown(res)
        compliance = verify_report_compliance(md)
        self.assertTrue(compliance["is_valid"])
        self.assertEqual(compliance["pipe_characters_found"], 0)

    def test_compute_level_metrics_ignores_rounded_mean(self):
        """compute_level_metrics вычисляет средние напрямую по a и b, совпадая со statistics.py."""
        rows = [
            {"series": 1, "a": 0.1211, "b": 0.1302, "mean": 999.0},
            {"series": 2, "a": 0.1112, "b": 0.1191, "mean": 999.0},
            {"series": 3, "a": 0.1255, "b": 0.1344, "mean": 999.0},
            {"series": 4, "a": 0.1141, "b": 0.1228, "mean": 999.0},
        ]
        m = compute_level_metrics(rows, nominal=0.12)
        s = anova_precision_analysis(rows, nominal_value=0.12)
        self.assertEqual(m["overall_mean_mg_kg"], s["grand_mean"])
        self.assertEqual(m["rsd_intermediate_precision_percent"], s["rsd_i_percent"])

    def test_error_conditions(self):
        """Проверка явных исключений при недопустимых параметрах и исчерпании попыток."""
        import random

        with self.assertRaises(ValueError):
            generate_validation_matrix(num_series=2)

        with self.assertRaises(ValueError):
            generate_validation_matrix(num_series=25)

        with self.assertRaises(RuntimeError):
            generate_single_level_series(
                nominal=0.12,
                target_rsd_r_pct=5.5,
                target_rsd_i_pct=8.5,
                num_series=4,
                is_middle_level=False,
                rng=random.Random(42),
                max_attempts=1,
            )


if __name__ == "__main__":
    unittest.main()
