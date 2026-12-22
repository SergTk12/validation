"""
Скрипт статистической обработки экспериментальных данных по СТБ ИСО 5725 и ГОСТ 34100
с использованием библиотеки SciPy и символьного ядра SymPy.
Поддерживает произвольное число параллельных определений n >= 1 (включая n = 1, 2, 3, ...),
расчет критерия Кохрена (при n >= 2), критерия Граббса, однофакторного ANOVA (при n >= 2),
показателя правильности (Recovery) и расширенной неопределенности.
"""

import argparse
import json
import math
import operator
import os
import sys
from scipy import stats as scipy_stats

current_dir = os.path.dirname(os.path.abspath(__file__))
if current_dir not in sys.path:
    sys.path.insert(0, current_dir)

from sympy_calculator import evaluate_formula, load_formulas_from_markdown


_METADATA_KEYS = {
    "series", "mean", "std", "variance", "series_id", "day", "analyst",
    "level", "matrix", "nominal", "nominal_mg_kg", "unit", "units",
    "note", "notes", "comment", "comments", "date", "operator",
    "instrument", "plate", "dilution",
}


def _to_float(val, context: str) -> float:
    """Преобразует числовое значение в float с отклонением булевых типов."""
    if isinstance(val, bool):
        raise ValueError(f"Ожидалось число ({context}), получено булево значение: {val!r}")
    return float(val)


def get_normative_expr(
    formula_key: str,
    fallback_expr: str,
    formulas_file: str = "references/normative_formulas.md",
    formulas_map: dict | None = None
) -> str:
    """
    Извлекает символьную формулу из файла normative_formulas.md по ключу,
    либо возвращает базовое символьное представление для обсчета через SymPy.
    """
    formulas = formulas_map if formulas_map is not None else load_formulas_from_markdown(formulas_file)
    return formulas.get(formula_key, fallback_expr)


def extract_series_replicates(item) -> list:
    """
    Извлекает список численных параллельных определений одной серии из разных форматов входа:
    - число (n = 1): 0.118 -> [0.118]
    - список/кортеж чисел (произвольное n >= 1): [0.118, 0.124, 0.120]
    - словарь с ключом 'replicates' или 'values': {'replicates': [0.118, 0.124]}
    - словарь одиночного измерения: {'value': 0.118} / {'x': 0.118} / {'y': 0.118}
    - классический словарь параллелей: {'a': 0.118, 'b': 0.124} (или 'a', 'b', 'c', ...)
    """
    if isinstance(item, (int, float)) and not isinstance(item, bool):
        return [float(item)]

    if isinstance(item, (list, tuple)):
        if not item:
            raise ValueError("Пустой список измерений в серии.")
        return [_to_float(v, "элемент списка серии") for v in item]

    if isinstance(item, dict):
        for list_key in ("replicates", "values"):
            if list_key in item:
                raw_vals = item.get(list_key)
                if isinstance(raw_vals, (list, tuple)) and raw_vals:
                    return [_to_float(v, f"поле '{list_key}'") for v in raw_vals]
                raise ValueError(f"Поле '{list_key}' должно содержать непустой список чисел.")

        for scalar_key in ("value", "x", "y"):
            if scalar_key in item and item.get(scalar_key) is not None:
                return [_to_float(item.get(scalar_key), f"поле '{scalar_key}'")]

        rep_keys = sorted(
            k for k in item.keys()
            if str(k) not in _METADATA_KEYS and item.get(k) is not None
        )
        if rep_keys:
            return [_to_float(item.get(k), f"ключ '{k}'") for k in rep_keys]

    raise ValueError(f"Не удалось извлечь измерения из элемента серии: {item!r}")


def cochran_test(
    variances: list,
    n_replicates: int = 2,
    alpha: float = 0.05,
    formulas_file: str = "references/normative_formulas.md",
    num_series: int | None = None,
    formulas_map: dict | None = None
) -> dict:
    """
    Выполняет проверку однородности дисперсий по критерию Кохрена (СТБ ИСО 5725-2)
    через SymPy и распределение Фишера из SciPy. При n_replicates < 2 неприменим.
    """
    if not (0.0 < alpha < 1.0):
        raise ValueError(f"Уровень значимости alpha должен быть в (0, 1), получено: {alpha}")

    p = int(num_series) if num_series is not None else len(variances)
    if n_replicates < 2:
        return {
            "applicable": False,
            "reason": "Критерий Кохрена неприменим при n = 1 (нет параллельных определений в сериях).",
            "c_calc": None,
            "c_crit": None,
            "is_homogeneous": None,
            "num_series": p,
            "n_replicates": int(n_replicates),
            "alpha": alpha
        }

    sum_var = float(sum(variances))
    max_var = float(max(variances)) if variances else 0.0

    if p < 2 or sum_var <= 0.0:
        return {
            "applicable": True,
            "c_calc": 0.0,
            "c_crit": 1.0,
            "is_homogeneous": True,
            "num_series": p,
            "n_replicates": int(n_replicates),
            "alpha": alpha
        }

    formulas = formulas_map if formulas_map is not None else load_formulas_from_markdown(formulas_file)
    expr = get_normative_expr("cochran_criterion", "s_max_sq / sum_s_sq", formulas_file, formulas)
    calc_res = evaluate_formula(
        expression=expr,
        variables={"s_max_sq": max_var, "sum_s_sq": sum_var},
        calculation_name="Критерий Кохрена"
    )
    c_calc = float(calc_res.get("result", 0.0))

    df1 = n_replicates - 1
    df2 = (n_replicates - 1) * (p - 1)
    f_val = float(scipy_stats.f.isf(alpha / p, df1, df2))
    c_crit_expr = get_normative_expr("cochran_critical", "1 / (1 + (p - 1) / F_val)", formulas_file, formulas)
    crit_res = evaluate_formula(
        expression=c_crit_expr,
        variables={"p": float(p), "F_val": f_val},
        calculation_name="Критическое значение Кохрена"
    )
    c_crit = float(crit_res.get("result", 1.0))

    return {
        "applicable": True,
        "c_calc": round(c_calc, 4),
        "c_crit": round(c_crit, 4),
        "is_homogeneous": bool(c_calc <= c_crit),
        "num_series": p,
        "n_replicates": int(n_replicates),
        "alpha": alpha
    }


def grubbs_test(
    series_means: list,
    alpha: float = 0.05,
    formulas_file: str = "references/normative_formulas.md",
    formulas_map: dict | None = None
) -> dict:
    """
    Выполняет проверку отсутствия выбросов среди средних (или одиночных) значений серий
    по критерию Граббса (СТБ ИСО 5725-2) с использованием распределения Стьюдента из SciPy.
    """
    if not (0.0 < alpha < 1.0):
        raise ValueError(f"Уровень значимости alpha должен быть в (0, 1), получено: {alpha}")

    p = len(series_means)
    if p < 3:
        return {
            "g_calc": 0.0,
            "g_crit": 0.0,
            "has_outliers": False,
            "num_series": p,
            "alpha": alpha
        }

    formulas = formulas_map if formulas_map is not None else load_formulas_from_markdown(formulas_file)
    grand_mean = float(sum(series_means) / p)
    sum_sq_diff = float(sum((x - grand_mean) ** 2 for x in series_means))
    var_expr = get_normative_expr("sample_std", "sqrt(sum_sq_diff / (n - 1))", formulas_file, formulas)
    std_res = evaluate_formula(
        expression=var_expr,
        variables={"sum_sq_diff": sum_sq_diff, "n": float(p)},
        calculation_name="СКО средних серий"
    )
    std_means = float(std_res.get("result", 0.0))

    if std_means <= 0.0:
        return {
            "g_calc": 0.0,
            "g_crit": 0.0,
            "has_outliers": False,
            "num_series": p,
            "alpha": alpha
        }

    x_ext = float(max(series_means, key=lambda x: abs(x - grand_mean)))
    g_expr = get_normative_expr("grubbs_criterion", "Abs(x_ext - mean_val) / std_val", formulas_file, formulas)
    g_res = evaluate_formula(
        expression=g_expr,
        variables={"x_ext": x_ext, "mean_val": grand_mean, "std_val": std_means},
        calculation_name="Критерий Граббса"
    )
    g_calc = float(g_res.get("result", 0.0))

    t_val = float(scipy_stats.t.isf(alpha / (2 * p), p - 2))
    g_crit_expr = get_normative_expr(
        "grubbs_critical",
        "((p - 1) / sqrt(p)) * sqrt((t_val**2) / (p - 2 + t_val**2))",
        formulas_file,
        formulas
    )
    g_crit_res = evaluate_formula(
        expression=g_crit_expr,
        variables={"p": float(p), "t_val": t_val},
        calculation_name="Критическое значение Граббса"
    )
    g_crit = float(g_crit_res.get("result", 0.0))

    return {
        "g_calc": round(g_calc, 4),
        "g_crit": round(g_crit, 4),
        "has_outliers": bool(g_calc > g_crit),
        "num_series": p,
        "alpha": alpha
    }


def evaluate_gost_limits_and_bias(
    replicates_groups: list,
    nominal_value: float,
    grand_mean: float,
    rsd_r: float | None,
    rsd_i: float,
    u_ref_rel: float,
    formulas_file: str,
    formulas_map: dict,
    k_repro: float = 1.4,
    alpha: float = 0.05,
    fr_model: str = "full"
) -> dict:
    """
    Рассчитывает оценку значимости смещения (СТБ ИСО 5725-4), пределы прецизионности
    и норматив контроля K (СТБ ИСО 5725-6), а также полную неопределенность по ГОСТ 34100
    строго через SymPy и normative_formulas.md.
    """
    n_rep = len(replicates_groups[0])
    all_vals = [v for grp in replicates_groups for v in grp]
    n_total = len(all_vals)
    sum_sq_total = float(sum((v - grand_mean) ** 2 for v in all_vals))

    s_y = float(evaluate_formula(
        get_normative_expr("sample_std", "sqrt(sum_sq_diff / (n - 1))", formulas_file, formulas_map),
        {"sum_sq_diff": sum_sq_total, "n": float(n_total)},
        "Общее СКО единичных измерений"
    ).get("result"))
    s_mean_y = float(evaluate_formula(
        get_normative_expr("std_of_mean", "s_y / sqrt(N)", formulas_file, formulas_map),
        {"s_y": s_y, "N": float(n_total)},
        "СКО среднего арифметического"
    ).get("result"))
    r_mean = float(evaluate_formula(
        get_normative_expr("recovery_ratio", "mean_val / c_ref", formulas_file, formulas_map),
        {"mean_val": grand_mean, "c_ref": float(nominal_value)},
        "Коэффициент извлечения"
    ).get("result"))
    u_r = float(evaluate_formula(
        get_normative_expr("u_recovery", "R_mean * sqrt((s_mean_y / mean_y)**2 + u_rel_y_add**2)", formulas_file, formulas_map),
        {"R_mean": r_mean, "s_mean_y": s_mean_y, "mean_y": grand_mean, "u_rel_y_add": float(u_ref_rel) / 100.0},
        "Неопределенность среднего извлечения"
    ).get("result"))
    t_calc = float(evaluate_formula(
        get_normative_expr("student_t_bias", "Abs(1 - R_mean) / u_R", formulas_file, formulas_map),
        {"R_mean": r_mean, "u_R": u_r},
        "t-критерий Стьюдента для смещения"
    ).get("result")) if u_r > 0.0 else 0.0

    t_cr = float(scipy_stats.t.isf(alpha / 2.0, n_total - 1))
    if fr_model == "student":
        t_cr_excel = round(t_cr, 3)
        u_rel_fr = float(evaluate_formula(
            get_normative_expr("u_rel_fR_student", "(t_cr * u_R) / (1.96 * R_mean)", formulas_file, formulas_map),
            {"t_cr": t_cr_excel, "u_R": u_r, "R_mean": r_mean},
            "Относительная неопределенность смещения u(f_R)/f_R (формула Excel)"
        ).get("result"))
    elif fr_model == "full":
        u_rel_fr = float(evaluate_formula(
            get_normative_expr("u_rel_fR_full", "(1 / R_mean) * sqrt(((1 - R_mean) / t_cr)**2 + u_R**2)", formulas_file, formulas_map),
            {"R_mean": r_mean, "t_cr": t_cr, "u_R": u_r},
            "Относительная неопределенность смещения u(f_R)/f_R"
        ).get("result"))
    else:
        raise ValueError(f"Неизвестная модель u(f_R)/f_R: {fr_model!r}. Ожидалось 'full' или 'student'.")
    u_rel_fr_pct = u_rel_fr * 100.0

    limits = {
        "fr_model": fr_model,
        "r_mean": round(r_mean, 4),
        "u_recovery": round(u_r, 5),
        "t_calc": round(t_calc, 3),
        "t_crit": round(t_cr, 3),
        "bias_significant": bool(t_calc > t_cr),
        "u_rel_fR_percent": round(u_rel_fr_pct, 2),
    }

    if n_rep >= 2 and rsd_r is not None:
        r_rel = float(evaluate_formula(
            get_normative_expr("repeatability_limit_rel", "2.8 * sigma_r", formulas_file, formulas_map),
            {"sigma_r": rsd_r},
            "Предел повторяемости r"
        ).get("result"))
        r_ito_rel = float(evaluate_formula(
            get_normative_expr("intermediate_limit_rel", "2.8 * sigma_I_TO", formulas_file, formulas_map),
            {"sigma_I_TO": rsd_i},
            "Предел промежуточной прецизионности r_I(TO)"
        ).get("result"))
        cd_rel = float(evaluate_formula(
            get_normative_expr("critical_difference_rel", "sqrt(r_I_TO_rel**2 - (r_rel**2) / 2)", formulas_file, formulas_map),
            {"r_I_TO_rel": r_ito_rel, "r_rel": r_rel},
            "Критическая разность CD"
        ).get("result"))
        k_norm_rel = float(evaluate_formula(
            get_normative_expr("trueness_control_norm_rel", "2 * sqrt((k_repro**2) * (sigma_I_TO**2) - (sigma_r**2) / 2)", formulas_file, formulas_map),
            {"k_repro": k_repro, "sigma_I_TO": rsd_i, "sigma_r": rsd_r},
            "Норматив контроля правильности K"
        ).get("result"))
        u_c_full = float(evaluate_formula(
            get_normative_expr(
                "combined_uncertainty_rel_full",
                "sqrt((k_repro**2) * (sigma_I_TO**2) + u_rel_fR_pct**2 - (sigma_r**2) * (1 - 1 / n))",
                formulas_file,
                formulas_map
            ),
            {
                "k_repro": k_repro,
                "sigma_I_TO": rsd_i,
                "u_rel_fR_pct": u_rel_fr_pct,
                "sigma_r": rsd_r,
                "n": float(n_rep),
            },
            "Полная суммарная неопределенность по ГОСТ 34100"
        ).get("result"))
        u_exp_full = float(evaluate_formula(
            get_normative_expr("expanded_uncertainty_from_uc", "k_cov * u_c_rel", formulas_file, formulas_map),
            {"k_cov": 2.0, "u_c_rel": u_c_full},
            "Полная расширенная неопределенность по ГОСТ 34100"
        ).get("result"))

        limits.update({
            "repeatability_limit_r_percent": round(r_rel, 2),
            "intermediate_limit_r_ito_percent": round(r_ito_rel, 2),
            "critical_difference_cd_percent": round(cd_rel, 2),
            "trueness_norm_k_percent": round(k_norm_rel, 2),
            "combined_uncertainty_full_percent": round(u_c_full, 2),
            "expanded_uncertainty_full_percent": round(u_exp_full, 2),
        })

    return limits


def anova_precision_analysis(
    series_list: list,
    nominal_value: float = 1.0,
    formulas_file: str = "references/normative_formulas.md",
    u_ref_rel: float = 0.0,
    include_full_gost: bool = False,
    fr_model: str = "full"
) -> dict:
    """
    Выполняет статистическую обработку прецизионности, правильности и неопределенности
    по СТБ ИСО 5725 и ГОСТ 34100 (SciPy + SymPy) для произвольного числа параллелей n >= 1:
    - при n >= 2: критерий Кохрена, критерий Граббса, однофакторный ANOVA (s_r, s_L^2, s_I);
    - при n == 1: критерий Граббса и прямая оценка промежуточной прецизионности s_I по сериям
      (Кохрен и повторяемость s_r помечаются как неприменимые).

    Args:
        series_list: Список серий (форматы: {'a': ..., 'b': ...}, [y1, y2, ...], {'replicates': [...]}, или скаляры при n=1).
        nominal_value: Опорная (номинальная) концентрация добавки X_REF.
        formulas_file: Путь к файлу нормативных формул.
        u_ref_rel: Относительная стандартная неопределенность опорного значения u_rel(X_REF), %.
    """
    p = len(series_list)
    if p < 2:
        raise ValueError("Для статистической оценки прецизионности требуется минимум 2 серии измерений.")
    if nominal_value <= 0.0:
        raise ValueError(f"Опорная (номинальная) концентрация должна быть > 0, получено: {nominal_value}")
    if u_ref_rel < 0.0:
        raise ValueError(f"Относительная неопределенность u_ref_rel не может быть отрицательной: {u_ref_rel}")

    replicates_groups = [extract_series_replicates(item) for item in series_list]
    rep_counts = [len(group) for group in replicates_groups]
    if len(set(rep_counts)) != 1:
        raise ValueError(
            f"Сбалансированный план СТБ ИСО 5725 требует одинакового числа параллелей n во всех сериях "
            f"(получено по сериям: {rep_counts})."
        )

    n_replicates = rep_counts[0]
    formulas = load_formulas_from_markdown(formulas_file)
    rsd_expr = get_normative_expr("rsd_percent", "(s_val / mean_val) * 100", formulas_file, formulas)
    recovery_expr = get_normative_expr("recovery_percent", "(mean_val / c_ref) * 100", formulas_file, formulas)
    u_exp_expr = get_normative_expr("expanded_uncertainty_rel", "k * sqrt(rsd_i_to**2 + u_ref_rel**2)", formulas_file, formulas)

    if n_replicates == 1:
        series_means = [group[0] for group in replicates_groups]
        grand_mean = float(sum(series_means) / p)
        if grand_mean == 0.0:
            raise ValueError("Общее среднее значение равно нулю; относительные показатели (RSD) не определены.")
        sum_sq_means = float(sum((m - grand_mean) ** 2 for m in series_means))

        std_expr = get_normative_expr("sample_std", "sqrt(sum_sq_diff / (n - 1))", formulas_file, formulas)
        si = float(evaluate_formula(
            std_expr,
            {"sum_sq_diff": sum_sq_means, "n": float(p)},
            "СКО промежуточной прецизионности (n = 1)"
        ).get("result"))
        rsd_i = float(evaluate_formula(
            rsd_expr,
            {"s_val": si, "mean_val": grand_mean},
            "Относительное СКО промежуточной прецизионности"
        ).get("result"))

        cochran_res = cochran_test(
            [],
            n_replicates=1,
            formulas_file=formulas_file,
            num_series=p,
            formulas_map=formulas
        )
        grubbs_res = grubbs_test(series_means, formulas_file=formulas_file, formulas_map=formulas)

        recovery = float(evaluate_formula(
            recovery_expr,
            {"mean_val": grand_mean, "c_ref": float(nominal_value)},
            "Открываемость"
        ).get("result"))
        u_exp = float(evaluate_formula(
            u_exp_expr,
            {"k": 2.0, "rsd_i_to": rsd_i, "u_ref_rel": float(u_ref_rel)},
            "Расширенная неопределенность"
        ).get("result"))

        res = {
            "nominal": float(nominal_value),
            "num_series": p,
            "n_replicates": 1,
            "grand_mean": round(grand_mean, 4),
            "sr": None,
            "rsd_r_percent": None,
            "sl_sq": None,
            "si": round(si, 5),
            "rsd_i_percent": round(rsd_i, 2),
            "precision_ratio_valid": None,
            "anova_f_stat": None,
            "anova_p_value": None,
            "cochran": cochran_res,
            "grubbs": grubbs_res,
            "recovery_percent": round(recovery, 2),
            "u_ref_rel_percent": round(float(u_ref_rel), 4),
            "expanded_uncertainty_percent": round(u_exp, 2)
        }
        if include_full_gost:
            res["gost_full"] = evaluate_gost_limits_and_bias(
                replicates_groups, nominal_value, grand_mean, None, rsd_i, u_ref_rel, formulas_file, formulas, fr_model=fr_model
            )
        return res

    # Ветка n >= 2: полная обработка по СТБ ИСО 5725-2 (Кохрен + Граббс + ANOVA)
    series_means = list()
    series_variances = list()
    mean_pair_expr = get_normative_expr("pair_mean", "(a + b) / 2", formulas_file, formulas)
    var_pair_expr = get_normative_expr("pair_variance", "((a - b)**2) / 2", formulas_file, formulas)
    sample_std_expr = get_normative_expr("sample_std", "sqrt(sum_sq_diff / (n - 1))", formulas_file, formulas)

    for group in replicates_groups:
        if n_replicates == 2:
            val_a, val_b = group[0], group[1]
            mean_i = float(evaluate_formula(mean_pair_expr, {"a": val_a, "b": val_b}, "Среднее параллельных").get("result"))
            var_i = float(evaluate_formula(var_pair_expr, {"a": val_a, "b": val_b}, "Дисперсия параллельных").get("result"))
        else:
            mean_i = float(sum(group) / n_replicates)
            sum_sq_i = float(sum((y - mean_i) ** 2 for y in group))
            std_i = float(evaluate_formula(
                sample_std_expr,
                {"sum_sq_diff": sum_sq_i, "n": float(n_replicates)},
                "Внутрисерийное СКО"
            ).get("result"))
            var_i = std_i ** 2

        series_means.append(mean_i)
        series_variances.append(var_i)

    grand_mean = float(sum(series_means) / p)
    if grand_mean == 0.0:
        raise ValueError("Общее среднее значение равно нулю; относительные показатели (RSD) не определены.")

    sr_sq = float(sum(series_variances) / p)
    if sr_sq == 0.0 and len({v for g in replicates_groups for v in g}) <= 1:
        f_stat_scipy, p_val_scipy = 0.0, 1.0
    else:
        f_stat_scipy, p_val_scipy = scipy_stats.f_oneway(*replicates_groups)
        if math.isnan(float(f_stat_scipy)) or math.isinf(float(f_stat_scipy)):
            f_stat_scipy, p_val_scipy = 0.0, 1.0

    sr_expr = get_normative_expr("sr_from_var", "sqrt(ms_within)", formulas_file, formulas)
    sr = float(evaluate_formula(sr_expr, {"ms_within": sr_sq}, "СКО повторяемости").get("result"))

    rsd_r = float(evaluate_formula(rsd_expr, {"s_val": sr, "mean_val": grand_mean}, "Относительное СКО повторяемости").get("result"))

    sum_sq_means = float(sum((m - grand_mean) ** 2 for m in series_means))
    ms_between_expr = get_normative_expr("ms_between", "(n * sum_sq_means) / (p - 1)", formulas_file, formulas)
    ms_between = float(evaluate_formula(
        ms_between_expr,
        {"n": float(n_replicates), "sum_sq_means": sum_sq_means, "p": float(p)},
        "Межсерийный средний квадрат"
    ).get("result"))

    sl_sq_raw_expr = get_normative_expr("sl_sq", "(ms_between - ms_within) / n", formulas_file, formulas)
    sl_sq_raw = float(evaluate_formula(
        sl_sq_raw_expr,
        {"ms_between": ms_between, "ms_within": sr_sq, "n": float(n_replicates)},
        "Межсерийная дисперсия"
    ).get("result"))
    sl_sq = max(0.0, sl_sq_raw)

    si_expr = get_normative_expr("si_total", "sqrt(sr_sq + sl_sq)", formulas_file, formulas)
    si = float(evaluate_formula(si_expr, {"sr_sq": sr_sq, "sl_sq": sl_sq}, "СКО промежуточной прецизионности").get("result"))
    rsd_i = float(evaluate_formula(rsd_expr, {"s_val": si, "mean_val": grand_mean}, "Относительное СКО промежуточной прецизионности").get("result"))

    cochran_res = cochran_test(series_variances, n_replicates=n_replicates, formulas_file=formulas_file, formulas_map=formulas)
    grubbs_res = grubbs_test(series_means, formulas_file=formulas_file, formulas_map=formulas)

    recovery = float(evaluate_formula(
        recovery_expr,
        {"mean_val": grand_mean, "c_ref": float(nominal_value)},
        "Открываемость"
    ).get("result"))

    u_exp = float(evaluate_formula(
        u_exp_expr,
        {"k": 2.0, "rsd_i_to": rsd_i, "u_ref_rel": float(u_ref_rel)},
        "Расширенная неопределенность"
    ).get("result"))

    res = {
        "nominal": float(nominal_value),
        "num_series": p,
        "n_replicates": n_replicates,
        "grand_mean": round(grand_mean, 4),
        "sr": round(sr, 5),
        "rsd_r_percent": round(rsd_r, 2),
        "sl_sq": round(sl_sq, 6),
        "si": round(si, 5),
        "rsd_i_percent": round(rsd_i, 2),
        "precision_ratio_valid": bool(rsd_r < rsd_i),
        "anova_f_stat": round(float(f_stat_scipy), 4),
        "anova_p_value": round(float(p_val_scipy), 4),
        "cochran": cochran_res,
        "grubbs": grubbs_res,
        "recovery_percent": round(recovery, 2),
        "u_ref_rel_percent": round(float(u_ref_rel), 4),
        "expanded_uncertainty_percent": round(u_exp, 2)
    }
    if include_full_gost:
        res["gost_full"] = evaluate_gost_limits_and_bias(
            replicates_groups, nominal_value, grand_mean, rsd_r, rsd_i, u_ref_rel, formulas_file, formulas, fr_model=fr_model
        )
    return res


def calculate_loq(
    blank_values: list,
    n_replicates: int = 2,
    n_blank: int = 0,
    formulas_file: str = "references/normative_formulas.md"
) -> dict:
    """
    Рассчитывает предел количественного определения (LQ) по холостым пробам
    строго через SymPy и модели loq_from_std / loq_with_blank из normative_formulas.md.
    """
    if not isinstance(blank_values, (list, tuple)) or len(blank_values) < 2:
        raise ValueError("Для расчета LQ требуется минимум 2 измерения холостых проб.")
    if n_replicates < 1:
        raise ValueError(f"Число параллелей n должно быть >= 1, получено: {n_replicates}")
    if n_blank < 0:
        raise ValueError(f"Число холостых измерений n_b не может быть отрицательным: {n_blank}")

    vals = [_to_float(v, "холостая проба") for v in blank_values]
    m_blank = len(vals)
    mean_blank = float(sum(vals) / m_blank)
    sum_sq = float(sum((v - mean_blank) ** 2 for v in vals))

    formulas = load_formulas_from_markdown(formulas_file)
    s_lq = float(evaluate_formula(
        get_normative_expr("sample_std", "sqrt(sum_sq_diff / (n - 1))", formulas_file, formulas),
        {"sum_sq_diff": sum_sq, "n": float(m_blank)},
        "СКО холостых проб S_LQ"
    ).get("result"))

    if n_blank > 0:
        loq = float(evaluate_formula(
            get_normative_expr("loq_with_blank", "10 * S_LQ * sqrt(1 / n + 1 / n_b)", formulas_file, formulas),
            {"S_LQ": s_lq, "n": float(n_replicates), "n_b": float(n_blank)},
            "Предел количественного определения LQ (с холостой)"
        ).get("result"))
    else:
        loq = float(evaluate_formula(
            get_normative_expr("loq_from_std", "(10 * S_LQ) / sqrt(n)", formulas_file, formulas),
            {"S_LQ": s_lq, "n": float(n_replicates)},
            "Предел количественного определения LQ"
        ).get("result"))

    return {
        "n_blanks": m_blank,
        "n_replicates": int(n_replicates),
        "n_blank_sub": int(n_blank),
        "mean_blank": round(mean_blank, 6),
        "s_lq": round(s_lq, 6),
        "loq": round(loq, 6),
        "cv": round(s_lq / mean_blank, 6) if mean_blank != 0.0 else None,
    }


def elisa_calibration_analysis(
    concentrations: list,
    responses: list,
    zero_response: float | None = None,
    formulas_file: str = "references/normative_formulas.md"
) -> dict:
    """
    Линеаризация градуировочной кривой конкурентного ИФА (B/B0 = a + b * ln(C))
    методом наименьших квадратов и расчет IC50 через SymPy и normative_formulas.md.
    """
    if len(concentrations) != len(responses) or len(concentrations) < 2:
        raise ValueError("Списки концентраций и откликов должны иметь равную длину >= 2.")

    c_vals = [_to_float(c, "концентрация калибратора") for c in concentrations]
    if any(c <= 0.0 for c in c_vals):
        raise ValueError("Для логарифмической градуировки ИФА концентрации должны быть > 0.")

    r_vals = [_to_float(r, "отклик калибратора") for r in responses]
    formulas = load_formulas_from_markdown(formulas_file)

    if zero_response is not None:
        b0 = _to_float(zero_response, "оптическая плотность B0")
        if b0 <= 0.0:
            raise ValueError(f"Оптическая плотность нулевого стандарта B0 должна быть > 0, получено: {b0}")
        rel_expr = get_normative_expr("elisa_relative_binding", "B_i / B_0", formulas_file, formulas)
        y_vals = [
            float(evaluate_formula(rel_expr, {"B_i": r, "B_0": b0}, "Относительное связывание Bi/B0").get("result"))
            for r in r_vals
        ]
    else:
        y_vals = r_vals

    x_vals = [math.log(c) for c in c_vals]
    m = float(len(x_vals))
    sum_x = float(sum(x_vals))
    sum_y = float(sum(y_vals))
    sum_xy = float(sum(x * y for x, y in zip(x_vals, y_vals)))
    sum_x2 = float(sum(x ** 2 for x in x_vals))
    sum_y2 = float(sum(y ** 2 for y in y_vals))

    b = float(evaluate_formula(
        get_normative_expr("elisa_slope_b", "(m * sum_XY - sum_X * sum_Y) / (m * sum_X2 - sum_X**2)", formulas_file, formulas),
        {"m": m, "sum_XY": sum_xy, "sum_X": sum_x, "sum_Y": sum_y, "sum_X2": sum_x2},
        "Наклон градуировочной зависимости b"
    ).get("result"))
    a = float(evaluate_formula(
        get_normative_expr("elisa_intercept_a", "(sum_Y - b * sum_X) / m", formulas_file, formulas),
        {"sum_Y": sum_y, "b": b, "sum_X": sum_x, "m": m},
        "Свободный член градуировочной зависимости a"
    ).get("result"))
    r_corr = float(evaluate_formula(
        get_normative_expr(
            "elisa_pearson_r",
            "(m * sum_XY - sum_X * sum_Y) / sqrt((m * sum_X2 - sum_X**2) * (m * sum_Y2 - sum_Y**2))",
            formulas_file,
            formulas
        ),
        {"m": m, "sum_XY": sum_xy, "sum_X": sum_x, "sum_Y": sum_y, "sum_X2": sum_x2, "sum_Y2": sum_y2},
        "Коэффициент линейной корреляции Пирсона r"
    ).get("result"))
    r_sq = float(evaluate_formula(
        get_normative_expr("elisa_r_squared", "r_corr**2", formulas_file, formulas),
        {"r_corr": r_corr},
        "Коэффициент детерминации R^2"
    ).get("result"))
    ic50 = float(evaluate_formula(
        get_normative_expr("elisa_ic50", "exp((0.5 - a) / b)", formulas_file, formulas),
        {"a": a, "b": b},
        "Концентрация полумаксимального ингибирования IC50"
    ).get("result"))

    return {
        "m_points": int(m),
        "a": round(a, 8),
        "b": round(b, 8),
        "r_corr": round(r_corr, 8),
        "r_squared": round(r_sq, 8),
        "ic50": round(ic50, 8),
        "calibration_valid": bool(r_sq >= 0.98),
    }


def elisa_predict_concentration(
    response_or_od: float,
    a: float,
    b: float,
    dilution_factor: float = 1.0,
    zero_response: float | None = None,
    formulas_file: str = "references/normative_formulas.md"
) -> float:
    """
    Рассчитывает массовую долю аналита в пробе по калибровке ИФА (elisa_conc_from_response) через SymPy.
    """
    formulas = load_formulas_from_markdown(formulas_file)
    val = _to_float(response_or_od, "отклик пробы")
    if zero_response is not None:
        b0 = _to_float(zero_response, "оптическая плотность B0")
        if b0 <= 0.0:
            raise ValueError(f"B0 должен быть > 0, получено: {b0}")
        y_x = float(evaluate_formula(
            get_normative_expr("elisa_relative_binding", "B_i / B_0", formulas_file, formulas),
            {"B_i": val, "B_0": b0},
            "Относительное связывание пробы"
        ).get("result"))
    else:
        y_x = val

    return float(evaluate_formula(
        get_normative_expr("elisa_conc_from_response", "F * exp((Y_x - a) / b)", formulas_file, formulas),
        {"F": float(dilution_factor), "Y_x": y_x, "a": float(a), "b": float(b)},
        "Концентрация аналита по градуировке ИФА"
    ).get("result"))


def elisa_cross_reactivity_percent(
    ic50_ref: float,
    ic50_nt: float,
    formulas_file: str = "references/normative_formulas.md"
) -> float:
    """
    Рассчитывает коэффициент перекрестной реактивности CR_nt (%) через SymPy.
    """
    if ic50_ref <= 0.0 or ic50_nt <= 0.0:
        raise ValueError("Значения IC50 должны быть положительными.")
    formulas = load_formulas_from_markdown(formulas_file)
    return float(evaluate_formula(
        get_normative_expr("elisa_cross_reactivity", "(X_50_ref / X_50_nt) * 100", formulas_file, formulas),
        {"X_50_ref": float(ic50_ref), "X_50_nt": float(ic50_nt)},
        "Перекрестная реактивность CR_nt (%)"
    ).get("result"))


def normalize_series_collection(raw_series) -> list:
    """
    Приводит коллекцию серий (список или словарь) к упорядоченному списку.
    """
    if isinstance(raw_series, list):
        return raw_series
    if isinstance(raw_series, dict):
        result = list()
        for key in sorted(raw_series.keys(), key=lambda x: int(x) if str(x).isdigit() else str(x)):
            result.append(raw_series.get(key))
        return result
    raise ValueError("Некорректный формат поля 'series'.")


def format_statistics_report(stats_res: dict, level_label: str = "1") -> str:
    """
    Форматирует результаты статистической обработки в иерархический список Markdown без таблиц.
    """
    cochran = stats_res.get("cochran", dict())
    grubbs = stats_res.get("grubbs", dict())
    n_rep = stats_res.get("n_replicates", 2)
    num_series = stats_res.get("num_series", "—")

    lines = list((
        f"### Статистическая обработка и верификация: Уровень {level_label} (Номинал: {stats_res.get('nominal')})",
        f"- **План эксперимента**: $p = {num_series}$ серий, $n = {n_rep}$ параллельных определений",
        f"- **Общее среднее значение**: {stats_res.get('grand_mean')}",
        f"- **Проверка однородности дисперсий (критерий Кохрена)**:",
    ))

    if cochran.get("applicable", True) is False:
        lines.append(f"  * Статус: **Неприменим при $n = 1$** (отсутствуют параллельные определения)")
    else:
        lines.append(f"  * Расчетное значение $C_{{calc}}$: **{cochran.get('c_calc')}**")
        lines.append(f"  * Критическое значение $C_{{crit}}$ ($\\alpha = {cochran.get('alpha', 0.05)}$): **{cochran.get('c_crit')}**")
        lines.append(f"  * Дисперсии однородны: **{'Да' if cochran.get('is_homogeneous') else 'Нет'}**")

    lines.extend((
        f"- **Проверка отсутствия выбросов средних (критерий Граббса)**:",
        f"  * Расчетное значение $G_{{calc}}$: **{grubbs.get('g_calc')}**",
        f"  * Критическое значение $G_{{crit}}$ ($\\alpha = {grubbs.get('alpha', 0.05)}$): **{grubbs.get('g_crit')}**",
        f"  * Статистические выбросы отсутствуют: **{'Да' if not grubbs.get('has_outliers') else 'Нет'}**",
    ))

    if n_rep == 1 or stats_res.get("sr") is None:
        lines.extend((
            f"- **Оценка прецизионности (режим одиночных измерений $n = 1$)**:",
            f"  * Однофакторный ANOVA и повторяемость $s_r$: **Неприменимы при $n = 1$**",
            f"  * СКО промежуточной прецизионности $s_I$ (по сериям): **{stats_res.get('si')}** ($RSD_I = {stats_res.get('rsd_i_percent')}\\%$)",
        ))
    else:
        lines.extend((
            f"- **Результаты однофакторного дисперсионного анализа (ANOVA)**:",
            f"  * Статистика Фишера $F$: **{stats_res.get('anova_f_stat')}** ($p$-значение: {stats_res.get('anova_p_value')})",
            f"  * СКО повторяемости $s_r$: **{stats_res.get('sr')}** ($RSD_r = {stats_res.get('rsd_r_percent')}\\%$)",
            f"  * Межсерийная дисперсия $s_L^2$: **{stats_res.get('sl_sq')}**",
            f"  * СКО промежуточной прецизионности $s_I$: **{stats_res.get('si')}** ($RSD_I = {stats_res.get('rsd_i_percent')}\\%$)",
            f"  * Выполнение условия $s_r < s_I$: **{'Выполнено' if stats_res.get('precision_ratio_valid') else 'Не выполнено'}**",
        ))

    lines.extend((
        f"- **Правильность и расширенная неопределенность**:",
        f"  * Показатель открываемости (Recovery): **{stats_res.get('recovery_percent')}%**",
        f"  * Относительная стандартная неопределенность опорного значения $u_{{rel}}(X_{{REF}})$: **{stats_res.get('u_ref_rel_percent', 0.0)}%**",
        f"  * Относительная расширенная неопределенность ($k=2$): **{stats_res.get('expanded_uncertainty_percent')}%**"
    ))
    gost_full = stats_res.get("gost_full")
    if isinstance(gost_full, dict):
        fr_tag = " (формула Excel)" if gost_full.get("fr_model") == "student" else ""
        lines.extend((
            f"- **Расширенная оценка по СТБ ИСО 5725-4/6 и ГОСТ 34100{fr_tag}**:",
            f"  * Коэффициент извлечения $\\bar{{R}}$: **{gost_full.get('r_mean')}** ($u(\\bar{{R}}) = {gost_full.get('u_recovery')}$)",
            f"  * Значимость смещения ($t_{{calc}}$ / $t_{{crit}}$): **{gost_full.get('t_calc')} / {gost_full.get('t_crit')}** ({'значимо' if gost_full.get('bias_significant') else 'незначимо'})",
            f"  * Неопределенность смещения $u_{{rel}}(f_R)${fr_tag}: **{gost_full.get('u_rel_fR_percent')}%**",
        ))
        if "repeatability_limit_r_percent" in gost_full:
            lines.extend((
                f"  * Предел повторяемости $r$: **{gost_full.get('repeatability_limit_r_percent')}%**, предел $r_{{I(TO)}}$: **{gost_full.get('intermediate_limit_r_ito_percent')}%**",
                f"  * Критическая разность $CD$: **{gost_full.get('critical_difference_cd_percent')}%**, норматив $K$: **{gost_full.get('trueness_norm_k_percent')}%**",
                f"  * Полная неопределенность ГОСТ 34100{fr_tag} ($k_{{repro}}=1.4, k=2$): $u_c = {gost_full.get('combined_uncertainty_full_percent')}\\%$, $U = {gost_full.get('expanded_uncertainty_full_percent')}\\%$",
            ))
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(
        description="Статистическая обработка по СТБ ИСО 5725 (Кохрен, Граббс, ANOVA) через SciPy и SymPy для произвольного n >= 1."
    )
    parser.add_argument("--data", type=str, help="JSON-строка с данными уровня или матрицы.")
    parser.add_argument("--file", type=str, help="Путь к JSON-файлу с данными матрицы.")
    parser.add_argument(
        "--formulas-file",
        type=str,
        default="references/normative_formulas.md",
        help="Путь к файлу с нормативными формулами."
    )
    parser.add_argument(
        "--u-ref-rel",
        type=float,
        default=None,
        help="Относительная стандартная неопределенность опорного значения u_rel(X_REF), %% (по умолчанию 0.0 или из JSON)."
    )
    parser.add_argument("--full", action="store_true", help="Включить полную оценку по ГОСТ 34100 и СТБ ИСО 5725-4/6.")
    parser.add_argument("--fr-model", choices=("full", "student"), default="full", help="Модель u(f_R)/f_R: 'full' (ГОСТ) или 'student' (формула Excel).")
    parser.add_argument("--json", action="store_true", help="Вывести результат в формате JSON.")

    args = parser.parse_args()

    payload = None
    if args.file:
        with open(args.file, "r", encoding="utf-8") as f:
            payload = json.load(f)
    elif args.data:
        payload = json.loads(args.data)
    else:
        print("ОШИБКА: Укажите входные данные через --data или --file.", file=sys.stderr)
        sys.exit(1)

    try:
        if "series" in payload:
            series_list = normalize_series_collection(payload.get("series"))
            nominal = float(payload.get("nominal", 1.0))
            u_ref_rel = float(args.u_ref_rel) if args.u_ref_rel is not None else float(payload.get("u_ref_rel", 0.0))
            res = anova_precision_analysis(
                series_list,
                nominal_value=nominal,
                formulas_file=args.formulas_file,
                u_ref_rel=u_ref_rel,
                include_full_gost=args.full,
                fr_model=args.fr_model
            )
            if args.json:
                print(json.dumps(res, ensure_ascii=False, indent=2))
            else:
                print(format_statistics_report(res, level_label=str(payload.get("level", "1"))))
        elif "matrix_data" in payload:
            matrix_data = payload.get("matrix_data")
            all_results = dict()
            reports = list()
            for lvl_key, raw_series in matrix_data.items():
                series_list = normalize_series_collection(raw_series)
                lvl_stats = payload.get("level_statistics", dict()).get(str(lvl_key), dict())
                nominal = float(lvl_stats.get("nominal_mg_kg", payload.get("nominals", dict()).get(str(lvl_key), 1.0)))
                u_ref_rel = (
                    float(args.u_ref_rel)
                    if args.u_ref_rel is not None
                    else float(lvl_stats.get("u_ref_rel", payload.get("u_ref_rel", 0.0)))
                )
                res = anova_precision_analysis(
                    series_list,
                    nominal_value=nominal,
                    formulas_file=args.formulas_file,
                    u_ref_rel=u_ref_rel,
                    include_full_gost=args.full,
                    fr_model=args.fr_model
                )
                operator.setitem(all_results, str(lvl_key), res)
                reports.append(format_statistics_report(res, level_label=str(lvl_key)))
            if args.json:
                print(json.dumps(all_results, ensure_ascii=False, indent=2))
            else:
                print("\n\n".join(reports))
        elif "blanks" in payload:
            res = calculate_loq(
                payload["blanks"],
                n_replicates=int(payload.get("n_replicates", 2)),
                n_blank=int(payload.get("n_blank", 0)),
                formulas_file=args.formulas_file
            )
            print(json.dumps(res, ensure_ascii=False, indent=2))
        elif "calibration" in payload:
            cal = payload["calibration"]
            res = elisa_calibration_analysis(
                cal["concentrations"],
                cal["responses"],
                zero_response=cal.get("zero_response"),
                formulas_file=args.formulas_file
            )
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            raise ValueError("Ожидался ключ 'series', 'matrix_data', 'blanks' или 'calibration' во входном JSON.")
    except Exception as exc:
        print(f"ОШИБКА СТАТИСТИКИ: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
