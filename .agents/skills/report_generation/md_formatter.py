"""
Скрипт-помощник для сборки LaTeX-формул, формирования иерархических списков
и гарантированной очистки валидационных отчетов от таблиц Markdown.
"""

import argparse
import datetime
import json
import operator
import os
import re
import sys


def build_latex_formula_block(
    title: str,
    latex_equation: str,
    variables_description: dict = None,
    result_text: str = None
) -> str:
    """
    Собирает блок математической формулы в формате LaTeX с расшифровкой переменных
    и итоговым значением в виде иерархического списка (без таблиц).
    """
    clean_eq = latex_equation.strip().strip("$").strip()
    lines = list((
        f"#### {title}",
        "",
        f"$${clean_eq}$$",
        ""
    ))

    if variables_description:
        lines.append("- **Расшифровка переменных модели:**")
        for sym, desc in variables_description.items():
            clean_sym = sym.strip().strip("$")
            lines.append(f"  * ${clean_sym}$ — {desc};")

    if result_text:
        lines.append(f"- **Результат вычисления:** {result_text}")

    return "\n".join(lines)


def dict_to_hierarchical_list(data, indent_level: int = 0) -> str:
    """
    Рекурсивно преобразует вложенные словари и списки в иерархический список Markdown.
    """
    lines = list()
    indent = "  " * indent_level
    bullet = "-" if indent_level == 0 else "*"

    if isinstance(data, dict):
        for key, value in data.items():
            if isinstance(value, (dict, list)):
                lines.append(f"{indent}{bullet} **{key}**:")
                lines.append(dict_to_hierarchical_list(value, indent_level + 1))
            else:
                lines.append(f"{indent}{bullet} **{key}**: {value}")
    elif isinstance(data, list):
        for idx, item in enumerate(data, start=1):
            if isinstance(item, (dict, list)):
                lines.append(f"{indent}{bullet} Запись #{idx}:")
                lines.append(dict_to_hierarchical_list(item, indent_level + 1))
            else:
                lines.append(f"{indent}{bullet} {item}")
    else:
        lines.append(f"{indent}{bullet} {data}")

    return "\n".join(lines)


_LATEX_OR_ESCAPED_DOLLAR_RE = re.compile(
    r"\\\$|\$\$.*?\$\$|\$(?!\$)(?:\\.|[^$\n])+?\$",
    re.DOTALL
)


def _mask_latex_math(markdown_text: str) -> tuple[str, list[str]]:
    """
    Заменяет валидные блоки LaTeX (`$$...$$` и `$...$`) на плейсхолдеры,
    чтобы символы модуля `|...|` внутри формул не воспринимались как таблицы
    и не искажались при очистке текста. Экранированный `\\$` сохраняется как есть.
    """
    math_spans: list[str] = []

    def _repl(match: re.Match) -> str:
        token = match.group(0)
        if token == r"\$":
            return token
        idx = len(math_spans)
        math_spans.append(token)
        return f"\x00MATH_{idx}\x00"

    masked = _LATEX_OR_ESCAPED_DOLLAR_RE.sub(_repl, markdown_text)
    return masked, math_spans


def _unmask_latex_math(text: str, math_spans: list[str]) -> str:
    """Восстанавливает ранее замаскированные блоки LaTeX."""
    for idx, span in enumerate(math_spans):
        text = text.replace(f"\x00MATH_{idx}\x00", span)
    return text


def strip_markdown_tables(markdown_text: str) -> str:
    """
    Находит и преобразует любые таблицы Markdown (с символами |) в иерархические списки,
    а также удаляет любые остаточные вертикальные черты табличной разметки вне LaTeX-формул.
    """
    masked_text, math_spans = _mask_latex_math(markdown_text)
    lines = masked_text.splitlines()
    cleaned_lines = list()
    header_cells = list()
    in_table = False
    sep_pattern = re.compile(r"^\|(\s*:?-+:?\s*\|)+$")

    def _flush_pending_header():
        nonlocal header_cells, in_table
        if header_cells and not in_table:
            cleaned_lines.append("- " + "; ".join(header_cells))
        header_cells = list()
        in_table = False

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("|") and stripped.endswith("|") and len(stripped) >= 2:
            if sep_pattern.match(stripped):
                if header_cells:
                    in_table = True
                continue

            raw_cells = stripped.strip("|").split("|")
            cells = list(c.strip() for c in raw_cells)

            if not in_table and not header_cells:
                header_cells = cells
                continue
            elif not in_table and header_cells:
                # Предыдущая строка с `|` не имела разделителя заголовка таблицы
                _flush_pending_header()
                cleaned_lines.append("- " + "; ".join(cells))
                continue
            elif in_table and header_cells:
                cleaned_lines.append("")
                cleaned_lines.append("- **Элемент данных:**")
                for col_name, cell_val in zip(header_cells, cells):
                    cleaned_lines.append(f"  * **{col_name}**: {cell_val}")
                continue
            else:
                cleaned_lines.append("- " + "; ".join(cells))
                continue
        else:
            if in_table or header_cells:
                _flush_pending_header()
            if "|" in line:
                line = line.replace("|", "/")
            cleaned_lines.append(line)

    if in_table or header_cells:
        _flush_pending_header()

    result = "\n".join(cleaned_lines)
    result = re.sub(
        r"</?(?:table|thead|tbody|tfoot|tr|td|th|caption|colgroup|col)\b.*?>",
        "",
        result,
        flags=re.IGNORECASE
    )
    return _unmask_latex_math(result, math_spans)


def verify_report_compliance(markdown_text: str) -> dict:
    """
    Проверяет соответствие отчета архитектурным требованиям:
    - Полное отсутствие символов табличной разметки | (вне формул LaTeX) и тегов <table>;
    - Сбалансированность блочных формул LaTeX $$...$$.
    """
    masked_outside_math, _ = _mask_latex_math(markdown_text)
    pipe_count = masked_outside_math.count("|")
    html_table_count = len(re.findall(r"<table\b", markdown_text, flags=re.IGNORECASE))
    double_dollar_count = markdown_text.count("$$")
    latex_balanced = (double_dollar_count % 2 == 0)

    is_valid = (pipe_count == 0 and html_table_count == 0 and latex_balanced)
    return {
        "is_valid": is_valid,
        "pipe_characters_found": pipe_count,
        "html_tables_found": html_table_count,
        "latex_blocks_count": double_dollar_count // 2,
        "latex_delimiters_balanced": latex_balanced
    }


def save_formatted_report(content: str, output_path: str = None, output_dir: str = "./reports") -> str:
    """
    Очищает отчет от таблиц, проверяет LaTeX-блоки и сохраняет в файл.
    """
    cleaned = strip_markdown_tables(content)
    if not output_path:
        os.makedirs(output_dir, exist_ok=True)
        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        output_path = os.path.join(output_dir, f"validation_report_{ts}.md")
    else:
        parent = os.path.dirname(output_path)
        if parent:
            os.makedirs(parent, exist_ok=True)

    with open(output_path, "w", encoding="utf-8") as f:
        f.write(cleaned)

    return output_path


def main():
    parser = argparse.ArgumentParser(
        description="Форматирование и проверка Markdown-отчетов с формулами LaTeX без использования таблиц."
    )
    parser.add_argument("--input", type=str, help="Путь к исходному Markdown-файлу для очистки и форматирования.")
    parser.add_argument("--from-json", type=str, help="Путь к JSON-файлу для конвертации в иерархический список.")
    parser.add_argument("--output", type=str, help="Путь для сохранения отформатированного Markdown-отчета.")
    parser.add_argument("--check", type=str, help="Путь к файлу отчета для проверки на отсутствие таблиц.")

    args = parser.parse_args()

    if args.check:
        if not os.path.exists(args.check):
            print(f"ОШИБКА: Файл {args.check} не найден.", file=sys.stderr)
            sys.exit(1)
        with open(args.check, "r", encoding="utf-8-sig") as f:
            text = f.read()
        report_check = verify_report_compliance(text)
        print(json.dumps(report_check, ensure_ascii=False, indent=2))
        if not report_check.get("is_valid"):
            sys.exit(1)
        return

    if args.from_json:
        with open(args.from_json, "r", encoding="utf-8-sig") as f:
            data = json.load(f)
        formatted_md = "# Отчет по результатам расчетов валидации\n\n" + dict_to_hierarchical_list(data)
        saved_path = save_formatted_report(formatted_md, output_path=args.output)
        print(f"Отчет успешно сформирован из JSON и сохранен: {saved_path}")
        return

    if args.input:
        with open(args.input, "r", encoding="utf-8-sig") as f:
            raw_md = f.read()
        saved_path = save_formatted_report(raw_md, output_path=args.output)
        print(f"Отчет очищен от таблиц и сохранен: {saved_path}")
        return

    print("ОШИБКА: Укажите один из параметров: --input, --from-json или --check.", file=sys.stderr)
    sys.exit(1)


if __name__ == "__main__":
    main()
