"""
Модульные тесты для навыка .agents/skills/metrology_math/statistics.py.
"""

import os
import sys
import unittest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MATH_SKILL_DIR = os.path.join(PROJECT_ROOT, ".agents", "skills", "metrology_math")
if MATH_SKILL_DIR not in sys.path:
    sys.path.insert(0, MATH_SKILL_DIR)

from statistics import (
    anova_precision_analysis,
    calculate_loq,
    cochran_test,
    elisa_calibration_analysis,
    elisa_cross_reactivity_percent,
    elisa_predict_concentration,
    extract_series_replicates,
    format_statistics_report,
    grubbs_test,
)


class TestSkillStatistics(unittest.TestCase):
    """Тестирование статистической обработки (Кохрен, Граббс, ANOVA, ГОСТ 34100)."""

    def test_cochran_and_grubbs_critical_values(self):
        """Проверка табличных критических значений Кохрена и Граббса при p=4."""
        c95 = cochran_test([1.0, 2.0, 3.0, 4.0], n_replicates=2, alpha=0.05)
        c99 = cochran_test([1.0, 2.0, 3.0, 4.0], n_replicates=2, alpha=0.01)
        self.assertAlmostEqual(c95["c_calc"], 0.4, places=4)
        self.assertAlmostEqual(c95["c_crit"], 0.9065, places=4)
        self.assertAlmostEqual(c99["c_crit"], 0.9676, places=4)
        self.assertTrue(c95["is_homogeneous"])

        g95 = grubbs_test([1.0, 2.0, 3.0, 4.0], alpha=0.05)
        g99 = grubbs_test([1.0, 2.0, 3.0, 4.0], alpha=0.01)
        self.assertAlmostEqual(g95["g_crit"], 1.4812, places=3)
        self.assertAlmostEqual(g99["g_crit"], 1.4962, places=3)
        self.assertFalse(g95["has_outliers"])

    def test_n_equals_1_mode(self):
        """Проверка режима одиночных измерений (n = 1): Кохрен и ANOVA неприменимы."""
        res = anova_precision_analysis(
            [0.118, 0.124, 0.115, 0.121],
            nominal_value=0.12,
            u_ref_rel=2.1,
        )
        self.assertEqual(res["n_replicates"], 1)
        self.assertEqual(res["num_series"], 4)
        self.assertFalse(res["cochran"]["applicable"])
        self.assertEqual(res["cochran"]["num_series"], 4)
        self.assertIsNone(res["sr"])
        self.assertIsNone(res["anova_f_stat"])
        self.assertIsNotNone(res["si"])
        self.assertFalse(res["grubbs"]["has_outliers"])

        md = format_statistics_report(res, level_label="1")
        self.assertNotIn("|", md)
        self.assertIn("Неприменим при $n = 1$", md)

    def test_n_equals_2_real_fumonisin_matrix1_and_full_gost(self):
        """Сверка с реальными данными Матрицы 1 (Точность_1, Уровень 1) и полной моделью ГОСТ 34100."""
        series = [
            {"a": 0.135, "b": 0.125, "level": 1},
            {"a": 0.109, "b": 0.116, "level": 1},
            {"a": 0.120, "b": 0.126, "level": 1},
            {"a": 0.131, "b": 0.148, "level": 1},
        ]
        res = anova_precision_analysis(
            series,
            nominal_value=0.13,
            u_ref_rel=3.694,
            include_full_gost=True,
        )
        self.assertEqual(res["n_replicates"], 2)
        self.assertAlmostEqual(res["grand_mean"], 0.1263, places=4)
        self.assertAlmostEqual(res["sr"], 0.0077, places=4)
        self.assertAlmostEqual(res["sl_sq"], 0.0001, places=4)
        self.assertAlmostEqual(res["si"], 0.01262, places=4)
        self.assertAlmostEqual(res["cochran"]["c_calc"], 0.6097, places=4)
        self.assertAlmostEqual(res["grubbs"]["g_calc"], 1.2071, places=4)
        self.assertAlmostEqual(res["recovery_percent"], 97.12, places=2)
        self.assertTrue(res["precision_ratio_valid"])

        gost = res["gost_full"]
        self.assertFalse(gost["bias_significant"])
        self.assertAlmostEqual(gost["t_crit"], 2.365, places=3)
        self.assertGreater(gost["expanded_uncertainty_full_percent"], 0.0)

        res_excel = anova_precision_analysis(
            series,
            nominal_value=0.13,
            u_ref_rel=3.694,
            include_full_gost=True,
            fr_model="student",
        )
        gost_ex = res_excel["gost_full"]
        self.assertEqual(gost_ex["fr_model"], "student")
        expected_u_fr = round(100.0 * (2.365 * gost_ex["u_recovery"]) / (1.96 * gost_ex["r_mean"]), 2)
        self.assertAlmostEqual(gost_ex["u_rel_fR_percent"], expected_u_fr, places=1)

        md = format_statistics_report(res)
        self.assertNotIn("|", md)
        self.assertIn("ГОСТ 34100", md)

    def test_n_equals_3_and_edge_cases(self):
        """Проверка n = 3 и корректной обработки граничных и ошибочных входов."""
        res3 = anova_precision_analysis(
            [[0.118, 0.124, 0.120], [0.115, 0.121, 0.118], [0.122, 0.128, 0.125], [0.114, 0.120, 0.117]],
            nominal_value=0.12,
        )
        self.assertEqual(res3["n_replicates"], 3)
        self.assertAlmostEqual(res3["cochran"]["c_crit"], 0.7679, places=4)

        # Константные серии не падают и дают нулевые СКО
        res_const = anova_precision_analysis([[0.5, 0.5], [0.5, 0.5], [0.5, 0.5]], nominal_value=1.0)
        self.assertEqual(res_const["sr"], 0.0)
        self.assertEqual(res_const["si"], 0.0)

        # Ошибки валидации входов
        with self.assertRaises(ValueError):
            anova_precision_analysis([[0.1, 0.2], [0.1, 0.2, 0.3]])
        with self.assertRaises(ValueError):
            anova_precision_analysis([[0.0, 0.0], [0.0, 0.0]], nominal_value=0.0)
        with self.assertRaises(ValueError):
            extract_series_replicates({"a": True, "b": 0.2})

    def test_elisa_calibration_loq_and_cross_reactivity_match_excel(self):
        """Сверка расчета LQ, градуировки ИФА и перекрестной реактивности с data_fum.xlsm."""
        # LQ (лист LQ, Матрица 2)
        blanks = [3.756, 3.57, 3.52, 3.97, 3.06, 3.65, 3.88, 3.51, 3.12, 4.0]
        loq_res = calculate_loq(blanks, n_replicates=2)
        self.assertAlmostEqual(loq_res["mean_blank"], 3.6036, places=4)
        self.assertAlmostEqual(loq_res["s_lq"], 0.323077, places=5)
        self.assertAlmostEqual(loq_res["loq"], 2.284497, places=5)

        loq_blank_res = calculate_loq(blanks, n_replicates=2, n_blank=2)
        self.assertGreater(loq_blank_res["loq"], loq_res["loq"])

        # Градуировка ИФА (лист Градуировка, День 1)
        concs = [0.005, 0.015, 0.03, 0.09, 0.27]
        b_means = [2.500646215346595, 2.0573537328139917, 1.71248337250159, 0.9685059994566932, 0.6495371824539999]
        b0 = 2.7742635311468344
        cal = elisa_calibration_analysis(concs, b_means, zero_response=b0)
        self.assertAlmostEqual(cal["a"], -0.02121259, places=6)
        self.assertAlmostEqual(cal["b"], -0.17638767, places=6)
        self.assertAlmostEqual(cal["r_corr"], -0.99241004, places=6)
        self.assertAlmostEqual(cal["r_squared"], 0.98487768, places=6)
        self.assertTrue(cal["calibration_valid"])

        # Предсказание концентрации в точке IC50 (B/B0 = 0.5) и CR
        pred_ic50 = elisa_predict_concentration(0.5, cal["a"], cal["b"], dilution_factor=1.0)
        self.assertAlmostEqual(pred_ic50, cal["ic50"], places=5)
        cr = elisa_cross_reactivity_percent(cal["ic50"], cal["ic50"] / 0.279)
        self.assertAlmostEqual(cr, 27.9, places=4)


if __name__ == "__main__":
    unittest.main()
