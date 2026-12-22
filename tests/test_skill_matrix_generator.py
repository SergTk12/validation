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

    def test_parameterized_per_pair_and_full_gost_bounds(self):
        """Проверка параметризованной генерации с контролем каждой пары (a, b) и U по ГОСТ 34100."""
        res = generate_validation_matrix(
            level_centers=(0.1948608, 0.8512, 7.296),
            target_rsd_r=(10.6, 8.7, 10.6),
            target_rsd_i=(12.5, 12.2, 12.5),
            num_series=4,
            seed=130,
            u_ref_rel=(1.98429821, 3.71549033, 3.48231617),
            mid_par_bounds=(8.0, 9.5),
            outer_par_bounds=(9.6, 12.0),
            mid_per_pair_rsd_bounds=(8.0, 9.5),
            outer_per_pair_rsd_bounds=(9.6, 12.0),
            rsd_r_bounds=(7.0, 12.0),
            rsd_i_bounds=(10.0, 15.0),
            cochran_bounds=(0.0, 0.89),
            grubbs_bounds=(1.0, 1.481),
            u_exp_full_bounds=(32.0, 36.0),
            k_repro=1.4,
            decimals=3,
            include_full_gost=True,
            require_both_fr_models=True,
            max_attempts=50000,
        )
        stats = res["level_statistics"]
        for lvl in (1, 2, 3):
            st = stats[lvl]
            self.assertTrue(all(8.0 <= p <= 12.0 for p in st["pair_rsd_percents"]))
            self.assertLess(st["cochran_criterion"], 0.89)
            self.assertTrue(1.0 <= st["grubbs_criterion"] <= 1.481)
            self.assertTrue(7.0 <= st["rsd_repeatability_percent"] <= 12.0)
            self.assertTrue(10.0 <= st["rsd_intermediate_precision_percent"] <= 15.0)
            self.assertLess(st["rsd_repeatability_percent"], st["rsd_intermediate_precision_percent"])
            self.assertTrue(32.0 <= st["expanded_uncertainty_full_percent"] <= 36.0)
            self.assertTrue(32.0 <= st["expanded_uncertainty_excel_fr_percent"] <= 36.0)

        self.assertLess(max(stats[2]["pair_rsd_percents"]), min(stats[1]["pair_rsd_percents"]))
        self.assertLess(max(stats[2]["pair_rsd_percents"]), min(stats[3]["pair_rsd_percents"]))

    def test_per_level_tuple_bounds_and_grand_mean(self):
        """Проверка поуровневых 3-кортежей границ (U_full, RSD, grand_mean_bounds)."""
        res = generate_validation_matrix(
            level_centers=(0.12768, 0.8664, 6.84),
            target_rsd_r=(5.2, 3.4, 7.4),
            target_rsd_i=(7.7, 7.4, 10.5),
            num_series=4,
            seed=1029,
            u_ref_rel=(3.696, 3.499, 3.49),
            mid_par_bounds=(2.7, 4.0),
            outer_par_bounds=((4.2, 6.2), (2.7, 4.0), (6.5, 8.3)),
            mid_per_pair_rsd_bounds=(2.7, 4.0),
            outer_per_pair_rsd_bounds=((4.2, 6.2), (2.7, 4.0), (6.5, 8.3)),
            rsd_r_bounds=((4.0, 6.2), (2.6, 4.1), (6.4, 8.5)),
            rsd_i_bounds=((6.2, 8.6), (6.0, 8.4), (9.5, 11.6)),
            cochran_bounds=(0.0, 0.89),
            grubbs_bounds=(1.0, 1.481),
            u_exp_full_bounds=((20.2, 24.8), (20.2, 24.8), (28.2, 31.8)),
            grand_mean_bounds=((0.10, 0.20), (0.75, 1.10), (6.00, 8.00)),
            k_repro=1.4,
            decimals=3,
            include_full_gost=True,
            fr_model="student",
            max_attempts=50000,
        )
        stats = res["level_statistics"]
        self.assertTrue(20.2 <= stats[1]["expanded_uncertainty_full_percent"] <= 24.8)
        self.assertTrue(20.2 <= stats[2]["expanded_uncertainty_full_percent"] <= 24.8)
        self.assertTrue(28.2 <= stats[3]["expanded_uncertainty_full_percent"] <= 31.8)
        self.assertTrue(0.10 <= stats[1]["overall_mean_mg_kg"] <= 0.20)
        self.assertTrue(0.75 <= stats[2]["overall_mean_mg_kg"] <= 1.10)
        self.assertTrue(6.00 <= stats[3]["overall_mean_mg_kg"] <= 8.00)


if __name__ == "__main__":
    unittest.main()
