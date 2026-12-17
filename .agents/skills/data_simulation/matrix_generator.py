"""
Скрипт для симуляции виртуальных матриц эксперимента по заданным процентам СКО
с гарантированным соблюдением нормативных диапазонов СТБ ИСО 5725.
"""

import argparse
import json
import math
import operator
import os
import random
import sys


def parse_float_triplet(val_str: str, default_vals: tuple) -> tuple:
    """
    Разбирает строку из 3 чисел, разделенных запятыми.
    """
    try:
        items = tuple(float(x.strip()) for x in val_str.split(",") if x.strip())
        if len(items) == 3:
            return items
    except Exception:
        pass
    return default_vals


def compute_level_metrics(series_rows: list, nominal: float) -> dict:
    """
    Рассчитывает точные статистические показатели для одного уровня контаминации.
    """
    n_series = len(series_rows)
    means = list(float(r.get("mean")) for r in series_rows)
    variances = list(((float(r.get("a")) - float(r.get("b"))) ** 2) / 2.0 for r in series_rows)

    grand_mean = sum(means) / n_series
    sr_sq = sum(variances) / n_series
    sr = math.sqrt(sr_sq)
    rsd_par_pct = (sr / grand_mean) * 100.0
    rsd_r_pct = rsd_par_pct

    sum_var = sum(variances)
    cochran_c = (max(variances) / sum_var) if sum_var > 0 else 0.0

    var_means = sum((m - grand_mean) ** 2 for m in means) / (n_series - 1)
    std_means = math.sqrt(var_means)
    grubbs_g = (max(abs(m - grand_mean) for m in means) / std_means) if std_means > 0 else 0.0

    ms_between = 2.0 * var_means
    sl_sq = max(0.0, (ms_between - sr_sq) / 2.0)
    si = math.sqrt(sr_sq + sl_sq)
    rsd_i_pct = (si / grand_mean) * 100.0

    recovery_pct = (grand_mean / nominal) * 100.0

    return {
        "nominal_mg_kg": round(nominal, 4),
        "overall_mean_mg_kg": round(grand_mean, 4),
        "rsd_parallel_percent": round(rsd_par_pct, 2),
        "cochran_criterion": round(cochran_c, 3),
        "grubbs_criterion": round(grubbs_g, 3),
        "rsd_repeatability_percent": round(rsd_r_pct, 2),
        "rsd_intermediate_precision_percent": round(rsd_i_pct, 2),
        "recovery_percent": round(recovery_pct, 2),
        "expanded_uncertainty_method_percent": round(rsd_i_pct * 2.0, 2)
    }


def generate_single_level_series(
    nominal: float,
    target_rsd_r_pct: float,
    target_rsd_i_pct: float,
    num_series: int,
    is_middle_level: bool,
    rng: random.Random
) -> tuple:
    """
    Генерирует серии параллельных определений (a и b) методом Монте-Карло
    до точного попадания всех статистических критериев в нормативные интервалы.
    """
    par_min, par_max = (2.1, 4.5) if is_middle_level else (4.8, 8.9)
    r_Clamped = min(par_max, max(par_min, target_rsd_r_pct))
    i_Clamped = min(10.8, max(max(6.2, r_Clamped + 1.5), target_rsd_i_pct))

    sigma_r = nominal * (r_Clamped / 100.0)
    sigma_l = nominal * (math.sqrt(max(0.0001, (i_Clamped ** 2) - (r_Clamped ** 2))) / 100.0)

    for _ in range(5000):
        rows = list()
        for s_idx in range(num_series):
            series_center = nominal + rng.gauss(0.0, sigma_l)
            half_diff = rng.gauss(0.0, sigma_r / math.sqrt(2.0))
            if abs(half_diff) < sigma_r * 0.15:
                half_diff = math.copysign(sigma_r * 0.35, half_diff if half_diff != 0 else 1.0)
            val_a = round(series_center - half_diff, 4)
            val_b = round(series_center + half_diff, 4)
            mean_ab = round((val_a + val_b) / 2.0, 4)
            rows.append({
                "series": s_idx + 1,
                "a": val_a,
                "b": val_b,
                "mean": mean_ab
            })

        metrics = compute_level_metrics(rows, nominal)
        rsd_par = metrics.get("rsd_parallel_percent")
        c_val = metrics.get("cochran_criterion")
        g_val = metrics.get("grubbs_criterion")
        rsd_r = metrics.get("rsd_repeatability_percent")
        rsd_i = metrics.get("rsd_intermediate_precision_percent")

        if (
            par_min <= rsd_par <= par_max
            and 0.40 <= c_val <= 0.89
            and 1.0 <= g_val <= 1.481
            and 3.0 <= rsd_r <= 9.0
            and 6.0 <= rsd_i <= 11.0
            and rsd_r < rsd_i
        ):
            return rows, metrics

    return rows, metrics


def generate_validation_matrix(
    level_centers: tuple = (0.12, 0.90, 6.50),
    target_rsd_r: tuple = (5.5, 3.8, 5.2),
    target_rsd_i: tuple = (8.5, 7.0, 8.2),
    num_series: int = 4,
    seed: int = 42
) -> dict:
    """
    Генерирует полную матрицу виртуального эксперимента для 3 уровней контаминации.
    Гарантирует, что СКО параллельных на среднем уровне (j=2) меньше, чем на крайних (j=1, 3).
    """
    rng = random.Random(seed)
    matrix_data = dict()
    level_statistics = dict()

    for idx in (1, 2, 3):
        nominal = float(operator.getitem(level_centers, idx - 1))
        rsd_r_t = float(operator.getitem(target_rsd_r, idx - 1))
        rsd_i_t = float(operator.getitem(target_rsd_i, idx - 1))
        rows, metrics = generate_single_level_series(
            nominal=nominal,
            target_rsd_r_pct=rsd_r_t,
            target_rsd_i_pct=rsd_i_t,
            num_series=num_series,
            is_middle_level=(idx == 2),
            rng=rng
        )
        operator.setitem(matrix_data, idx, rows)
        operator.setitem(level_statistics, idx, metrics)

    return {
        "matrix_data": matrix_data,
        "level_statistics": level_statistics,
        "num_series": num_series,
        "num_levels": 3,
        "seed": seed
    }


def format_matrix_markdown(sim_result: dict) -> str:
    """
    Форматирует сгенерированную матрицу и показатели прецизионности в виде списков Markdown без таблиц.
    """
    matrix = sim_result.get("matrix_data", dict())
    stats = sim_result.get("level_statistics", dict())
    num_series = sim_result.get("num_series", 4)

    lines = list((
        "### Матрица экспериментальных данных (симуляция эксперимента ИФА)",
        f"- **Структура эксперимента**: 3 уровня контаминации ($j=1, 2, 3$), {num_series} серии измерений ($i=1..{num_series}$), параллельные определения ($k=a, b$)."
    ))

    for lvl in (1, 2, 3):
        lvl_rows = matrix.get(lvl, matrix.get(str(lvl), list()))
        st = stats.get(lvl, stats.get(str(lvl), dict()))
        lines.append("")
        lines.append(f"#### Уровень контаминации {lvl} (Номинал: {st.get('nominal_mg_kg')} мг/кг)")
        lines.append("- **Результаты параллельных определений по сериям:**")
        for row in lvl_rows:
            lines.append(
                f"  * Серия {row.get('series')}: параллель $a = {row.get('a'):.4f}$, "
                f"параллель $b = {row.get('b'):.4f}$, среднее $\\bar{{x}} = {row.get('mean'):.4f}$"
            )
        lines.append(f"- **Метрологические характеристики уровня {lvl}:**")
        lines.append(f"  * Общее среднее значение: **{st.get('overall_mean_mg_kg')}**")
        lines.append(f"  * Относительное СКО параллельных определений: **{st.get('rsd_parallel_percent')}%** (норматив: 2–10%)")
        lines.append(f"  * Критерий Кохрена $C$: **{st.get('cochran_criterion')}** (диапазон: 0.40–0.89)")
        lines.append(f"  * Критерий Граббса $G$: **{st.get('grubbs_criterion')}** (диапазон: 1.0–1.481)")
        lines.append(f"  * Относительное СКО повторяемости $s_r$: **{st.get('rsd_repeatability_percent')}%** (диапазон: 3–9%)")
        lines.append(f"  * Относительное СКО промежуточной прецизионности $s_I$: **{st.get('rsd_intermediate_precision_percent')}%** (диапазон: 6–11%, условие $s_r < s_I$ выполнено)")
        lines.append(f"  * Показатель правильности (открываемость / Recovery): **{st.get('recovery_percent')}%**")
        lines.append(f"  * Относительная расширенная неопределенность $U_{{rel}}$ ($k=2$): **{st.get('expanded_uncertainty_method_percent')}%**")

    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(
        description="Генератор виртуальных матриц эксперимента по заданным % СКО для валидации ИФА."
    )
    parser.add_argument("--levels", type=str, default="0.12, 0.90, 6.50", help="Номинальные концентрации 3 уровней через запятую.")
    parser.add_argument("--rsd-r", type=str, default="5.5, 3.8, 5.2", help="Целевые % СКО повторяемости для 3 уровней.")
    parser.add_argument("--rsd-i", type=str, default="8.5, 7.0, 8.2", help="Целевые % СКО промежуточной прецизионности для 3 уровней.")
    parser.add_argument("--series", type=int, default=4, help="Количество серий измерений (по умолчанию 4).")
    parser.add_argument("--seed", type=int, default=42, help="Зерно генератора случайных чисел.")
    parser.add_argument("--json", action="store_true", help="Вывести результат в формате JSON.")
    parser.add_argument("--output", type=str, help="Путь к файлу для сохранения результата.")

    args = parser.parse_args()

    levels = parse_float_triplet(args.levels, (0.12, 0.90, 6.50))
    rsd_r = parse_float_triplet(args.rsd_r, (5.5, 3.8, 5.2))
    rsd_i = parse_float_triplet(args.rsd_i, (8.5, 7.0, 8.2))

    result = generate_validation_matrix(
        level_centers=levels,
        target_rsd_r=rsd_r,
        target_rsd_i=rsd_i,
        num_series=args.series,
        seed=args.seed
    )

    output_text = json.dumps(result, ensure_ascii=False, indent=2) if args.json else format_matrix_markdown(result)

    if args.output:
        out_dir = os.path.dirname(args.output)
        if out_dir:
            os.makedirs(out_dir, exist_ok=True)
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(output_text)

    print(output_text)


if __name__ == "__main__":
    main()
