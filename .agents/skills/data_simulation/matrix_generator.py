"""
Скрипт для симуляции виртуальных матриц эксперимента по заданным процентам СКО
с гарантированным соблюдением нормативных диапазонов СТБ ИСО 5725.
Все расчетные модели извлекаются из references/normative_formulas.md через SymPy
(принцип SSOT правил AGENTS.md).
"""

import argparse
import json
import math
import operator
import os
import random
import sys

_CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
_MATH_SKILL_DIR = os.path.join(os.path.dirname(_CURRENT_DIR), "metrology_math")
if _MATH_SKILL_DIR not in sys.path:
    sys.path.insert(0, _MATH_SKILL_DIR)

from sympy_calculator import compile_formula, load_formulas_from_markdown
from statistics import anova_precision_analysis, cochran_test, grubbs_test


def _precision_decimals(nominal: float) -> int:
    """Определяет число знаков после запятой для заданной номинальной концентрации."""
    if nominal >= 0.05:
        return 4
    return max(4, int(math.ceil(-math.log10(max(nominal, 1e-9)))) + 3)


def _build_normative_evaluators(formulas_file: str = "references/normative_formulas.md") -> dict:
    """
    Компилирует нормативные формулы из references/normative_formulas.md через SymPy
    для быстрого вычисления статистических характеристик в цикле Монте-Карло.
    """
    formulas = load_formulas_from_markdown(formulas_file)
    specs = {
        "pair_mean": ("(a + b) / 2", ("a", "b")),
        "pair_variance": ("((a - b)**2) / 2", ("a", "b")),
        "cochran_criterion": ("s_max_sq / sum_s_sq", ("s_max_sq", "sum_s_sq")),
        "sample_std": ("sqrt(sum_sq_diff / (n - 1))", ("sum_sq_diff", "n")),
        "grubbs_criterion": ("Abs(x_ext - mean_val) / std_val", ("x_ext", "mean_val", "std_val")),
        "sr_from_var": ("sqrt(ms_within)", ("ms_within",)),
        "ms_between": ("(n * sum_sq_means) / (p - 1)", ("n", "sum_sq_means", "p")),
        "sl_sq": ("(ms_between - ms_within) / n", ("ms_between", "ms_within", "n")),
        "si_total": ("sqrt(sr_sq + sl_sq)", ("sr_sq", "sl_sq")),
        "rsd_percent": ("(s_val / mean_val) * 100", ("s_val", "mean_val")),
        "recovery_percent": ("(mean_val / c_ref) * 100", ("mean_val", "c_ref")),
        "expanded_uncertainty_rel": ("k * sqrt(rsd_i_to**2 + u_ref_rel**2)", ("k", "rsd_i_to", "u_ref_rel")),
    }
    compiled = {}
    for key, (fallback, args) in specs.items():
        expr = formulas.get(key, fallback)
        compiled[key] = compile_formula(expr, args)
    return compiled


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


def compute_level_metrics(
    series_rows: list,
    nominal: float,
    formulas_file: str = "references/normative_formulas.md",
    u_ref_rel: float = 0.0,
    _evaluators: dict | None = None
) -> dict:
    """
    Рассчитывает точные статистические показатели для одного уровня контаминации
    строго по значениям параллельных определений (a и b) с использованием моделей
    из references/normative_formulas.md (скомпилированных через SymPy).
    """
    if nominal <= 0.0:
        raise ValueError(f"Номинальная концентрация должна быть > 0, получено: {nominal}")
    n_series = len(series_rows)
    if n_series < 2:
        raise ValueError(f"Требуется минимум 2 серии измерений, получено: {n_series}")

    ev = _evaluators if _evaluators is not None else _build_normative_evaluators(formulas_file)
    fn_pair_mean = ev["pair_mean"]
    fn_pair_var = ev["pair_variance"]

    means = [float(fn_pair_mean(float(r["a"]), float(r["b"]))) for r in series_rows]
    variances = [float(fn_pair_var(float(r["a"]), float(r["b"]))) for r in series_rows]

    grand_mean = sum(means) / n_series
    if grand_mean <= 0.0:
        raise ValueError("Общее среднее значение уровня должно быть положительным.")

    sr_sq = sum(variances) / n_series
    sr = float(ev["sr_from_var"](sr_sq))
    rsd_r_pct = float(ev["rsd_percent"](sr, grand_mean))
    rsd_par_pct = rsd_r_pct

    sum_var = sum(variances)
    cochran_c = float(ev["cochran_criterion"](max(variances), sum_var)) if sum_var > 0.0 else 0.0

    sum_sq_means = sum((m - grand_mean) ** 2 for m in means)
    std_means = float(ev["sample_std"](sum_sq_means, float(n_series)))
    if std_means > 0.0 and n_series >= 3:
        x_ext = max(means, key=lambda x: abs(x - grand_mean))
        grubbs_g = float(ev["grubbs_criterion"](x_ext, grand_mean, std_means))
    else:
        grubbs_g = 0.0

    ms_between = float(ev["ms_between"](2.0, sum_sq_means, float(n_series)))
    sl_sq = max(0.0, float(ev["sl_sq"](ms_between, sr_sq, 2.0)))
    si = float(ev["si_total"](sr_sq, sl_sq))
    rsd_i_pct = float(ev["rsd_percent"](si, grand_mean))

    recovery_pct = float(ev["recovery_percent"](grand_mean, nominal))
    u_exp_pct = float(ev["expanded_uncertainty_rel"](2.0, rsd_i_pct, float(u_ref_rel)))

    return {
        "nominal_mg_kg": nominal,
        "overall_mean_mg_kg": round(grand_mean, 4),
        "rsd_parallel_percent": round(rsd_par_pct, 2),
        "cochran_criterion": round(cochran_c, 3),
        "grubbs_criterion": round(grubbs_g, 3),
        "rsd_repeatability_percent": round(rsd_r_pct, 2),
        "rsd_intermediate_precision_percent": round(rsd_i_pct, 2),
        "recovery_percent": round(recovery_pct, 2),
        "expanded_uncertainty_method_percent": round(u_exp_pct, 2)
    }


def generate_single_level_series(
    nominal: float,
    target_rsd_r_pct: float,
    target_rsd_i_pct: float,
    num_series: int,
    is_middle_level: bool,
    rng: random.Random,
    formulas_file: str = "references/normative_formulas.md",
    u_ref_rel: float = 0.0,
    max_attempts: int = 20000,
    _evaluators: dict | None = None
) -> tuple:
    """
    Генерирует серии параллельных определений (a и b) методом Монте-Карло
    до точного попадания всех статистических критериев в нормативные интервалы
    и подтверждает результат через SymPy-верификатор statistics.py.
    """
    if nominal <= 0.0:
        raise ValueError(f"Номинальная концентрация должна быть > 0, получено: {nominal}")
    if num_series < 3:
        raise ValueError(f"Для генерации матрицы с критерием Граббса требуется минимум 3 серии, получено: {num_series}")

    c_crit = cochran_test([1.0] * num_series, n_replicates=2, formulas_file=formulas_file).get("c_crit", 0.9065)
    g_crit = grubbs_test([float(i) for i in range(num_series)], formulas_file=formulas_file).get("g_crit", 1.4812)
    c_upper = min(0.89, float(c_crit) - 1e-4)
    g_upper = min(1.481, float(g_crit) - 1e-4)
    if c_upper < 0.40:
        raise ValueError(
            f"Для p={num_series} критическое значение Кохрена C_crit={c_crit} меньше нижней границы симуляции 0.40."
        )
    if g_upper < 1.0:
        raise ValueError(
            f"Для p={num_series} критическое значение Граббса G_crit={g_crit} меньше нижней границы симуляции 1.0."
        )

    ev = _evaluators if _evaluators is not None else _build_normative_evaluators(formulas_file)
    decimals = _precision_decimals(nominal)

    par_min, par_max = (3.0, 4.5) if is_middle_level else (4.8, 8.9)
    r_clamped = min(par_max, max(par_min, target_rsd_r_pct))
    i_clamped = min(10.8, max(max(6.2, r_clamped + 1.5), target_rsd_i_pct))

    sigma_r = nominal * (r_clamped / 100.0)
    sigma_l = nominal * (math.sqrt(max(0.0001, (i_clamped ** 2) - (r_clamped ** 2))) / 100.0)

    for _ in range(max_attempts):
        rows = list()
        valid_positive = True
        for s_idx in range(num_series):
            series_center = nominal + rng.gauss(0.0, sigma_l)
            half_diff = rng.gauss(0.0, sigma_r / math.sqrt(2.0))
            if abs(half_diff) < sigma_r * 0.15:
                half_diff = math.copysign(sigma_r * 0.35, half_diff if half_diff != 0 else 1.0)
            val_a = round(series_center - half_diff, decimals)
            val_b = round(series_center + half_diff, decimals)
            if val_a <= 0.0 or val_b <= 0.0:
                valid_positive = False
                break
            mean_ab = round((val_a + val_b) / 2.0, decimals)
            rows.append({
                "series": s_idx + 1,
                "a": val_a,
                "b": val_b,
                "mean": mean_ab
            })

        if not valid_positive:
            continue

        metrics = compute_level_metrics(
            rows,
            nominal,
            formulas_file=formulas_file,
            u_ref_rel=u_ref_rel,
            _evaluators=ev
        )
        rsd_par = metrics.get("rsd_parallel_percent")
        c_val = metrics.get("cochran_criterion")
        g_val = metrics.get("grubbs_criterion")
        rsd_r = metrics.get("rsd_repeatability_percent")
        rsd_i = metrics.get("rsd_intermediate_precision_percent")
        recovery = metrics.get("recovery_percent")

        if (
            par_min <= rsd_par <= par_max
            and 2.0 <= rsd_par <= 10.0
            and 0.40 <= c_val <= c_upper
            and 1.0 <= g_val <= g_upper
            and 3.0 <= rsd_r <= 9.0
            and 6.0 <= rsd_i <= 11.0
            and rsd_r < rsd_i
            and 80.0 <= recovery <= 120.0
        ):
            # Финальная строгая верификация отобранной матрицы через SymPy (statistics.py)
            verified = anova_precision_analysis(
                rows,
                nominal_value=nominal,
                formulas_file=formulas_file,
                u_ref_rel=u_ref_rel
            )
            if (
                verified["cochran"]["is_homogeneous"]
                and not verified["grubbs"]["has_outliers"]
                and verified["precision_ratio_valid"]
            ):
                metrics["overall_mean_mg_kg"] = verified["grand_mean"]
                metrics["rsd_parallel_percent"] = verified["rsd_r_percent"]
                metrics["rsd_repeatability_percent"] = verified["rsd_r_percent"]
                metrics["rsd_intermediate_precision_percent"] = verified["rsd_i_percent"]
                metrics["cochran_criterion"] = round(verified["cochran"]["c_calc"], 3)
                metrics["grubbs_criterion"] = round(verified["grubbs"]["g_calc"], 3)
                metrics["recovery_percent"] = verified["recovery_percent"]
                metrics["expanded_uncertainty_method_percent"] = verified["expanded_uncertainty_percent"]
                return rows, metrics

    raise RuntimeError(
        f"Не удалось подобрать валидную матрицу для уровня {nominal} (серий: {num_series}) "
        f"за {max_attempts} итераций."
    )


def generate_validation_matrix(
    level_centers: tuple = (0.12, 0.90, 6.50),
    target_rsd_r: tuple = (5.5, 3.8, 5.2),
    target_rsd_i: tuple = (8.5, 7.0, 8.2),
    num_series: int = 4,
    seed: int = 42,
    formulas_file: str = "references/normative_formulas.md",
    u_ref_rel: float = 0.0
) -> dict:
    """
    Генерирует полную матрицу виртуального эксперимента для 3 уровней контаминации.
    Гарантирует, что СКО параллельных на среднем уровне (j=2) меньше, чем на крайних (j=1, 3).
    """
    if len(level_centers) != 3:
        raise ValueError(f"Ожидалось ровно 3 уровня контаминации, получено: {len(level_centers)}")
    if num_series < 3:
        raise ValueError(f"Требуется минимум 3 серии измерений, получено: {num_series}")

    evaluators = _build_normative_evaluators(formulas_file)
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
            rng=rng,
            formulas_file=formulas_file,
            u_ref_rel=u_ref_rel,
            _evaluators=evaluators
        )
        operator.setitem(matrix_data, idx, rows)
        operator.setitem(level_statistics, idx, metrics)

    return {
        "matrix_data": matrix_data,
        "level_statistics": level_statistics,
        "num_series": num_series,
        "num_levels": 3,
        "u_ref_rel": float(u_ref_rel),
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
        nominal = float(st.get("nominal_mg_kg", 1.0))
        dec = _precision_decimals(nominal)
        lines.append("")
        lines.append(f"#### Уровень контаминации {lvl} (Номинал: {st.get('nominal_mg_kg')} мг/кг)")
        lines.append("- **Результаты параллельных определений по сериям:**")
        for row in lvl_rows:
            lines.append(
                f"  * Серия {row.get('series')}: параллель $a = {row.get('a'):.{dec}f}$, "
                f"параллель $b = {row.get('b'):.{dec}f}$, среднее $\\bar{{x}} = {row.get('mean'):.{dec}f}$"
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
    parser.add_argument("--u-ref-rel", type=float, default=0.0, help="Относительная неопределенность опорного значения u_rel(X_REF), %%.")
    parser.add_argument("--formulas-file", type=str, default="references/normative_formulas.md", help="Путь к справочнику формул.")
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
        seed=args.seed,
        formulas_file=args.formulas_file,
        u_ref_rel=args.u_ref_rel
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
