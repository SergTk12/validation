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
from scipy import stats as scipy_stats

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
        "pair_std": ("Abs(a - b) / sqrt(2)", ("a", "b")),
        "cochran_criterion": ("s_max_sq / sum_s_sq", ("s_max_sq", "sum_s_sq")),
        "sample_std": ("sqrt(sum_sq_diff / (n - 1))", ("sum_sq_diff", "n")),
        "grubbs_criterion": ("Abs(x_ext - mean_val) / std_val", ("x_ext", "mean_val", "std_val")),
        "sr_from_var": ("sqrt(ms_within)", ("ms_within",)),
        "ms_between": ("(n * sum_sq_means) / (p - 1)", ("n", "sum_sq_means", "p")),
        "sl_sq": ("(ms_between - ms_within) / n", ("ms_between", "ms_within", "n")),
        "si_total": ("sqrt(sr_sq + sl_sq)", ("sr_sq", "sl_sq")),
        "rsd_percent": ("(s_val / mean_val) * 100", ("s_val", "mean_val")),
        "recovery_ratio": ("mean_val / c_ref", ("mean_val", "c_ref")),
        "recovery_percent": ("(mean_val / c_ref) * 100", ("mean_val", "c_ref")),
        "std_of_mean": ("s_y / sqrt(N)", ("s_y", "N")),
        "u_recovery": ("R_mean * sqrt((s_mean_y / mean_y)**2 + u_rel_y_add**2)", ("R_mean", "s_mean_y", "mean_y", "u_rel_y_add")),
        "u_rel_fR_full": ("(1 / R_mean) * sqrt(((1 - R_mean) / t_cr)**2 + u_R**2)", ("R_mean", "t_cr", "u_R")),
        "u_rel_fR_student": ("(t_cr * u_R) / (1.96 * R_mean)", ("t_cr", "u_R", "R_mean")),
        "combined_uncertainty_rel_full": (
            "sqrt((k_repro**2) * (sigma_I_TO**2) + u_rel_fR_pct**2 - (sigma_r**2) * (1 - 1 / n))",
            ("k_repro", "sigma_I_TO", "u_rel_fR_pct", "sigma_r", "n")
        ),
        "expanded_uncertainty_from_uc": ("k_cov * u_c_rel", ("k_cov", "u_c_rel")),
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


def parse_float_pair(val_str: str | None) -> tuple | None:
    """Разбирает строку вида 'min, max' в кортеж (float, float) или возвращает None."""
    if not val_str:
        return None
    items = tuple(float(x.strip()) for x in val_str.split(",") if x.strip())
    if len(items) != 2 or items[0] > items[1]:
        raise ValueError(f"Ожидалась пара границ 'min, max', получено: {val_str!r}")
    return items


def compute_level_metrics(
    series_rows: list,
    nominal: float,
    formulas_file: str = "references/normative_formulas.md",
    u_ref_rel: float = 0.0,
    _evaluators: dict | None = None,
    k_repro: float = 1.4,
    include_full_gost: bool = False,
    alpha: float = 0.05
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
    fn_pair_std = ev["pair_std"]
    fn_rsd = ev["rsd_percent"]

    means = [float(fn_pair_mean(float(r["a"]), float(r["b"]))) for r in series_rows]
    variances = [float(fn_pair_var(float(r["a"]), float(r["b"]))) for r in series_rows]
    pair_rsds_exact = [
        float(fn_rsd(float(fn_pair_std(float(r["a"]), float(r["b"]))), m))
        for r, m in zip(series_rows, means)
    ]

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

    result = {
        "nominal_mg_kg": nominal,
        "u_ref_rel": float(u_ref_rel),
        "overall_mean_mg_kg": round(grand_mean, 4),
        "rsd_parallel_percent": round(rsd_par_pct, 2),
        "pair_rsd_percents": [round(x, 2) for x in pair_rsds_exact],
        "_pair_rsds_exact": pair_rsds_exact,
        "cochran_criterion": round(cochran_c, 3),
        "grubbs_criterion": round(grubbs_g, 3),
        "rsd_repeatability_percent": round(rsd_r_pct, 2),
        "rsd_intermediate_precision_percent": round(rsd_i_pct, 2),
        "recovery_percent": round(recovery_pct, 2),
        "expanded_uncertainty_method_percent": round(u_exp_pct, 2)
    }

    if include_full_gost:
        all_vals = [v for r in series_rows for v in (float(r["a"]), float(r["b"]))]
        n_total = len(all_vals)
        sum_sq_total = sum((v - grand_mean) ** 2 for v in all_vals)
        s_y = float(ev["sample_std"](sum_sq_total, float(n_total)))
        s_mean_y = float(ev["std_of_mean"](s_y, float(n_total)))
        r_mean = float(ev["recovery_ratio"](grand_mean, nominal))
        u_r = float(ev["u_recovery"](r_mean, s_mean_y, grand_mean, float(u_ref_rel) / 100.0))
        t_cr = float(scipy_stats.t.isf(alpha / 2.0, n_total - 1))
        t_cr_excel = round(t_cr, 3)
        u_rel_fr_pct = float(ev["u_rel_fR_full"](r_mean, t_cr, u_r)) * 100.0
        u_rel_fr_student_pct = float(ev["u_rel_fR_student"](t_cr_excel, u_r, r_mean)) * 100.0
        u_c_full = float(ev["combined_uncertainty_rel_full"](float(k_repro), rsd_i_pct, u_rel_fr_pct, rsd_r_pct, 2.0))
        u_exp_full = float(ev["expanded_uncertainty_from_uc"](2.0, u_c_full))
        u_c_student = float(ev["combined_uncertainty_rel_full"](float(k_repro), rsd_i_pct, u_rel_fr_student_pct, rsd_r_pct, 2.0))
        u_exp_student = float(ev["expanded_uncertainty_from_uc"](2.0, u_c_student))
        result["expanded_uncertainty_full_percent"] = round(u_exp_full, 2)
        result["expanded_uncertainty_excel_fr_percent"] = round(u_exp_student, 2)
        result["combined_uncertainty_excel_fr_percent"] = round(u_c_student, 2)
        result["u_rel_fR_excel_percent"] = round(u_rel_fr_student_pct, 2)

    return result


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
    _evaluators: dict | None = None,
    par_bounds: tuple | None = None,
    per_pair_rsd_bounds: tuple | None = None,
    rsd_r_bounds: tuple = (3.0, 9.0),
    rsd_i_bounds: tuple = (6.0, 11.0),
    cochran_bounds: tuple = (0.40, 0.89),
    grubbs_bounds: tuple = (1.0, 1.481),
    u_exp_full_bounds: tuple | None = None,
    k_repro: float = 1.4,
    decimals: int | None = None,
    include_full_gost: bool = False,
    require_both_fr_models: bool = False,
    fr_model: str = "full",
    grand_mean_bounds: tuple | None = None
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
    c_lower, c_upper_cfg = float(cochran_bounds[0]), float(cochran_bounds[1])
    g_lower, g_upper_cfg = float(grubbs_bounds[0]), float(grubbs_bounds[1])
    c_upper = min(c_upper_cfg, float(c_crit) - 1e-4)
    g_upper = min(g_upper_cfg, float(g_crit) - 1e-4)
    if c_upper < c_lower:
        raise ValueError(
            f"Для p={num_series} критическое значение Кохрена C_crit={c_crit} меньше нижней границы {c_lower}."
        )
    if g_upper < g_lower:
        raise ValueError(
            f"Для p={num_series} критическое значение Граббса G_crit={g_crit} меньше нижней границы {g_lower}."
        )

    ev = _evaluators if _evaluators is not None else _build_normative_evaluators(formulas_file)
    dec = _precision_decimals(nominal) if decimals is None else int(decimals)

    if par_bounds is not None:
        par_min, par_max = float(par_bounds[0]), float(par_bounds[1])
    else:
        par_min, par_max = (3.0, 4.5) if is_middle_level else (4.8, 8.9)

    rsd_r_min, rsd_r_max = float(rsd_r_bounds[0]), float(rsd_r_bounds[1])
    rsd_i_min, rsd_i_max = float(rsd_i_bounds[0]), float(rsd_i_bounds[1])

    r_clamped = min(par_max, max(par_min, target_rsd_r_pct))
    i_clamped = min(rsd_i_max - 0.1, max(max(rsd_i_min + 0.1, r_clamped + 1.5), target_rsd_i_pct))

    sigma_r = nominal * (r_clamped / 100.0)
    sigma_l = nominal * (math.sqrt(max(0.0001, (i_clamped ** 2) - (r_clamped ** 2))) / 100.0)

    need_full_gost = bool(include_full_gost or u_exp_full_bounds is not None)

    for _ in range(max_attempts):
        rows = list()
        valid_positive = True
        for s_idx in range(num_series):
            series_center = nominal + rng.gauss(0.0, sigma_l)
            if per_pair_rsd_bounds is not None:
                p_lo, p_hi = float(per_pair_rsd_bounds[0]), float(per_pair_rsd_bounds[1])
                pair_rsd_target = rng.uniform(p_lo, p_hi)
                half_diff = series_center * (pair_rsd_target / 100.0) / math.sqrt(2.0)
                if rng.random() < 0.5:
                    half_diff = -half_diff
            else:
                half_diff = rng.gauss(0.0, sigma_r / math.sqrt(2.0))
                if abs(half_diff) < sigma_r * 0.15:
                    half_diff = math.copysign(sigma_r * 0.35, half_diff if half_diff != 0 else 1.0)
            val_a = round(series_center - half_diff, dec)
            val_b = round(series_center + half_diff, dec)
            if val_a <= 0.0 or val_b <= 0.0:
                valid_positive = False
                break
            mean_ab = round((val_a + val_b) / 2.0, dec)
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
            _evaluators=ev,
            k_repro=k_repro,
            include_full_gost=need_full_gost
        )
        pair_rsds_exact = metrics.pop("_pair_rsds_exact", [])
        if per_pair_rsd_bounds is not None:
            p_lo, p_hi = float(per_pair_rsd_bounds[0]), float(per_pair_rsd_bounds[1])
            if not all(p_lo <= p <= p_hi for p in pair_rsds_exact):
                continue

        rsd_par = metrics.get("rsd_parallel_percent")
        c_val = metrics.get("cochran_criterion")
        g_val = metrics.get("grubbs_criterion")
        rsd_r = metrics.get("rsd_repeatability_percent")
        rsd_i = metrics.get("rsd_intermediate_precision_percent")
        recovery = metrics.get("recovery_percent")
        g_mean = metrics.get("overall_mean_mg_kg")

        if grand_mean_bounds is not None:
            gm_lo, gm_hi = float(grand_mean_bounds[0]), float(grand_mean_bounds[1])
            if not (gm_lo <= g_mean <= gm_hi):
                continue

        if u_exp_full_bounds is not None:
            u_lo, u_hi = float(u_exp_full_bounds[0]), float(u_exp_full_bounds[1])
            if fr_model == "student":
                if not (u_lo <= metrics.get("expanded_uncertainty_excel_fr_percent", 0.0) <= u_hi):
                    continue
            else:
                if not (u_lo <= metrics.get("expanded_uncertainty_full_percent", 0.0) <= u_hi):
                    continue
            if require_both_fr_models:
                u_excel = metrics.get("expanded_uncertainty_excel_fr_percent", 0.0)
                u_full = metrics.get("expanded_uncertainty_full_percent", 0.0)
                if not (u_lo <= u_excel <= u_hi and u_lo <= u_full <= u_hi):
                    continue

        if (
            par_min <= rsd_par <= par_max
            and c_lower <= c_val <= c_upper
            and g_lower <= g_val <= g_upper
            and rsd_r_min <= rsd_r <= rsd_r_max
            and rsd_i_min <= rsd_i <= rsd_i_max
            and rsd_r < rsd_i
            and 80.0 <= recovery <= 120.0
        ):
            # Финальная строгая верификация отобранной матрицы через SymPy (statistics.py)
            verified = anova_precision_analysis(
                rows,
                nominal_value=nominal,
                formulas_file=formulas_file,
                u_ref_rel=u_ref_rel,
                include_full_gost=need_full_gost,
                fr_model=fr_model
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
                if need_full_gost and "gost_full" in verified:
                    metrics["gost_full"] = verified["gost_full"]
                    metrics["expanded_uncertainty_full_percent"] = verified["gost_full"]["expanded_uncertainty_full_percent"]
                    if u_exp_full_bounds is not None:
                        u_lo, u_hi = float(u_exp_full_bounds[0]), float(u_exp_full_bounds[1])
                        if not (u_lo <= metrics["expanded_uncertainty_full_percent"] <= u_hi):
                            continue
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
    u_ref_rel: float | tuple = 0.0,
    mid_par_bounds: tuple | None = None,
    outer_par_bounds: tuple | None = None,
    mid_per_pair_rsd_bounds: tuple | None = None,
    outer_per_pair_rsd_bounds: tuple | None = None,
    rsd_r_bounds: tuple = (3.0, 9.0),
    rsd_i_bounds: tuple = (6.0, 11.0),
    cochran_bounds: tuple = (0.40, 0.89),
    grubbs_bounds: tuple = (1.0, 1.481),
    u_exp_full_bounds: tuple | None = None,
    k_repro: float = 1.4,
    decimals: int | None = None,
    include_full_gost: bool = False,
    require_both_fr_models: bool = False,
    max_attempts: int = 20000,
    fr_model: str = "full",
    grand_mean_bounds: tuple | None = None
) -> dict:
    """
    Генерирует полную матрицу виртуального эксперимента для 3 уровней контаминации.
    Гарантирует, что СКО параллельных на среднем уровне (j=2) меньше, чем на крайних (j=1, 3).
    """
    if len(level_centers) != 3:
        raise ValueError(f"Ожидалось ровно 3 уровня контаминации, получено: {len(level_centers)}")
    if num_series < 3:
        raise ValueError(f"Требуется минимум 3 серии измерений, получено: {num_series}")

    if isinstance(u_ref_rel, (list, tuple)):
        if len(u_ref_rel) != 3:
            raise ValueError(f"Ожидалось ровно 3 значения u_ref_rel, получено: {len(u_ref_rel)}")
        u_ref_rels = tuple(float(x) for x in u_ref_rel)
    else:
        u_ref_rels = (float(u_ref_rel),) * 3

    evaluators = _build_normative_evaluators(formulas_file)
    rng = random.Random(seed)
    matrix_data = dict()
    level_statistics = dict()

    def _resolve_level_bounds(spec, idx_zero):
        if spec is None:
            return None
        if isinstance(spec, (list, tuple)) and len(spec) == 3 and isinstance(spec[0], (list, tuple)):
            return tuple(float(x) for x in spec[idx_zero])
        return tuple(float(x) for x in spec)

    for idx in (1, 2, 3):
        nominal = float(operator.getitem(level_centers, idx - 1))
        rsd_r_t = float(operator.getitem(target_rsd_r, idx - 1))
        rsd_i_t = float(operator.getitem(target_rsd_i, idx - 1))
        u_ref_lvl = float(operator.getitem(u_ref_rels, idx - 1))
        is_mid = (idx == 2)
        rows, metrics = generate_single_level_series(
            nominal=nominal,
            target_rsd_r_pct=rsd_r_t,
            target_rsd_i_pct=rsd_i_t,
            num_series=num_series,
            is_middle_level=is_mid,
            rng=rng,
            formulas_file=formulas_file,
            u_ref_rel=u_ref_lvl,
            max_attempts=max_attempts,
            _evaluators=evaluators,
            par_bounds=_resolve_level_bounds(mid_par_bounds if is_mid else outer_par_bounds, idx - 1),
            per_pair_rsd_bounds=_resolve_level_bounds(mid_per_pair_rsd_bounds if is_mid else outer_per_pair_rsd_bounds, idx - 1),
            rsd_r_bounds=_resolve_level_bounds(rsd_r_bounds, idx - 1),
            rsd_i_bounds=_resolve_level_bounds(rsd_i_bounds, idx - 1),
            cochran_bounds=_resolve_level_bounds(cochran_bounds, idx - 1),
            grubbs_bounds=_resolve_level_bounds(grubbs_bounds, idx - 1),
            u_exp_full_bounds=_resolve_level_bounds(u_exp_full_bounds, idx - 1),
            k_repro=k_repro,
            decimals=decimals,
            include_full_gost=include_full_gost,
            require_both_fr_models=require_both_fr_models,
            fr_model=fr_model,
            grand_mean_bounds=_resolve_level_bounds(grand_mean_bounds, idx - 1),
        )
        operator.setitem(matrix_data, idx, rows)
        operator.setitem(level_statistics, idx, metrics)

    return {
        "matrix_data": matrix_data,
        "level_statistics": level_statistics,
        "num_series": num_series,
        "num_levels": 3,
        "u_ref_rel": u_ref_rels[0] if len(set(u_ref_rels)) == 1 else list(u_ref_rels),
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
        lines.append(f"  * Относительное СКО параллельных определений (уровень / по парам): **{st.get('rsd_parallel_percent')}%** ({st.get('pair_rsd_percents')})")
        lines.append(f"  * Критерий Кохрена $C$: **{st.get('cochran_criterion')}**")
        lines.append(f"  * Критерий Граббса $G$: **{st.get('grubbs_criterion')}**")
        lines.append(f"  * Относительное СКО повторяемости $s_r$: **{st.get('rsd_repeatability_percent')}%**")
        lines.append(f"  * Относительное СКО промежуточной прецизионности $s_I$: **{st.get('rsd_intermediate_precision_percent')}%** (условие $s_r < s_I$ выполнено)")
        lines.append(f"  * Показатель правильности (открываемость / Recovery): **{st.get('recovery_percent')}%**")
        lines.append(f"  * Относительная расширенная неопределенность $U_{{rel}}$ ($k=2$): **{st.get('expanded_uncertainty_method_percent')}%**")
        if "expanded_uncertainty_full_percent" in st:
            lines.append(
                f"  * Полная расширенная неопределенность ГОСТ 34100 ($k_{{repro}}=1.4, k=2$): "
                f"**{st.get('expanded_uncertainty_full_percent')}%**"
            )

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
    parser.add_argument("--u-ref-rel", type=str, default="0.0", help="Относительная неопределенность опорного значения u_rel(X_REF), %% (одно число или 3 через запятую).")
    parser.add_argument("--mid-par-bounds", type=str, default=None, help="Границы СКО параллельных на среднем уровне 'min, max'.")
    parser.add_argument("--outer-par-bounds", type=str, default=None, help="Границы СКО параллельных на крайних уровнях 'min, max'.")
    parser.add_argument("--mid-pair-rsd-bounds", type=str, default=None, help="Границы СКО каждой пары (a,b) на среднем уровне 'min, max'.")
    parser.add_argument("--outer-pair-rsd-bounds", type=str, default=None, help="Границы СКО каждой пары (a,b) на крайних уровнях 'min, max'.")
    parser.add_argument("--rsd-r-bounds", type=str, default="3.0, 9.0", help="Границы СКО повторяемости 'min, max'.")
    parser.add_argument("--rsd-i-bounds", type=str, default="6.0, 11.0", help="Границы СКО промежуточной прецизионности 'min, max'.")
    parser.add_argument("--cochran-bounds", type=str, default="0.40, 0.89", help="Границы критерия Кохрена 'min, max'.")
    parser.add_argument("--grubbs-bounds", type=str, default="1.0, 1.481", help="Границы критерия Граббса 'min, max'.")
    parser.add_argument("--u-exp-full-bounds", type=str, default=None, help="Границы полной расширенной неопределенности ГОСТ 34100 'min, max'.")
    parser.add_argument("--k-repro", type=float, default=1.4, help="Коэффициент перехода к воспроизводимости (по умолчанию 1.4).")
    parser.add_argument("--decimals", type=int, default=None, help="Количество знаков после запятой для сгенерированных значений.")
    parser.add_argument("--full-gost", action="store_true", help="Включить полную оценку по ГОСТ 34100.")
    parser.add_argument("--fr-model", choices=("full", "student"), default="full", help="Модель u(f_R)/f_R: 'full' (ГОСТ) или 'student' (формула Excel).")
    parser.add_argument("--both-fr-models", action="store_true", help="Проверять попадание U_full в границы для обеих моделей u(f_R)/f_R.")
    parser.add_argument("--max-attempts", type=int, default=20000, help="Максимум попыток Монте-Карло на уровень.")
    parser.add_argument("--formulas-file", type=str, default="references/normative_formulas.md", help="Путь к справочнику формул.")
    parser.add_argument("--json", action="store_true", help="Вывести результат в формате JSON.")
    parser.add_argument("--output", type=str, help="Путь к файлу для сохранения результата.")

    args = parser.parse_args()

    levels = parse_float_triplet(args.levels, (0.12, 0.90, 6.50))
    rsd_r = parse_float_triplet(args.rsd_r, (5.5, 3.8, 5.2))
    rsd_i = parse_float_triplet(args.rsd_i, (8.5, 7.0, 8.2))
    u_ref_parsed = [float(x.strip()) for x in args.u_ref_rel.split(",") if x.strip()]
    u_ref_arg = tuple(u_ref_parsed) if len(u_ref_parsed) == 3 else (u_ref_parsed[0] if u_ref_parsed else 0.0)

    result = generate_validation_matrix(
        level_centers=levels,
        target_rsd_r=rsd_r,
        target_rsd_i=rsd_i,
        num_series=args.series,
        seed=args.seed,
        formulas_file=args.formulas_file,
        u_ref_rel=u_ref_arg,
        mid_par_bounds=parse_float_pair(args.mid_par_bounds),
        outer_par_bounds=parse_float_pair(args.outer_par_bounds),
        mid_per_pair_rsd_bounds=parse_float_pair(args.mid_pair_rsd_bounds),
        outer_per_pair_rsd_bounds=parse_float_pair(args.outer_pair_rsd_bounds),
        rsd_r_bounds=parse_float_pair(args.rsd_r_bounds),
        rsd_i_bounds=parse_float_pair(args.rsd_i_bounds),
        cochran_bounds=parse_float_pair(args.cochran_bounds),
        grubbs_bounds=parse_float_pair(args.grubbs_bounds),
        u_exp_full_bounds=parse_float_pair(args.u_exp_full_bounds),
        k_repro=args.k_repro,
        decimals=args.decimals,
        include_full_gost=args.full_gost,
        require_both_fr_models=args.both_fr_models,
        max_attempts=args.max_attempts,
        fr_model=args.fr_model,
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
