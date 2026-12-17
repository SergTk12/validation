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


_METADATA_KEYS = {"series", "mean", "std", "variance", "series_id", "day", "analyst"}


def get_normative_expr(formula_key: str, fallback_expr: str, formulas_file: str = "references/normative_formulas.md") -> str:
    """
    Извлекает символьную формулу из файла normative_formulas.md по ключу,
    либо возвращает базовое символьное представление для обсчета через SymPy.
    """
    formulas = load_formulas_from_markdown(formulas_file)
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
        return [float(v) for v in item]

    if isinstance(item, dict):
        for list_key in ("replicates", "values"):
            if list_key in item:
                raw_vals = item.get(list_key)
                if isinstance(raw_vals, (list, tuple)) and raw_vals:
                    return [float(v) for v in raw_vals]
                raise ValueError(f"Поле '{list_key}' должно содержать непустой список чисел.")

        for scalar_key in ("value", "x", "y"):
            if scalar_key in item and item.get(scalar_key) is not None:
                return [float(item.get(scalar_key))]

        rep_keys = sorted(
            k for k in item.keys()
            if str(k) not in _METADATA_KEYS and item.get(k) is not None
        )
        if rep_keys:
            return [float(item.get(k)) for k in rep_keys]

    raise ValueError(f"Не удалось извлечь измерения из элемента серии: {item!r}")


def cochran_test(variances: list, n_replicates: int = 2, alpha: float = 0.05, formulas_file: str = "references/normative_formulas.md") -> dict:
    """
    Выполняет проверку однородности дисперсий по критерию Кохрена (СТБ ИСО 5725-2)
    через SymPy и распределение Фишера из SciPy. При n_replicates < 2 неприменим.
    """
    p = len(variances)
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

    expr = get_normative_expr("cochran_criterion", "s_max_sq / sum_s_sq", formulas_file)
    calc_res = evaluate_formula(
        expression=expr,
        variables={"s_max_sq": max_var, "sum_s_sq": sum_var},
        calculation_name="Критерий Кохрена"
    )
    c_calc = float(calc_res.get("result", 0.0))

    df1 = n_replicates - 1
    df2 = (n_replicates - 1) * (p - 1)
    f_val = float(scipy_stats.f.isf(alpha / p, df1, df2))
    c_crit_expr = get_normative_expr("cochran_critical", "1 / (1 + (p - 1) / F_val)", formulas_file)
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


def grubbs_test(series_means: list, alpha: float = 0.05, formulas_file: str = "references/normative_formulas.md") -> dict:
    """
    Выполняет проверку отсутствия выбросов среди средних (или одиночных) значений серий
    по критерию Граббса (СТБ ИСО 5725-2) с использованием распределения Стьюдента из SciPy.
    """
    p = len(series_means)
    if p < 3:
        return {
            "g_calc": 0.0,
            "g_crit": 0.0,
            "has_outliers": False,
            "num_series": p,
            "alpha": alpha
        }

    grand_mean = float(sum(series_means) / p)
    sum_sq_diff = float(sum((x - grand_mean) ** 2 for x in series_means))
    var_expr = get_normative_expr("sample_std", "sqrt(sum_sq_diff / (n - 1))", formulas_file)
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
    g_expr = get_normative_expr("grubbs_criterion", "Abs(x_ext - mean_val) / std_val", formulas_file)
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
        formulas_file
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


def anova_precision_analysis(
    series_list: list,
    nominal_value: float = 1.0,
    formulas_file: str = "references/normative_formulas.md",
    u_ref_rel: float = 0.0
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

    replicates_groups = [extract_series_replicates(item) for item in series_list]
    rep_counts = [len(group) for group in replicates_groups]
    if len(set(rep_counts)) != 1:
        raise ValueError(
            f"Сбалансированный план СТБ ИСО 5725 требует одинакового числа параллелей n во всех сериях "
            f"(получено по сериям: {rep_counts})."
        )

    n_replicates = rep_counts[0]
    rsd_expr = get_normative_expr("rsd_percent", "(s_val / mean_val) * 100", formulas_file)
    recovery_expr = get_normative_expr("recovery_percent", "(mean_val / c_ref) * 100", formulas_file)
    u_exp_expr = get_normative_expr("expanded_uncertainty_rel", "k * sqrt(rsd_i_to**2 + u_ref_rel**2)", formulas_file)

    if n_replicates == 1:
        series_means = [group[0] for group in replicates_groups]
        grand_mean = float(sum(series_means) / p)
        sum_sq_means = float(sum((m - grand_mean) ** 2 for m in series_means))

        std_expr = get_normative_expr("sample_std", "sqrt(sum_sq_diff / (n - 1))", formulas_file)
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

        cochran_res = cochran_test([], n_replicates=1, formulas_file=formulas_file)
        grubbs_res = grubbs_test(series_means, formulas_file=formulas_file)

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

        return {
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

    # Ветка n >= 2: полная обработка по СТБ ИСО 5725-2 (Кохрен + Граббс + ANOVA)
    series_means = list()
    series_variances = list()
    mean_pair_expr = get_normative_expr("pair_mean", "(a + b) / 2", formulas_file)
    var_pair_expr = get_normative_expr("pair_variance", "((a - b)**2) / 2", formulas_file)
    sample_std_expr = get_normative_expr("sample_std", "sqrt(sum_sq_diff / (n - 1))", formulas_file)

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

    f_stat_scipy, p_val_scipy = scipy_stats.f_oneway(*replicates_groups)
    if math.isnan(float(f_stat_scipy)):
        f_stat_scipy, p_val_scipy = 0.0, 1.0

    grand_mean = float(sum(series_means) / p)
    sr_sq = float(sum(series_variances) / p)

    sr_expr = get_normative_expr("sr_from_var", "sqrt(ms_within)", formulas_file)
    sr = float(evaluate_formula(sr_expr, {"ms_within": sr_sq}, "СКО повторяемости").get("result"))

    rsd_r = float(evaluate_formula(rsd_expr, {"s_val": sr, "mean_val": grand_mean}, "Относительное СКО повторяемости").get("result"))

    sum_sq_means = float(sum((m - grand_mean) ** 2 for m in series_means))
    ms_between_expr = get_normative_expr("ms_between", "(n * sum_sq_means) / (p - 1)", formulas_file)
    ms_between = float(evaluate_formula(
        ms_between_expr,
        {"n": float(n_replicates), "sum_sq_means": sum_sq_means, "p": float(p)},
        "Межсерийный средний квадрат"
    ).get("result"))

    sl_sq_raw_expr = get_normative_expr("sl_sq", "(ms_between - ms_within) / n", formulas_file)
    sl_sq_raw = float(evaluate_formula(
        sl_sq_raw_expr,
        {"ms_between": ms_between, "ms_within": sr_sq, "n": float(n_replicates)},
        "Межсерийная дисперсия"
    ).get("result"))
    sl_sq = max(0.0, sl_sq_raw)

    si_expr = get_normative_expr("si_total", "sqrt(sr_sq + sl_sq)", formulas_file)
    si = float(evaluate_formula(si_expr, {"sr_sq": sr_sq, "sl_sq": sl_sq}, "СКО промежуточной прецизионности").get("result"))
    rsd_i = float(evaluate_formula(rsd_expr, {"s_val": si, "mean_val": grand_mean}, "Относительное СКО промежуточной прецизионности").get("result"))

    cochran_res = cochran_test(series_variances, n_replicates=n_replicates, formulas_file=formulas_file)
    grubbs_res = grubbs_test(series_means, formulas_file=formulas_file)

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

    return {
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
        lines.append(f"  * Критическое значение $C_{{crit}}$ ($\\alpha = 0.05$): **{cochran.get('c_crit')}**")
        lines.append(f"  * Дисперсии однородны: **{'Да' if cochran.get('is_homogeneous') else 'Нет'}**")

    lines.extend((
        f"- **Проверка отсутствия выбросов средних (критерий Граббса)**:",
        f"  * Расчетное значение $G_{{calc}}$: **{grubbs.get('g_calc')}**",
        f"  * Критическое значение $G_{{crit}}$ ($\\alpha = 0.05$): **{grubbs.get('g_crit')}**",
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
                u_ref_rel=u_ref_rel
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
                    u_ref_rel=u_ref_rel
                )
                operator.setitem(all_results, str(lvl_key), res)
                reports.append(format_statistics_report(res, level_label=str(lvl_key)))
            if args.json:
                print(json.dumps(all_results, ensure_ascii=False, indent=2))
            else:
                print("\n\n".join(reports))
        else:
            raise ValueError("Ожидался ключ 'series' или 'matrix_data' во входном JSON.")
    except Exception as exc:
        print(f"ОШИБКА СТАТИСТИКИ: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
