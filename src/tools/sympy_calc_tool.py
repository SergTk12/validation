"""
Пользовательский инструмент безопасных математических вычислений на базе библиотеки SymPy.
Делегирует парсинг и вычисления каноническому модулю `.agents/skills/metrology_math/sympy_calculator.py`
(принцип SSOT правил AGENTS.md).
"""

import os
import sys

_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_MATH_SKILL_DIR = os.path.join(_PROJECT_ROOT, ".agents", "skills", "metrology_math")
if _MATH_SKILL_DIR not in sys.path:
    sys.path.insert(0, _MATH_SKILL_DIR)

from sympy_calculator import (
    evaluate_formula,
    latex_to_sympy_string as _latex_to_sympy_string,
    parse_sympy_expression,
    parse_variables,
)


def sympy_calculation_tool(expression: str, variables: str, calculation_name: str = "Математический расчет") -> str:
    """
    ЕДИНСТВЕННЫЙ разрешенный способ проведения любых математических расчетов (неопределенностей,
    концентраций, уровней испытаний). Принимает строку формулы, извлеченную из базы знаний,
    и значения переменных. Вычисляет точный результат с помощью библиотеки SymPy.

    Args:
        expression: Математическая формула (в стандартном виде Python или LaTeX), динамически извлеченная из базы знаний.
        variables: JSON-строка значений переменных, входящих в формулу (например, '{"m": 5.0, "delta_m": 0.1}').
        calculation_name: Краткое наименование выполняемого расчета.
    """
    print(f"[ИНСТРУМЕНТ SYMPY] Выполнение расчета: '{calculation_name}'")
    print(f"  Исходное выражение: {expression}")
    var_dict = {}

    try:
        var_dict = parse_variables(variables)
        print(f"  Значения переменных: {var_dict}")

        res = evaluate_formula(
            expression=expression,
            variables=var_dict,
            calculation_name=calculation_name,
        )
        calculated_value = res["result"]

        report = (
            f"### Результат расчета: {calculation_name}\n"
            f"- Символьная формула: `{res['symbolic_formula']}`\n"
            f"- Подстановка значений: `{res['substitution']}`\n"
            f"- Точный результат: **{res['formatted_result']}** (или {calculated_value})\n"
            f"- Статус: Вычислено строго через библиотеку SymPy (LLM не выполняла расчет)."
        )

        print(f"[УСПЕХ SYMPY] {calculation_name} = {calculated_value}")
        return report

    except ValueError as err_val:
        msg = str(err_val)
        if "без численных значений" in msg:
            parsed_expr = parse_sympy_expression(expression, variable_names=var_dict.keys() if isinstance(variables, (dict, str)) else None)
            free_symbols = {str(s) for s in parsed_expr.free_symbols}
            missing_symbols = free_symbols - set(var_dict.keys())
            warning_msg = (
                f"[ОШИБКА РАСЧЕТА] В формуле присутствуют переменные без численных значений: {missing_symbols}. "
                f"Требуемые переменные: {free_symbols}. Переданные переменные: {list(var_dict.keys())}"
            )
            print(warning_msg)
            return warning_msg
        err_text = f"[ОШИБКА SYMPY] Сбой при вычислении выражения '{expression}': {err_val}"
        print(err_text)
        return err_text
    except Exception as error_msg:
        err_text = f"[ОШИБКА SYMPY] Сбой при вычислении выражения '{expression}': {error_msg}"
        print(err_text)
        return err_text
