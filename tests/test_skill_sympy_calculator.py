"""
Модульные тесты для навыка .agents/skills/metrology_math/sympy_calculator.py.
"""

import math
import os
import sys
import unittest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MATH_SKILL_DIR = os.path.join(PROJECT_ROOT, ".agents", "skills", "metrology_math")
if MATH_SKILL_DIR not in sys.path:
    sys.path.insert(0, MATH_SKILL_DIR)

from sympy_calculator import (
    compile_formula,
    evaluate_formula,
    format_calculation_report,
    latex_to_sympy_string,
    load_formulas_from_markdown,
    parse_sympy_expression,
)


class TestSkillSympyCalculator(unittest.TestCase):
    """Тестирование парсинга реестра формул, LaTeX-конвертера и SymPy-калькулятора."""

    def test_all_loaded_formulas_parse_and_evaluate(self):
        """Все формулы, загруженные из references/normative_formulas.md, парсятся без ошибок."""
        formulas = load_formulas_from_markdown(
            os.path.join(PROJECT_ROOT, "references", "normative_formulas.md")
        )
        self.assertGreaterEqual(len(formulas), 63)

        for key, expr in formulas.items():
            parsed = parse_sympy_expression(expr)
            syms = {}
            for sym in parsed.free_symbols:
                name = str(sym)
                if name in ("sigma_I_TO", "r_I_TO_rel"):
                    syms[name] = 15.0
                elif name in ("sigma_r", "r_rel", "ms_between"):
                    syms[name] = 5.0
                elif name in ("b",):
                    syms[name] = -0.5
                elif name in ("n", "p", "N", "N_SMP", "N_cal", "m"):
                    syms[name] = 4.0
                elif name in ("sum_X2", "sum_Y2"):
                    syms[name] = 10.0
                else:
                    syms[name] = 2.0
            res = evaluate_formula(expr, syms, calculation_name=key)
            self.assertEqual(res["status"], "УСПЕХ", f"Формула {key} не вычислилась")
            self.assertTrue(math.isfinite(res["result"]), f"Формула {key} дала неконечный результат")

    def test_latex_nested_braces_subscripts_and_abs(self):
        """Проверка конвертации вложенных \\frac, \\sqrt, \\Delta_0, индексов и модулей |...|."""
        expr_frac = r"\frac{a_{1}}{b_{2}}"
        res_frac = evaluate_formula(expr_frac, {"a_1": 9.0, "b_2": 3.0})
        self.assertAlmostEqual(res_frac["result"], 3.0)

        expr_vol = (
            r"u_{rel}(V) = \sqrt{\left(\frac{\Delta_0}{V \cdot \sqrt{6}}\right)^2 + "
            r"\left(\frac{\alpha \cdot \Delta T}{\sqrt{3}}\right)^2} = "
            r"\sqrt{\frac{\Delta_0^2}{6 \cdot V^2} + \frac{(\alpha \cdot \Delta T)^2}{3}}"
        )
        res_vol = evaluate_formula(
            expr_vol,
            {"delta_0": 0.08, "V": 25.0, "alpha": 0.001, "delta_T": 5.0},
        )
        expected_vol = math.sqrt((0.08 ** 2) / (6 * 25.0 ** 2) + ((0.001 * 5.0) ** 2) / 3.0)
        self.assertAlmostEqual(res_vol["result"], expected_vol, places=10)

        expr_abs = r"G = \frac{|\bar{x} - \mu|}{s}"
        cleaned = latex_to_sympy_string(expr_abs)
        self.assertIn("Abs(", cleaned)

        res_uref = evaluate_formula(
            r"u_{rel}(X_{REF}) = \sqrt{u_{rel}(C_m)^2 + u_{rel}(V_m)^2}",
            {"u_rel_C_m": 0.03, "u_rel_V_m": 0.04},
        )
        self.assertAlmostEqual(res_uref["result"], 0.05)

        res_extra = evaluate_formula(
            r"u_{rel}(P_{RM}) = \frac{U(P_{RM})}{2\,\cdot\,P_{\mathrm{RM}}} + \frac{u_c(X)}{X}",
            {"U_P_RM": 1.0, "P_RM": 100.0, "u_c_X": 0.1, "X": 10.0},
        )
        self.assertAlmostEqual(res_extra["result"], 0.015)

        cleaned_bar = latex_to_sympy_string(r"\frac{|\bar{x} - \mu|}{V_{\mathrm{k}}}")
        self.assertIn("bar_x", cleaned_bar)
        self.assertIn("V_k", cleaned_bar)

    def test_reserved_symbols_and_compile_formula(self):
        """Проверка защиты зарезервированных имен и компиляции функции через SymPy."""
        res = evaluate_formula("s_mean = (C * s_y) / sqrt(N)", {"C": 2.0, "s_y": 3.0, "N": 4.0})
        self.assertAlmostEqual(res["result"], 3.0)
        report = format_calculation_report(res)
        self.assertNotIn("|", report)

        fn = compile_formula("Abs(a - b) / sqrt(N)", ("a", "b", "N"))
        self.assertAlmostEqual(fn(2.0, 8.0, 4.0), 3.0)

    def test_error_on_missing_var_or_non_finite_result(self):
        """Проверка ошибок при пропуске переменной и делении 0/0 (NaN)."""
        with self.assertRaises(ValueError):
            evaluate_formula("a + b", {"a": 1.0})

        with self.assertRaises(ValueError):
            evaluate_formula("a / b", {"a": 0.0, "b": 0.0})


if __name__ == "__main__":
    unittest.main()
