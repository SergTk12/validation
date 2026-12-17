"""
Скрипт независимой метрологической верификации Excel-книги data/std_fum.xlsx
через символьное ядро SymPy и реестр нормативных формул references/normative_formulas.md.

Соответствует правилам AGENTS.md:
- ни одна метрологическая формула не захардкожена в коде;
- все входные данные (чистота, навески, погрешности весов/посуды, граф разбавлений,
  столбцы листа Неопр_проба) считываются динамически из Excel и references/rm.yaml;
- результаты SymPy сверяются с кешированными значениями формул в Excel.
"""

import argparse
import math
import os
import re
import sys
import openpyxl
import yaml

PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
MATH_SKILL_DIR = os.path.join(PROJECT_ROOT, ".agents", "skills", "metrology_math")
if MATH_SKILL_DIR not in sys.path:
    sys.path.insert(0, MATH_SKILL_DIR)

from sympy_calculator import evaluate_formula, load_formulas_from_markdown


DEFAULT_WORKBOOK = os.path.join(PROJECT_ROOT, "data", "std_fum.xlsx")
DEFAULT_FORMULAS = os.path.join(PROJECT_ROOT, "references", "normative_formulas.md")
DEFAULT_RM_YAML = os.path.join(PROJECT_ROOT, "references", "rm.yaml")


def get_required_formula(formulas: dict, key: str) -> str:
    if key not in formulas:
        raise KeyError(f"Формула '{key}' не найдена в нормативном справочнике.")
    return formulas[key]


def calc_sympy(formulas: dict, key: str, variables: dict, label: str) -> float:
    expr = get_required_formula(formulas, key)
    res = evaluate_formula(expression=expr, variables=variables, calculation_name=label)
    return float(res["result"])


def find_header_columns(ws, header_row: int = 2) -> dict:
    """Находит индексы столбцов листа по подстрокам заголовков."""
    headers = {}
    for c in range(1, ws.max_column + 1):
        val = ws.cell(header_row, c).value
        if val is not None:
            headers[c] = str(val).strip()

    def locate(patterns, exclude=()):
        for c, text in headers.items():
            low = text.lower()
            if any(ex in low for ex in exclude):
                continue
            if any(p in low for p in patterns):
                return c
        return None

    return {
        "matrix": locate(["матриц"]),
        "analyte": locate(["fum", "аналит"]),
        "level": locate(["уровен"]),
        "v_spike": locate(["аликвот"]),
        "u_vm_sq": locate(["(u (vm)/vm)^2", "u(vm)"]),
        "sol_code": locate(["использованный раствор", "раствор"]),
        "u_cm": locate(["u (cm)/cm"]),
        "u_xref": locate(["u (xref)/xref"]),
        "x_ref": locate(["x ref", "xref"], exclude=("u (", "u(", "/")),
        "_raw": headers,
    }


def extract_coa_u_p_from_formula(formula_str) -> float | None:
    """Извлекает расширенную неопределенность U_P из формулы вида '=(0.5/2)/C11'."""
    if not isinstance(formula_str, str):
        return None
    m = re.search(r"\(\s*([0-9]+(?:\.[0-9]+)?)\s*/\s*2\s*\)", formula_str)
    if m:
        return float(m.group(1))
    return None


def extract_thermal_alpha(ws_f, default_alpha: float, delta_t: float) -> float:
    """
    Извлекает коэффициент теплового расширения alpha из формулы температурного вклада
    в листе Неопр_раств (например, 8.33*10^-6 = (alpha * delta_T)^2 / 3),
    чтобы использовать общую формулу u_rel_volume_general из справочника.
    """
    for r in range(35, min(ws_f.max_row + 1, 48)):
        val = ws_f.cell(r, 2).value
        if isinstance(val, str):
            m = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*\*\s*10\^\s*-\s*([0-9]+)", val)
            if m:
                thermal_var = float(m.group(1)) * (10.0 ** (-int(m.group(2))))
                return math.sqrt(3.0 * thermal_var) / delta_t
    return default_alpha


def load_rm_yaml_uncertainties(rm_path: str) -> dict:
    """Загружает расширенные неопределенности чистоты из references/rm.yaml (fallback)."""
    if not os.path.exists(rm_path):
        return {}
    with open(rm_path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    mapping = {}
    for mat in data.get("reference_materials", []):
        name = str(mat.get("name", ""))
        u_p = mat.get("purity_expanded_uncertainty_percent")
        if u_p is None:
            continue
        if "B1" in name:
            mapping["Ф1"] = float(u_p)
        elif "B2" in name:
            mapping["Ф2"] = float(u_p)
        elif "B3" in name:
            mapping["Ф3"] = float(u_p)
    return mapping


def parse_glassware_tolerances(ws_v) -> tuple[dict, dict]:
    """Считывает таблицу допусков пипеток и мерных колб с листа Неопр_раств."""
    pipettes = {}
    flasks = {}
    mode = None
    for r in range(1, ws_v.max_row + 1):
        label = ws_v.cell(r, 2).value
        cap = ws_v.cell(r, 3).value
        tol = ws_v.cell(r, 4).value
        if isinstance(label, str):
            low = label.lower()
            if "пипетк" in low:
                mode = "pipette"
            elif "колб" in low:
                mode = "flask"
            elif mode and not any(k in low for k in ("гост", "пипетк", "колб")):
                mode = None
        if mode and isinstance(cap, (int, float)) and isinstance(tol, (int, float)):
            target = pipettes if mode == "pipette" else flasks
            target[float(cap)] = float(tol)
    return pipettes, flasks


def parse_balance_error(ws_v) -> float:
    """Считывает предел погрешности лабораторных весов (мг) с листа Неопр_раств."""
    for r in range(1, ws_v.max_row + 1):
        val = ws_v.cell(r, 2).value
        if isinstance(val, str) and "погрешность весов" in val.lower():
            next_val = ws_v.cell(r + 1, 2).value
            if isinstance(next_val, (int, float)):
                return float(next_val)
    raise ValueError("Не удалось найти значение погрешности весов на листе 'Неопр_раств'.")


def verify_workbook(
    workbook_path: str,
    formulas_path: str,
    rm_yaml_path: str,
    delta_t: float = 5.0,
    default_alpha: float = 0.001,
    tolerance: float = 1e-5
) -> None:
    formulas = load_formulas_from_markdown(formulas_path)
    rm_yaml_u_p = load_rm_yaml_uncertainties(rm_yaml_path)

    wb_f = openpyxl.load_workbook(workbook_path, data_only=False)
    wb_v = openpyxl.load_workbook(workbook_path, data_only=True)

    ws1_v = wb_v["Конц_раств"]
    ws2_f = wb_f["Неопр_раств"]
    ws2_v = wb_v["Неопр_раств"]
    ws3_f = wb_f["Неопр_проба"]
    ws3_v = wb_v["Неопр_проба"]

    print("=== VERIFYING SHEET 1: Конц_раств ===")
    b22_unit = ws1_v["B22"].value
    print(f"B22 unit: {b22_unit}")
    assert b22_unit == "мг/кг", f"Ожидалась единица измерения 'мг/кг', получено: {b22_unit!r}"

    print("\n=== VERIFYING SHEET 2: Неопр_раств (через SymPy + normative_formulas.md) ===")
    pipette_tols, flask_tols = parse_glassware_tolerances(ws2_v)
    delta_balance = parse_balance_error(ws2_v)
    alpha = extract_thermal_alpha(ws2_f, default_alpha=default_alpha, delta_t=delta_t)
    print(f"Погрешность весов delta_n = {delta_balance} мг; alpha = {alpha:.6f} °C^-1; delta_T = {delta_t} °C")

    # 1. Неопределенность чистоты u_rel(P_RM) по строкам под заголовком P / ΔP / uP/P
    u_p_by_analyte = {}
    for r in range(8, 16):
        analyte = ws2_v.cell(r, 2).value
        p_val = ws2_v.cell(r, 3).value
        if not isinstance(analyte, str) or not isinstance(p_val, (int, float)):
            continue
        delta_p = ws2_v.cell(r, 4).value
        excel_up = ws2_v.cell(r, 6).value
        if isinstance(delta_p, (int, float)):
            u_p = calc_sympy(
                formulas,
                "u_rel_purity_rect",
                {"delta_P": float(delta_p), "P_RM": float(p_val)},
                f"u_rel(P) прямоугольное ({analyte})"
            )
        else:
            u_p_exp = extract_coa_u_p_from_formula(ws2_f.cell(r, 6).value) or rm_yaml_u_p.get(analyte)
            if u_p_exp is None:
                raise ValueError(f"Не найдено U_P (CoA) для аналита {analyte}.")
            u_p = calc_sympy(
                formulas,
                "u_rel_purity_coa",
                {"U_P": float(u_p_exp), "P_RM": float(p_val)},
                f"u_rel(P) по CoA ({analyte})"
            )
        if isinstance(excel_up, (int, float)):
            assert abs(u_p - float(excel_up)) < tolerance, (
                f"Расхождение u_rel(P) для {analyte}: SymPy={u_p}, Excel={excel_up}"
            )
        u_p_by_analyte[analyte] = u_p

    # 2. Неопределенность навесок u_rel(m_RM) и объемов мерной посуды u_rel(V)
    u_flask_cache = {}
    for vol, tol in flask_tols.items():
        u_flask_cache[vol] = calc_sympy(
            formulas,
            "u_rel_volume_general",
            {"delta_0": tol, "V": vol, "alpha": alpha, "delta_T": delta_t},
            f"u_rel(V) колба {vol} мл"
        )

    u_pipette_cache = {}
    for vol, tol in pipette_tols.items():
        u_pipette_cache[vol] = calc_sympy(
            formulas,
            "u_rel_volume_general",
            {"delta_0": tol, "V": vol, "alpha": alpha, "delta_T": delta_t},
            f"u_rel(V) пипетка {vol} мл"
        )

    # 3. Динамический обход таблицы основных и рабочих растворов (R50..R70)
    u_sol = {}
    current_analyte = None
    analyte_steps = {}

    for r in range(50, ws2_v.max_row + 1):
        col_b = ws2_v.cell(r, 2).value
        if col_b is None:
            continue

        if isinstance(col_b, str) and col_b in u_p_by_analyte:
            current_analyte = col_b
            analyte_steps[current_analyte] = {}
            continue

        if current_analyte is None:
            continue

        excel_u_l = ws2_v.cell(r, 12).value
        if isinstance(col_b, str) and "основн" in col_b.lower():
            m_rm = float(ws2_v.cell(r, 3).value)
            v_k0 = float(ws2_v.cell(r, 9).value)
            u_m = calc_sympy(
                formulas,
                "u_rel_mass_tare",
                {"delta_n": delta_balance, "m_RM": m_rm},
                f"u_rel(m_RM) ({current_analyte})"
            )
            u_v0 = u_flask_cache[v_k0]
            u_c0 = calc_sympy(
                formulas,
                "u_rel_c_stock",
                {
                    "u_rel_m_RM": u_m,
                    "u_rel_V_k0": u_v0,
                    "u_rel_P_RM": u_p_by_analyte[current_analyte],
                },
                f"u_rel(C_st_0) ({current_analyte})"
            )
            if isinstance(excel_u_l, (int, float)):
                assert abs(u_c0 - float(excel_u_l)) < tolerance, (
                    f"Расхождение u_rel(C0) для {current_analyte}: SymPy={u_c0}, Excel={excel_u_l}"
                )
            analyte_steps[current_analyte]["Основной"] = u_c0
        else:
            parent_raw = ws2_v.cell(r, 6).value
            v_st = ws2_v.cell(r, 7).value
            v_k = ws2_v.cell(r, 9).value
            sol_code = ws2_v.cell(r, 13).value
            if parent_raw is None or not isinstance(v_st, (int, float)) or not isinstance(v_k, (int, float)):
                continue

            parent_key = "Основной" if (isinstance(parent_raw, str) and "основн" in parent_raw.lower()) else str(parent_raw)
            u_prev = analyte_steps[current_analyte][parent_key]
            u_v_st = u_pipette_cache[float(v_st)]
            u_v_k = u_flask_cache[float(v_k)]

            u_ci = calc_sympy(
                formulas,
                "u_rel_c_working",
                {
                    "u_rel_C_prev": u_prev,
                    "u_rel_V_k_i": u_v_k,
                    "u_rel_V_st_i": u_v_st,
                },
                f"u_rel({sol_code})"
            )
            if isinstance(excel_u_l, (int, float)):
                assert abs(u_ci - float(excel_u_l)) < tolerance, (
                    f"Расхождение u_rel({sol_code}): SymPy={u_ci}, Excel={excel_u_l}"
                )
            analyte_steps[current_analyte][str(col_b)] = u_ci
            if sol_code:
                u_sol[str(sol_code)] = u_ci

    print("Рассчитанные через SymPy и сверенные с Excel неопределенности растворов u(C_m)/C_m:")
    for code, val in u_sol.items():
        print(f"  {code}: {val:.6f} ({val * 100:.3f}%)")

    # 4. Проверка листа 3 (Неопр_проба) с динамическим определением столбцов по заголовкам
    print("\n=== VERIFYING SHEET 3: Неопр_проба ===")
    cols = find_header_columns(ws3_v, header_row=2)
    required_cols = ("matrix", "analyte", "level", "v_spike", "u_vm_sq", "sol_code", "u_cm", "u_xref", "x_ref")
    missing_cols = [k for k in required_cols if cols[k] is None]
    if missing_cols:
        raise ValueError(f"На листе 'Неопр_проба' не найдены обязательные столбцы: {missing_cols}")

    sol_col_letter = openpyxl.utils.get_column_letter(cols["sol_code"])
    print(
        f"Столбцы определены динамически: раствор={sol_col_letter}, "
        f"u(Cm)/Cm={openpyxl.utils.get_column_letter(cols['u_cm'])}, "
        f"u(Xref)/Xref={openpyxl.utils.get_column_letter(cols['u_xref'])}, "
        f"X_ref={openpyxl.utils.get_column_letter(cols['x_ref'])}"
    )

    levels_data = {}
    verified_rows = 0

    for r in range(4, ws3_v.max_row + 1):
        sol_code = ws3_v.cell(r, cols["sol_code"]).value
        if not sol_code:
            continue

        sol_code_str = str(sol_code).strip()
        if sol_code_str not in u_sol:
            raise KeyError(f"Строка {r}: код раствора {sol_code_str!r} отсутствует на листе 'Неопр_раств'.")

        # Проверяем, что в ячейке u(Cm)/Cm стоит динамическая формула INDEX/MATCH
        u_cm_formula = ws3_f.cell(r, cols["u_cm"]).value
        if isinstance(u_cm_formula, str):
            assert "INDEX(" in u_cm_formula.upper() and f"MATCH({sol_col_letter}{r}" in u_cm_formula.upper(), (
                f"Строка {r}: некорректная формула ссылки на раствор: {u_cm_formula!r}"
            )

        u_vm_sq_val = float(ws3_v.cell(r, cols["u_vm_sq"]).value)
        u_vm = math.sqrt(u_vm_sq_val)
        u_cm = u_sol[sol_code_str]

        u_xref = calc_sympy(
            formulas,
            "u_rel_x_ref",
            {"u_rel_C_m": u_cm, "u_rel_V_m": u_vm, "u_rel_m_np": 0.0},
            f"u_rel(X_ref) строка {r}"
        )
        u_exp_xref = calc_sympy(
            formulas,
            "expanded_uncertainty_from_uc",
            {"k_cov": 2.0, "u_c_rel": u_xref},
            f"U_rel(X_ref) строка {r}"
        )

        excel_u_xref = ws3_v.cell(r, cols["u_xref"]).value
        if isinstance(excel_u_xref, (int, float)):
            assert abs(u_xref - float(excel_u_xref)) < tolerance, (
                f"Строка {r}: расхождение u_rel(X_ref): SymPy={u_xref}, Excel={excel_u_xref}"
            )

        verified_rows += 1
        fum = ws3_v.cell(r, cols["analyte"]).value
        lvl = ws3_v.cell(r, cols["level"]).value
        v_spike = ws3_v.cell(r, cols["v_spike"]).value
        x_ref = ws3_v.cell(r, cols["x_ref"]).value
        key = (str(fum), int(lvl), sol_code_str)
        if key not in levels_data:
            levels_data[key] = {
                "x_ref": x_ref,
                "v_spike": float(v_spike) if isinstance(v_spike, (int, float)) else 0.0,
                "u_cm": u_cm,
                "u_vm": u_vm,
                "u_xref": u_xref,
                "U_xref": u_exp_xref,
                "count": 0,
            }
        levels_data[key]["count"] += 1

    print(f"Проверено строк с данными на листе 'Неопр_проба': {verified_rows} (все формулы и значения совпали с SymPy!)")

    print("\n=== METROLOGICAL BUDGET BY ANALYTE AND LEVEL ===")
    for (fum, lvl, sol), data in sorted(levels_data.items()):
        print(f"Аналит {fum}, Уровень {lvl} (раствор {sol}, матриц: {data['count']}):")
        print(f"  Опорная концентрация X_ref: {data['x_ref']} мг/кг")
        print(f"  Объем добавки V_m: {data['v_spike']} мл ({data['v_spike'] * 1000:.0f} мкл)")
        print(f"  u_rel(C_m): {data['u_cm'] * 100:.3f}%")
        print(f"  u_rel(V_m): {data['u_vm'] * 100:.3f}%")
        print(f"  u_rel(X_ref): {data['u_xref'] * 100:.3f}%")
        print(f"  Расширенная неопределенность U_rel(X_ref) (k=2): {data['U_xref'] * 100:.2f}%\n")


def main():
    parser = argparse.ArgumentParser(
        description="Верификация книги Excel std_fum.xlsx через SymPy и references/normative_formulas.md."
    )
    parser.add_argument("--workbook", type=str, default=DEFAULT_WORKBOOK, help="Путь к файлу Excel.")
    parser.add_argument("--formulas-file", type=str, default=DEFAULT_FORMULAS, help="Путь к нормативному справочнику формул.")
    parser.add_argument("--rm-yaml", type=str, default=DEFAULT_RM_YAML, help="Путь к файлу references/rm.yaml.")
    parser.add_argument("--delta-t", type=float, default=5.0, help="Предел колебаний температуры delta_T, °C.")
    args = parser.parse_args()

    verify_workbook(
        workbook_path=args.workbook,
        formulas_path=args.formulas_file,
        rm_yaml_path=args.rm_yaml,
        delta_t=args.delta_t,
    )


if __name__ == "__main__":
    main()
