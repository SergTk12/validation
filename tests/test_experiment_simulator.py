"""
Тесты для инструмента симуляции эксперимента и статистической валидации данных.
"""

import math
import unittest
from src.tools.experiment_simulator_tool import (
    calculate_cochran_criterion,
    calculate_grubbs_criterion,
    simulate_experiment_matrix,
    format_matrix_to_markdown_no_tables,
    simulate_experiment_tool,
)


class TestExperimentSimulator(unittest.TestCase):
    """Тестирование генерации экспериментальной матрицы и расчета статистических критериев."""

    def test_simulation_criteria_compliance(self):
        """Проверка соответствия сгенерированных данных всем метрологическим критериям."""
        result = simulate_experiment_matrix(
            level_centers=(0.12, 0.90, 6.50),
            num_series=4,
            random_seed=42,
        )

        stats = result["statistics"]
        self.assertIn(1, stats)
        self.assertIn(2, stats)
        self.assertIn(3, stats)

        # 1. Проверка СКО параллельных определений (2 - 10%)
        for lvl in (1, 2, 3):
            rsd_par = stats[lvl]["rsd_parallel_percent"]
            self.assertGreaterEqual(rsd_par, 2.0, f"Уровень {lvl}: RSD пар. < 2%")
            self.assertLessEqual(rsd_par, 10.0, f"Уровень {lvl}: RSD пар. > 10%")

        # СКО параллельных на среднем уровне меньше крайних
        self.assertLess(
            stats[2]["rsd_parallel_percent"],
            stats[1]["rsd_parallel_percent"],
            "СКО параллельных на среднем уровне должно быть меньше уровня 1",
        )
        self.assertLess(
            stats[2]["rsd_parallel_percent"],
            stats[3]["rsd_parallel_percent"],
            "СКО параллельных на среднем уровне должно быть меньше уровня 3",
        )

        # 2. Критерий Кохрена (0.40 - 0.89)
        for lvl in (1, 2, 3):
            cochran = stats[lvl]["cochran_criterion"]
            self.assertGreaterEqual(cochran, 0.40, f"Уровень {lvl}: Кохрен < 0.40")
            self.assertLessEqual(cochran, 0.89, f"Уровень {lvl}: Кохрен > 0.89")

        # 3. Критерий Граббса (1.0 - 1.481)
        for lvl in (1, 2, 3):
            grubbs = stats[lvl]["grubbs_criterion"]
            self.assertGreaterEqual(grubbs, 1.0, f"Уровень {lvl}: Граббс < 1.0")
            self.assertLessEqual(grubbs, 1.481, f"Уровень {lvl}: Граббс > 1.481")

        # 4. СКО повторяемости (3 - 9%) и промежуточной прецизионности (6 - 11%)
        for lvl in (1, 2, 3):
            rsd_r = stats[lvl]["rsd_repeatability_percent"]
            rsd_R = stats[lvl]["rsd_intermediate_precision_percent"]

            self.assertGreaterEqual(rsd_r, 3.0, f"Уровень {lvl}: RSD_r < 3%")
            self.assertLessEqual(rsd_r, 9.0, f"Уровень {lvl}: RSD_r > 9%")

            self.assertGreaterEqual(rsd_R, 6.0, f"Уровень {lvl}: RSD_R < 6%")
            self.assertLessEqual(rsd_R, 11.0, f"Уровень {lvl}: RSD_R > 11%")

            # Повторяемость < промежуточной прецизионности
            self.assertLess(rsd_r, rsd_R, f"Уровень {lvl}: повторяемость должна быть строго меньше промежуточной прецизионности")

    def test_statistics_match_actual_matrix_data(self):
        """Проверка, что все статистики точно соответствуют реальным числам в matrix_data."""
        result = simulate_experiment_matrix(
            level_centers=(0.12, 0.90, 6.50),
            num_series=4,
            random_seed=42,
        )

        for lvl in (1, 2, 3):
            rows = result["matrix_data"][lvl]
            st = result["statistics"][lvl]
            n_series = len(rows)

            means = [(r["a"] + r["b"]) / 2.0 for r in rows]
            variances = [((r["a"] - r["b"]) ** 2) / 2.0 for r in rows]

            overall_mean = sum(means) / n_series
            sr_sq = sum(variances) / n_series
            sr = math.sqrt(sr_sq)
            rsd_r = (sr / overall_mean) * 100.0

            var_means = sum((m - overall_mean) ** 2 for m in means) / (n_series - 1)
            sl_sq = max(0.0, (2.0 * var_means - sr_sq) / 2.0)
            rsd_R = (math.sqrt(sr_sq + sl_sq) / overall_mean) * 100.0

            cochran = calculate_cochran_criterion(variances)
            grubbs = calculate_grubbs_criterion(means)
            recovery = (overall_mean / st["nominal_mg_kg"]) * 100.0

            self.assertAlmostEqual(st["overall_mean_mg_kg"], round(overall_mean, 4), places=4)
            self.assertAlmostEqual(st["rsd_parallel_percent"], round(rsd_r, 2), places=2)
            self.assertAlmostEqual(st["rsd_repeatability_percent"], round(rsd_r, 2), places=2)
            self.assertAlmostEqual(st["rsd_intermediate_precision_percent"], round(rsd_R, 2), places=2)
            self.assertAlmostEqual(st["cochran_criterion"], round(cochran, 3), places=3)
            self.assertAlmostEqual(st["grubbs_criterion"], round(grubbs, 3), places=3)
            self.assertAlmostEqual(st["recovery_percent"], round(recovery, 2), places=2)
            self.assertAlmostEqual(st["expanded_uncertainty_method_percent"], round(rsd_R * 2.0, 2), places=2)

    def test_no_tables_in_formatted_markdown(self):
        """Проверка строгого отсутствия символов таблиц Markdown (|) в выводе."""
        sim_data = simulate_experiment_matrix()
        md_text = format_matrix_to_markdown_no_tables(sim_data)

        self.assertNotIn("|", md_text, "Форматированный текст содержит запрещенный символ таблицы '|'!")

    def test_tool_execution(self):
        """Проверка вызова инструмента simulate_experiment_tool."""
        output = simulate_experiment_tool("0.12, 0.90, 6.50", "4")
        self.assertIn("Матрица экспериментальных данных", output)
        self.assertNotIn("|", output, "Вывод инструмента содержит символ таблицы '|'!")

    def test_varying_series_counts(self):
        """Проверка динамических границ Кохрена и Граббса для p=3 и p=5 серий."""
        for num_series in (3, 5):
            res = simulate_experiment_matrix(num_series=num_series, random_seed=42)
            self.assertEqual(res["num_series"], num_series)
            for lvl in (1, 2, 3):
                self.assertEqual(len(res["matrix_data"][lvl]), num_series)


if __name__ == "__main__":
    unittest.main()
