"""
Модульные тесты для инструмента sympy_calculation_tool.
"""

import math
import unittest
import json
from src.tools.sympy_calc_tool import sympy_calculation_tool


class TestSympyCalculationTool(unittest.TestCase):
    """Набор тестов для математического калькулятора SymPy."""

    def test_mass_uncertainty_calculation(self):
        """
        Проверка расчета u_rel(m) = delta_m / (m * sqrt(3)).
        """
        formula = "delta_m / (m * sqrt(3))"
        variables = {"delta_m": 0.1, "m": 5.0}
        
        result_text = sympy_calculation_tool(formula, json.dumps(variables), "Неопределенность навески")
        expected_val = 0.1 / (5.0 * math.sqrt(3))
        
        self.assertIn("Точный результат", result_text)
        self.assertIn(f"{expected_val:.4f}", result_text)

    def test_flask_volume_uncertainty(self):
        """
        Проверка формулы неопределенности колбы:
        """
        formula = "sqrt((delta_V / (V * sqrt(6)))**2 + (alpha * delta_T / sqrt(3))**2)"
        variables = {
            "delta_V": 0.06,
            "V": 50.0,
            "alpha": 0.00137,
            "delta_T": 5.0
        }
        result_text = sympy_calculation_tool(formula, json.dumps(variables), "Неопределенность объема колбы 50 мл")
        
        u_cal_rel = 0.06 / (50.0 * math.sqrt(6))
        u_temp_rel = (0.00137 * 5.0) / math.sqrt(3)
        expected_val = math.sqrt(u_cal_rel**2 + u_temp_rel**2)

        self.assertIn("Точный результат", result_text)
        self.assertIn(f"{expected_val:.6g}", result_text)

    def test_base_solution_concentration(self):
        """
        Проверка концентрации базового раствора: C_base = (m * P) / (V * 100).
        """
        formula = "(m * P) / (V * 100)"
        variables = {"m": 5.0, "P": 98.5, "V": 50.0}
        result_text = sympy_calculation_tool(formula, json.dumps(variables), "Концентрация базового раствора")
        
        self.assertIn("0.0985", result_text)

    def test_combined_uncertainty_base_solution(self):
        """
        Проверка суммарной относительной неопределенности базового раствора.
        """
        formula = "sqrt(u_rel_m**2 + u_rel_P**2 + u_rel_V**2)"
        variables = {"u_rel_m": 0.0115, "u_rel_P": 0.0050, "u_rel_V": 0.0040}
        result_text = sympy_calculation_tool(formula, json.dumps(variables), "Суммарная неопределенность раствора")
        
        expected_combined = math.sqrt(0.0115**2 + 0.0050**2 + 0.0040**2)
        self.assertIn(f"{expected_combined:.6g}", result_text)

    def test_missing_variable_handling(self):
        """
        Проверка реакции на отсутствие обязательной переменной: должна возвращаться понятная ошибка.
        """
        formula = "a + b"
        variables = {"a": 1.0}
        result_text = sympy_calculation_tool(formula, json.dumps(variables), "Тест пропуска переменной")
        
        self.assertIn("ОШИБКА РАСЧЕТА", result_text)
        self.assertIn("присутствуют переменные без численных значений", result_text)

    def test_reserved_sympy_symbols(self):
        """
        Проверка защиты зарезервированных имен SymPy (N, S, C, I) и уравнений с '='.
        """
        formula = "s_mean = (C * s_y) / sqrt(N)"
        variables = {"C": 2.0, "s_y": 3.0, "N": 4.0}
        result_text = sympy_calculation_tool(formula, json.dumps(variables), "Защита зарезервированных имен")

        self.assertIn("Точный результат", result_text)
        self.assertIn("**3**", result_text)


if __name__ == "__main__":
    unittest.main()
