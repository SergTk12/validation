"""
Скрипт для парсинга формул из normative_formulas.md и выполнения символьных
и численных расчетов через библиотеку SymPy.
"""

import argparse
import json
import math
import operator
import os
import re
import sys
import sympy


def _extract_braced_group(text: str, open_brace_idx: int) -> tuple[str, int] | None:
    """Извлекает содержимое сбалансированной группы `{...}` и индекс после `}`."""
    if open_brace_idx >= len(text) or text[open_brace_idx] != "{":
        return None
    depth = 0
    for idx in range(open_brace_idx, len(text)):
        ch = text[idx]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[open_brace_idx + 1 : idx], idx + 1
    return None


def _replace_latex_frac(text: str) -> str:
    r"""Заменяет все `\frac{A}{B}` (включая вложенные скобки) на `((A)/(B))`."""
    token = r"\frac"
    while token in text:
        pos = text.find(token)
        first_brace = pos + len(token)
        while first_brace < len(text) and text[first_brace].isspace():
            first_brace += 1
        num_res = _extract_braced_group(text, first_brace)
        if num_res is None:
            break
        num, after_num = num_res
        second_brace = after_num
        while second_brace < len(text) and text[second_brace].isspace():
            second_brace += 1
        den_res = _extract_braced_group(text, second_brace)
        if den_res is None:
            break
        denom, after_den = den_res
        text = text[:pos] + f"(({num})/({denom}))" + text[after_den:]
    return text


def _replace_latex_sqrt(text: str) -> str:
    r"""Заменяет все `\sqrt{A}` (включая вложенные скобки) на `sqrt(A)`."""
    token = r"\sqrt"
    while token in text:
        pos = text.find(token)
        brace_idx = pos + len(token)
        while brace_idx < len(text) and text[brace_idx].isspace():
            brace_idx += 1
        inner_res = _extract_braced_group(text, brace_idx)
        if inner_res is None:
            break
        inner, after_inner = inner_res
        text = text[:pos] + f"sqrt({inner})" + text[after_inner:]
    return text


def latex_to_sympy_string(expr_str: str) -> str:
    """
    Преобразует конструкции LaTeX в синтаксис SymPy для безопасного разбора.
    """
    cleaned = expr_str.strip()
    cleaned = cleaned.replace("$$", "").replace("$", "")
    cleaned = cleaned.replace(r"\_", "_")
    # Убираем LaTeX-пробелы до удаления обратных слэшей, чтобы `\,` не превращался в запятую
    for sp in (r"\,", r"\;", r"\:", r"\!", r"\ "):
        cleaned = cleaned.replace(sp, " ")

    if "=" in cleaned and not any(op in cleaned for op in ("==", "<=", ">=", "!=")):
        parts = cleaned.split("=")
        # Если в выражении есть цепочка равенств вида A = B = C (без пределов суммирования), берем правую часть
        if not any("_{" in part and "\\sum" in part for part in parts[:-1]):
            cleaned = parts[-1].strip()

    cleaned = cleaned.replace(r"\cdot", "*").replace(r"\times", "*")
    cleaned = cleaned.replace(r"\pm", "")
    cleaned = cleaned.replace(r"\left(", "(").replace(r"\right)", ")")
    cleaned = cleaned.replace(r"\left[", "(").replace(r"\right]", ")")
    cleaned = cleaned.replace(r"\left|", "|").replace(r"\right|", "|")

    # Нормализация текстовых оберток и диакритик LaTeX (\mathrm{k}, \bar{x}, \hat{x})
    cleaned = re.sub(r"\\(?:text|mathrm|mathbf|mathit)\{([^{}]+)\}", r"\1", cleaned)
    cleaned = re.sub(r"\\bar\{([A-Za-z0-9_]+)\}", r"bar_\1", cleaned)
    cleaned = re.sub(r"\\hat\{([A-Za-z0-9_]+)\}", r"hat_\1", cleaned)

    # Нормализация греческих букв и стандартных функций LaTeX
    cleaned = re.sub(r"\\Delta\s*_\s*\{([^{}]+)\}", r"delta_\1", cleaned)
    cleaned = re.sub(r"\\Delta\s*_\s*([A-Za-z0-9]+)", r"delta_\1", cleaned)
    cleaned = re.sub(r"\\Delta\s*([A-Za-z0-9]+)", r"delta_\1", cleaned)
    cleaned = cleaned.replace(r"\Delta", "delta")
    cleaned = cleaned.replace(r"\alpha", "alpha")
    cleaned = cleaned.replace(r"\sigma", "sigma")
    cleaned = cleaned.replace(r"\ln", "log").replace(r"\exp", "exp")
    cleaned = cleaned.replace(r"\min", "min").replace(r"\max", "max")

    cleaned = _replace_latex_frac(cleaned)
    cleaned = _replace_latex_sqrt(cleaned)

    # Нормализация нижних индексов x_{sub} -> x_sub (включая вложенные)
    sub_pattern = re.compile(r"([A-Za-z0-9_]+)_\{([A-Za-z0-9_]+)\}")
    while sub_pattern.search(cleaned):
        cleaned = sub_pattern.sub(r"\1_\2", cleaned)

    # Нормализация имен неопределенностей u_rel(X), u_c(X), u(X), U(X) до раскрытия фигурных скобок
    cleaned = re.sub(r"u_rel\(([A-Za-z0-9_]+)\)", r"u_rel_\1", cleaned)
    cleaned = re.sub(r"u_([A-Za-z0-9]+)\(([A-Za-z0-9_]+)\)", r"u_\1_\2", cleaned)
    cleaned = re.sub(r"\bu\(([A-Za-z0-9_]+)\)", r"u_\1", cleaned)
    cleaned = re.sub(r"\bU\(([A-Za-z0-9_]+)\)", r"U_\1", cleaned)

    cleaned = cleaned.replace("{", "(").replace("}", ")")
    cleaned = cleaned.replace("\\", "")
    cleaned = cleaned.replace("^", "**")

    # Повторная нормализация на случай оставшихся конструкций после раскрытия скобок
    cleaned = re.sub(r"u_\(rel\)\((\w+)\)", r"u_rel_\1", cleaned)
    cleaned = re.sub(r"\bu\((\w+)\)", r"u_\1", cleaned)
    cleaned = re.sub(r"\bU\((\w+)\)", r"U_\1", cleaned)
    cleaned = re.sub(r"u_rel\((\w+)\)", r"u_rel_\1", cleaned)

    # Преобразование модулей |x| в Abs(x)
    cleaned = re.sub(r"\|([^|]+)\|", r"Abs(\1)", cleaned)

    return re.sub(r"\s+", " ", cleaned).strip()


def load_formulas_from_markdown(md_path: str = "references/normative_formulas.md") -> dict:
    """
    Динамически извлекает именованные формулы из файла normative_formulas.md.
    Поддерживает форматы:
    - Блоки вида `имя_формулы: выражение` или `- **имя_формулы**: `выражение``
    - Заголовки разделов с последующими одиночными блоками формул $$...$$
      внутри этого же раздела (при условии корректного парсинга SymPy).
    """
    formulas = dict()
    if not os.path.exists(md_path):
        if md_path == "references/normative_formulas.md":
            project_root = os.path.dirname(
                os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            )
            project_root = os.path.dirname(project_root)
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

    # Разбираем секции по заголовкам, чтобы не захватывать $$...$$ из соседних разделов
    heading_matches = list(re.finditer(r"^(#{2,3})\s+(.+?)\s*$", content, re.MULTILINE))
    for idx, h_match in enumerate(heading_matches):
        heading = h_match.group(2)
        section_start = h_match.end()
        section_end = heading_matches[idx + 1].start() if idx + 1 < len(heading_matches) else len(content)
        section_body = content[section_start:section_end]

        clean_key = re.sub(r"\W+", "_", heading.strip().lower()).strip("_")
        if not clean_key or clean_key in formulas:
            continue

        math_match = re.search(r"\$\$(.+?)\$\$", section_body, re.DOTALL)
        if not math_match:
            continue
        expr = math_match.group(1).strip()
        if any(skip in expr for skip in (",", r"\quad", r"\text", r"\sum")):
            continue
        try:
            parsed = parse_sympy_expression(expr)
            # Отбрасываем случайные функциональные вызовы вида u_(x) или некорректные выражения
            if parsed.atoms(sympy.core.function.AppliedUndef):
                continue
            operator.setitem(formulas, clean_key, expr)
        except Exception:
            continue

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


def compile_formula(expression: str, arg_names: tuple | list):
    """
    Компилирует символьную формулу SymPy в числовую функцию с заданным порядком аргументов
    для высокопроизводительных расчетов (например, Монте-Карло) без хардкодинга формул.
    """
    parsed_expr = parse_sympy_expression(expression, variable_names=arg_names)
    free_symbols = {str(s) for s in parsed_expr.free_symbols}
    missing = free_symbols - {str(a) for a in arg_names}
    if missing:
        raise ValueError(
            f"Недостаточно аргументов для компиляции формулы '{expression}': отсутствуют {sorted(missing)}."
        )
    sym_args = [sympy.Symbol(str(name)) for name in arg_names]
    return sympy.lambdify(sym_args, parsed_expr, modules=[{"Abs": abs}, "math"])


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
    substituted_expr = parsed_expr.subs(sym_subs, simultaneous=True)
    calculated_value = float(substituted_expr.evalf())
    if not math.isfinite(calculated_value):
        raise ValueError(
            f"Результат вычисления не является конечным числом ({substituted_expr}). "
            f"Проверьте делители на ноль и область определения функции."
        )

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
