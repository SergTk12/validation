"""
Пользовательский инструмент безопасных математических вычислений на базе библиотеки SymPy.
"""

import re
import json
import sympy
from typing import Dict, Union

def _latex_to_sympy_string(expr_str: str) -> str:
    """
    Преобразует частые конструкции LaTeX (\\frac, \\sqrt, \\cdot, \\Delta) в синтаксис SymPy.
    """
    cleaned = expr_str.strip()
    # Удаляем окружающие знаки $
    cleaned = cleaned.replace("$$", "").replace("$", "")

    if "=" in cleaned and not any(op in cleaned for op in ("==", "<=", ">=", "!=")):
        cleaned = cleaned.split("=", 1)[1].strip()
    
    # Заменяем умножение
    cleaned = cleaned.replace(r"\cdot", "*").replace(r"\times", "*")
    
    # Заменяем греческие буквы и символы
    cleaned = cleaned.replace(r"\Delta", "delta_")
    cleaned = cleaned.replace(r"\alpha", "alpha")
    cleaned = cleaned.replace(r"\pm", "")
    
    # Заменяем дроби вида \frac{A}{B} на ((A)/(B))
    while r"\frac" in cleaned:
        match = re.search(r"\\frac\{([^{}]+)\}\{([^{}]+)\}", cleaned)
        if match:
            num, denom = match.groups()
            cleaned = cleaned[:match.start()] + f"(({num})/({denom}))" + cleaned[match.end():]
        else:
            break

    # Заменяем \sqrt{A} на sqrt(A)
    while r"\sqrt" in cleaned:
        match = re.search(r"\\sqrt\{([^{}]+)\}", cleaned)
        if match:
            inner = match.group(1)
            cleaned = cleaned[:match.start()] + f"sqrt({inner})" + cleaned[match.end():]
        else:
            break

    # Удаляем фигурные скобки и лишние обратные слэши
    cleaned = cleaned.replace("{", "(").replace("}", ")")
    cleaned = cleaned.replace("\\", "")
    
    # Заменяем степень ^ на **
    cleaned = cleaned.replace("^", "**")

    # Приводим имена с нижним подчеркиванием в безопасный вид
    cleaned = re.sub(r"u_\{rel\}\(([^)]+)\)", r"u_rel_\1", cleaned)
    cleaned = re.sub(r"u\(([^)]+)\)", r"u_\1", cleaned)
    cleaned = re.sub(r"u_rel\(([^)]+)\)", r"u_rel_\1", cleaned)

    return cleaned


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

    try:
        var_dict: Dict[str, float] = {}
        if isinstance(variables, str):
            try:
                var_dict = json.loads(variables)
            except json.JSONDecodeError:
                cleaned_var_str = variables.strip("{} \t\n")
                pairs = cleaned_var_str.split(",")
                for pair in pairs:
                    if ":" in pair:
                        k, v = pair.split(":", 1)
                        var_dict[k.strip().strip("'\"")] = float(v.strip())
                    elif "=" in pair:
                        k, v = pair.split("=", 1)
                        var_dict[k.strip().strip("'\"")] = float(v.strip())
        elif isinstance(variables, dict):
            var_dict = {str(k): float(v) for k, v in variables.items()}

        print(f"  Значения переменных: {var_dict}")

        cleaned_expression = _latex_to_sympy_string(expression)
        safe_locals = {
            name: sympy.Symbol(name)
            for name in ("N", "S", "I", "O", "Q", "C", "E", "beta", "gamma")
        }
        for name in var_dict.keys():
            safe_locals[str(name)] = sympy.Symbol(str(name))
        parsed_expr = sympy.sympify(cleaned_expression, locals=safe_locals)

        free_symbols = {str(s) for s in parsed_expr.free_symbols}
        missing_symbols = free_symbols - set(var_dict.keys())
        
        if missing_symbols:
            warning_msg = (
                f"[ОШИБКА РАСЧЕТА] В формуле присутствуют переменные без численных значений: {missing_symbols}. "
                f"Требуемые переменные: {free_symbols}. Переданные переменные: {list(var_dict.keys())}"
            )
            print(warning_msg)
            return warning_msg

        sym_subs = {sympy.Symbol(k): v for k, v in var_dict.items()}
        substituted_expr = parsed_expr.subs(sym_subs)
        calculated_value = float(substituted_expr.evalf())

        substitution_str = str(parsed_expr)
        for var_name, var_val in var_dict.items():
            substitution_str = re.sub(rf"\b{re.escape(var_name)}\b", str(var_val), substitution_str)

        report = (
            f"### Результат расчета: {calculation_name}\n"
            f"- Символьная формула: `{parsed_expr}`\n"
            f"- Подстановка значений: `{substitution_str}`\n"
            f"- Точный результат: **{calculated_value:.6g}** (или {calculated_value})\n"
            f"- Статус: Вычислено строго через библиотеку SymPy (LLM не выполняла расчет)."
        )

        print(f"[УСПЕХ SYMPY] {calculation_name} = {calculated_value}")
        return report

    except Exception as error_msg:
        err_text = f"[ОШИБКА SYMPY] Сбой при вычислении выражения '{expression}': {error_msg}"
        print(err_text)
        return err_text
