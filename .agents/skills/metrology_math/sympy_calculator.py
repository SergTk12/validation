"""
Скрипт для парсинга формул из normative_formulas.md и выполнения символьных
и численных расчетов через библиотеку SymPy.
"""

import argparse
import json
import operator
import os
import re
import sys
import sympy


def latex_to_sympy_string(expr_str: str) -> str:
    """
    Преобразует конструкции LaTeX в синтаксис SymPy для безопасного разбора.
    """
    cleaned = expr_str.strip()
    cleaned = cleaned.replace("$$", "").replace("$", "")

    if "=" in cleaned and not any(op in cleaned for op in ("==", "<=", ">=", "!=")):
        parts = cleaned.split("=", 1)
        cleaned = operator.getitem(parts, 1).strip()

    cleaned = cleaned.replace(r"\cdot", "*").replace(r"\times", "*")
    cleaned = cleaned.replace(r"\Delta", "delta_")
    cleaned = cleaned.replace(r"\alpha", "alpha")
    cleaned = cleaned.replace(r"\pm", "")
    cleaned = cleaned.replace(r"\left(", "(").replace(r"\right)", ")")

    frac_pattern = re.compile(r"\\frac\{(.+?)\}\{(.+?)\}")
    while r"\frac" in cleaned:
        match = frac_pattern.search(cleaned)
        if match:
            num, denom = match.groups()
            prefix = operator.getitem(cleaned, slice(None, match.start()))
            suffix = operator.getitem(cleaned, slice(match.end(), None))
            cleaned = f"{prefix}(({num})/({denom})){suffix}"
        else:
            break

    sqrt_pattern = re.compile(r"\\sqrt\{(.+?)\}")
    while r"\sqrt" in cleaned:
        match = sqrt_pattern.search(cleaned)
        if match:
            inner = match.group(1)
            prefix = operator.getitem(cleaned, slice(None, match.start()))
            suffix = operator.getitem(cleaned, slice(match.end(), None))
            cleaned = f"{prefix}sqrt({inner}){suffix}"
        else:
            break

    cleaned = cleaned.replace("{", "(").replace("}", ")")
    cleaned = cleaned.replace("\\", "")
    cleaned = cleaned.replace("^", "**")

    cleaned = re.sub(r"u_\(rel\)\((\w+)\)", r"u_rel_\1", cleaned)
    cleaned = re.sub(r"u\((\w+)\)", r"u_\1", cleaned)
    cleaned = re.sub(r"u_rel\((\w+)\)", r"u_rel_\1", cleaned)

    return cleaned


def load_formulas_from_markdown(md_path: str = "references/normative_formulas.md") -> dict:
    """
    Динамически извлекает именованные формулы из файла normative_formulas.md.
    Поддерживает форматы:
    - Блоки вида `имя_формулы: выражение` или `- **имя_формулы**: `выражение``
    - Заголовки разделов с последующими блоками формул $$...$$
    """
    formulas = dict()
    if not os.path.exists(md_path):
        if md_path == "references/normative_formulas.md":
            project_root = os.path.dirname(
                os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
            )
            fallback_path = os.path.join(project_root, "references", "normative_formulas.md")
            if os.path.exists(fallback_path):
                md_path = fallback_path
            else:
                return formulas
        else:
            return formulas

    with open(md_path, "r", encoding="utf-8") as f:
        content = f.read()

    if not content.strip():
        return formulas

    key_val_pattern = re.compile(
        r"^\s*(?:-\s*|\*\s*)?\**(\w+)\**\s*:\s*(?:`|\$)+(.+?)(?:`|\$)+\s*$",
        re.MULTILINE
    )
    for match in key_val_pattern.finditer(content):
        name, expr = match.groups()
        operator.setitem(formulas, name.strip(), expr.strip())

    block_pattern = re.compile(r"###?\s+(.+?)\n+(?:.|\n)*?\$\$(.+?)\$\$")
    for match in block_pattern.finditer(content):
        heading, expr = match.groups()
        clean_key = re.sub(r"\W+", "_", heading.strip().lower()).strip("_")
        if clean_key and clean_key not in formulas:
            operator.setitem(formulas, clean_key, expr.strip())

    return formulas


def parse_variables(variables_input) -> dict:
    """
    Преобразует входные переменные из JSON-строки или словаря в словарь float.
    """
    var_dict = dict()
    if isinstance(variables_input, str):
        try:
            loaded = json.loads(variables_input)
            if isinstance(loaded, dict):
                for k, v in loaded.items():
                    operator.setitem(var_dict, str(k), float(v))
                return var_dict
        except json.JSONDecodeError:
            cleaned_var_str = variables_input.strip("{} \t\n")
            if cleaned_var_str:
                for pair in cleaned_var_str.split(","):
                    if ":" in pair:
                        k, v = pair.split(":", 1)
                        operator.setitem(var_dict, k.strip().strip("'\""), float(v.strip()))
                    elif "=" in pair:
                        k, v = pair.split("=", 1)
                        operator.setitem(var_dict, k.strip().strip("'\""), float(v.strip()))
    elif isinstance(variables_input, dict):
        for k, v in variables_input.items():
            operator.setitem(var_dict, str(k), float(v))
    return var_dict


RESERVED_SYMPY_VAR_NAMES = ("N", "S", "I", "O", "Q", "C", "E", "beta", "gamma")


def parse_sympy_expression(expression: str, variable_names=None):
    """
    Безопасно парсит строку формулы (LaTeX/Python) в выражение SymPy,
    защищая стандартные метрологические имена переменных (например, N, S, C, I)
    от конфликта со встроенными функциями/константами SymPy.
    """
    cleaned_expression = latex_to_sympy_string(expression)
    safe_locals = {name: sympy.Symbol(name) for name in RESERVED_SYMPY_VAR_NAMES}
    if variable_names:
        for name in variable_names:
            safe_locals[str(name)] = sympy.Symbol(str(name))
    return sympy.sympify(cleaned_expression, locals=safe_locals)


def evaluate_formula(
    expression: str,
    variables,
    calculation_name: str = "Математический расчет"
) -> dict:
    """
    Вычисляет значение математической формулы через символьное ядро SymPy.
    """
    var_dict = parse_variables(variables)
    parsed_expr = parse_sympy_expression(expression, variable_names=var_dict.keys())

    free_symbols = set(str(s) for s in parsed_expr.free_symbols)
    missing_symbols = free_symbols - set(var_dict.keys())

    if missing_symbols:
        raise ValueError(
            f"В формуле присутствуют переменные без численных значений: {sorted(missing_symbols)}. "
            f"Требуемые переменные: {sorted(free_symbols)}."
        )

    sym_subs = {sympy.Symbol(k): v for k, v in var_dict.items()}
    substituted_expr = parsed_expr.subs(sym_subs)
    calculated_value = float(substituted_expr.evalf())

    substitution_str = str(parsed_expr)
    for var_name, var_val in var_dict.items():
        substitution_str = re.sub(rf"\b{re.escape(var_name)}\b", str(var_val), substitution_str)

    return {
        "calculation_name": calculation_name,
        "original_expression": expression,
        "symbolic_formula": str(parsed_expr),
        "variables": var_dict,
        "substitution": substitution_str,
        "result": calculated_value,
        "formatted_result": f"{calculated_value:.6g}",
        "status": "УСПЕХ"
    }


def format_calculation_report(res: dict) -> str:
    """
    Форматирует результат расчета SymPy в виде списка Markdown (без таблиц).
    """
    lines = list((
        f"### Результат расчета: {res.get('calculation_name')}",
        f"- Исходная модель: `{res.get('original_expression')}`",
        f"- Символьная формула SymPy: `{res.get('symbolic_formula')}`",
        f"- Подстановка значений: `{res.get('substitution')}`",
        f"- Численный результат: **{res.get('formatted_result')}** ({res.get('result')})",
        f"- Статус верификации: Вычислено строго через символьное ядро SymPy."
    ))
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(
        description="Символьный калькулятор SymPy для динамического расчета формул из normative_formulas.md и базы знаний."
    )
    parser.add_argument("--expr", type=str, help="Математическая формула в формате SymPy или LaTeX.")
    parser.add_argument("--formula-name", type=str, help="Имя формулы из файла normative_formulas.md.")
    parser.add_argument(
        "--formulas-file",
        type=str,
        default="references/normative_formulas.md",
        help="Путь к файлу с нормативными формулами."
    )
    parser.add_argument("--vars", type=str, default="{}", help="JSON-строка значений переменных.")
    parser.add_argument("--name", type=str, default="Метрологический расчет", help="Наименование расчета.")
    parser.add_argument("--list-formulas", action="store_true", help="Вывести список формул из файла.")
    parser.add_argument("--json", action="store_true", help="Вывести результат в формате JSON.")

    args = parser.parse_args()

    if args.list_formulas:
        formulas = load_formulas_from_markdown(args.formulas_file)
        if not formulas:
            print(f"В файле {args.formulas_file} именованные формулы не обнаружены или файл пуст.")
        else:
            print(f"Доступные формулы в {args.formulas_file}:")
            for k, v in formulas.items():
                print(f"- {k}: {v}")
        return

    expression = args.expr
    if not expression and args.formula_name:
        formulas = load_formulas_from_markdown(args.formulas_file)
        if args.formula_name not in formulas:
            print(f"ОШИБКА: Формула '{args.formula_name}' не найдена в {args.formulas_file}.", file=sys.stderr)
            sys.exit(1)
        expression = formulas.get(args.formula_name)

    if not expression:
        print("ОШИБКА: Необходимо указать формулу через --expr или --formula-name.", file=sys.stderr)
        sys.exit(1)

    try:
        result = evaluate_formula(expression=expression, variables=args.vars, calculation_name=args.name)
        if args.json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            print(format_calculation_report(result))
    except Exception as exc:
        print(f"ОШИБКА SYMPY: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
