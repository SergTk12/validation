import argparse
import os
import openpyxl

PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
DEFAULT_WORKBOOK = os.path.join(PROJECT_ROOT, "data", "std_fum.xlsx")


def find_sheet3_columns(ws3) -> dict:
    """Находит индексы столбцов листа 'Неопр_проба' по заголовкам 2-й строки."""
    headers = {}
    for c in range(1, ws3.max_column + 1):
        val = ws3.cell(2, c).value
        if val is not None:
            headers[c] = str(val).strip().lower()

    def locate(patterns):
        for c, text in headers.items():
            if any(p in text for p in patterns):
                return c
        return None

    return {
        "sol_code": locate(["использованный раствор", "раствор"]),
        "u_cm": locate(["u (cm)/cm"]),
        "u_xref": locate(["u (xref)/xref"]),
    }


def apply_and_verify(wb_path: str = DEFAULT_WORKBOOK) -> None:
    if not os.path.exists(wb_path):
        raise FileNotFoundError(f"Файл данных не найден: {wb_path}")

    wb = openpyxl.load_workbook(wb_path)
    ws1 = wb["Конц_раств"]
    ws3 = wb["Неопр_проба"]
    modified = False

    # 1. Sheet 1: Fix unit typo in B22
    if ws1["B22"].value == "мкг/кг":
        ws1["B22"].value = "мг/кг"
        modified = True
        print("Fixed Sheet 1 B22: 'мкг/кг' -> 'мг/кг'")

    # 2. Sheet 3: Fix header in J2
    if ws3["J2"].value == "Внесенная аиквота, мл":
        ws3["J2"].value = "Внесенная аликвота, мл"
        modified = True
        print("Fixed Sheet 3 J2: 'Внесенная аиквота, мл' -> 'Внесенная аликвота, мл'")

    # 3. Sheet 3: Verify/update dynamic INDEX/MATCH formulas linking to Неопр_раств
    cols = find_sheet3_columns(ws3)
    sol_col_idx = cols["sol_code"]
    u_cm_col_idx = cols["u_cm"]
    u_xref_col_idx = cols["u_xref"]

    if not sol_col_idx or not u_cm_col_idx or not u_xref_col_idx:
        raise ValueError(f"Не найдены обязательные столбцы на листе 'Неопр_проба': {cols}")

    sol_col_letter = openpyxl.utils.get_column_letter(sol_col_idx)
    updated_rows = 0
    checked_rows = 0

    for r in range(4, 85):
        sol_val = ws3.cell(r, sol_col_idx).value
        if not sol_val:
            continue
        checked_rows += 1
        current_formula = ws3.cell(r, u_cm_col_idx).value
        expected_match = f"MATCH({sol_col_letter}{r}"
        if not (isinstance(current_formula, str) and "INDEX(" in current_formula.upper() and expected_match in current_formula.upper()):
            ws3.cell(r, u_cm_col_idx).value = (
                f"=INDEX(Неопр_раств!$L$52:$L$66, MATCH({sol_col_letter}{r}, Неопр_раств!$M$52:$M$66, 0))"
            )
            modified = True
            updated_rows += 1

    print(
        f"Checked {checked_rows} rows in Sheet 3 "
        f"(sol={sol_col_letter}, u_cm={openpyxl.utils.get_column_letter(u_cm_col_idx)}, "
        f"u_xref={openpyxl.utils.get_column_letter(u_xref_col_idx)}); updated={updated_rows}."
    )

    if modified:
        wb.save(wb_path)
        print("Workbook saved successfully to", wb_path)
    else:
        print("All values and formulas are already up to date; no overwrite needed:", wb_path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Проверка и актуализация формул в data/std_fum.xlsx.")
    parser.add_argument("--workbook", type=str, default=DEFAULT_WORKBOOK, help="Путь к файлу std_fum.xlsx.")
    args = parser.parse_args()
    apply_and_verify(args.workbook)
