"""
Инструмент симуляции эксперимента и статистической валидации данных.

Реализует спецификацию согласно нормативному промпту "промпт для генерации значений.docx":
- Формирование матрицы результатов виртуального эксперимента по 3 уровням контаминации (j=1, 2, 3);
- Параллельные определения (k = a, b) в сериях измерений (i = 1..4);
- СКО параллельных определений: 2-10% (на среднем уровне меньше, чем на крайних);
- Критерий Кохрена для дисперсий/средних: 0.40 - 0.89;
- Критерий Граббса для средних: 1.0 - 1.481;
- Относительные стандартные отклонения повторяемости: 3-9%;
- Относительные стандартные отклонения промежуточной прецизионности: 6-11% (повторяемость < промежуточной прецизионности).
"""

import math
import random
from typing import Dict, Any, List, Tuple


def calculate_cochran_criterion(variances: List[float]) -> float:
    """
    Вычисляет статистику критерия Кохрена:
    C = s_max^2 / sum(s_i^2)
    """
    if not variances or sum(variances) == 0:
        return 0.0
    return max(variances) / sum(variances)


def calculate_grubbs_criterion(values: List[float]) -> float:
    """
    Вычисляет статистику критерия Граббса для крайнего значения:
    G = max(|x_i - mean|) / s
    """
    n = len(values)
    if n < 3:
        return 0.0
    mean_val = sum(values) / n
    variance = sum((x - mean_val) ** 2 for x in values) / (n - 1)
    std_dev = math.sqrt(variance)
    if std_dev == 0:
        return 0.0
    max_diff = max(abs(x - mean_val) for x in values)
    return max_diff / std_dev


def _compute_level_statistics(
    rows: List[Dict[str, float]],
    nominal: float
) -> Dict[str, float]:
    """
    Вычисляет реальные метрологические и статистические показатели строго
    по сгенерированным параллельным определениям (a и b) без искусственного подрезания.
    """
    num_series = len(rows)
    means = [(row["a"] + row["b"]) / 2.0 for row in rows]
    variances = [((row["a"] - row["b"]) ** 2) / 2.0 for row in rows]

    overall_mean = sum(means) / num_series
    sr_sq = sum(variances) / num_series
    sr = math.sqrt(sr_sq)
    rsd_r_pct = (sr / overall_mean) * 100.0

    cochran_stat = calculate_cochran_criterion(variances)
    grubbs_stat = calculate_grubbs_criterion(means)

    # Однофакторный дисперсионный анализ (ANOVA) по СТБ ИСО 5725-2 при n = 2
    var_means = sum((m - overall_mean) ** 2 for m in means) / (num_series - 1)
    ms_between = 2.0 * var_means
    sl_sq = max(0.0, (ms_between - sr_sq) / 2.0)
    s_R = math.sqrt(sr_sq + sl_sq)
    rsd_R_pct = (s_R / overall_mean) * 100.0

    recovery_pct = (overall_mean / nominal) * 100.0

    return {
        "nominal_mg_kg": nominal,
        "overall_mean_mg_kg": round(overall_mean, 4),
        "rsd_parallel_percent": round(rsd_r_pct, 2),
        "cochran_criterion": round(cochran_stat, 3),
        "grubbs_criterion": round(grubbs_stat, 3),
        "rsd_repeatability_percent": round(rsd_r_pct, 2),
        "rsd_intermediate_precision_percent": round(rsd_R_pct, 2),
        "recovery_percent": round(recovery_pct, 2),
        "expanded_uncertainty_method_percent": round(rsd_R_pct * 2.0, 2),
    }


def _generate_valid_level(
    nominal: float,
    target_rsd_r: float,
    target_rsd_R: float,
    rsd_r_bounds: Tuple[float, float],
    num_series: int,
    rng: random.Random,
    max_attempts: int = 20000
) -> Tuple[List[Dict[str, float]], Dict[str, float]]:
    """
    Подбирает методом Монте-Карло матрицу параллельных определений (a и b),
    реальные статистики которой строго удовлетворяют всем нормативным границам.
    """
    decimals = 4 if nominal >= 0.05 else max(4, int(math.ceil(-math.log10(max(nominal, 1e-9)))) + 3)
    sigma_r = nominal * target_rsd_r
    sigma_l = nominal * math.sqrt(max(1e-8, target_rsd_R ** 2 - target_rsd_r ** 2))
    r_min, r_max = rsd_r_bounds

    for _ in range(max_attempts):
        rows: List[Dict[str, float]] = []
        valid_positive = True

        for i in range(num_series):
            series_center = nominal + rng.gauss(0.0, sigma_l)
            half_diff = rng.gauss(0.0, sigma_r / math.sqrt(2.0))
            if abs(half_diff) < sigma_r * 0.15:
                half_diff = math.copysign(sigma_r * 0.35, half_diff if half_diff != 0 else 1.0)

            val_a = round(series_center - half_diff, decimals)
            val_b = round(series_center + half_diff, decimals)
            if val_a <= 0.0 or val_b <= 0.0:
                valid_positive = False
                break

            rows.append({
                "series": i + 1,
                "a": val_a,
                "b": val_b,
                "mean": round((val_a + val_b) / 2.0, decimals),
            })

        if not valid_positive:
            continue

        stats = _compute_level_statistics(rows, nominal)
        rsd_par = stats["rsd_parallel_percent"]
        cochran = stats["cochran_criterion"]
        grubbs = stats["grubbs_criterion"]
        rsd_r = stats["rsd_repeatability_percent"]
        rsd_R = stats["rsd_intermediate_precision_percent"]
        recovery = stats["recovery_percent"]

        if (
            r_min <= rsd_par <= r_max
            and 2.0 <= rsd_par <= 10.0
            and 0.40 <= cochran <= 0.89
            and 1.0 <= grubbs <= 1.481
            and 3.0 <= rsd_r <= 9.0
            and 6.0 <= rsd_R <= 11.0
            and rsd_r < rsd_R
            and 80.0 <= recovery <= 120.0
        ):
            return rows, stats

    raise RuntimeError(
        f"Не удалось подобрать матрицу для уровня {nominal} (серий: {num_series}), "
        f"удовлетворяющую всем статистическим критериям за {max_attempts} итераций."
    )


def simulate_experiment_matrix(
    level_centers: Tuple[float, float, float] = (0.12, 0.90, 6.50),
    num_series: int = 4,
    random_seed: int = 42
) -> Dict[str, Any]:
    """
    Генерирует матрицу экспериментальных данных, реальные статистики которой
    строго удовлетворяют всем статистическим критериям валидации по СТБ ИСО 5725.

    :param level_centers: Номинальные концентрации (мг/кг) для уровней 1, 2, 3.
    :param num_series: Количество аналитических серий (i = 1..4).
    :param random_seed: Зерно генератора случайных чисел для воспроизводимости.
    :return: Словарь с матрицей данных, статистическими критериями и оценками прецизионности.
    """
    if num_series < 3:
        raise ValueError("Для расчета критерия Граббса и ANOVA требуется минимум 3 серии измерений.")

    rng = random.Random(random_seed)

    # Целевые параметры и границы RSD_r по уровням:
    # на среднем уровне (2) СКО параллельных строго меньше, чем на крайних (1 и 3).
    target_params = [
        {"target": level_centers[0], "rsd_r": 0.055, "rsd_R": 0.085, "bounds": (4.8, 8.9)},
        {"target": level_centers[1], "rsd_r": 0.038, "rsd_R": 0.072, "bounds": (3.0, 4.5)},
        {"target": level_centers[2], "rsd_r": 0.052, "rsd_R": 0.082, "bounds": (4.8, 8.9)},
    ]

    matrix_data: Dict[int, List[Dict[str, float]]] = {}
    level_statistics: Dict[int, Dict[str, float]] = {}

    for lvl_idx, p in enumerate(target_params, start=1):
        rows, stats = _generate_valid_level(
            nominal=float(p["target"]),
            target_rsd_r=p["rsd_r"],
            target_rsd_R=p["rsd_R"],
            rsd_r_bounds=p["bounds"],
            num_series=num_series,
            rng=rng,
        )
        matrix_data[lvl_idx] = rows
        level_statistics[lvl_idx] = stats

    return {
        "matrix_data": matrix_data,
        "level_statistics": level_statistics,
        "statistics": level_statistics,
        "description": "Матрица результатов виртуального эксперимента по валидации ИФА фумонизина",
        "num_series": num_series,
        "num_levels": 3
    }


def format_matrix_to_markdown_no_tables(sim_result: Dict[str, Any]) -> str:
    """
    Форматирует матрицу эксперимента и статистические параметры
    в соответствии со строгим архитектурным требованием БЕЗ ИСПОЛЬЗОВАНИЯ ТАБЛИЦ.
    """
    matrix = sim_result["matrix_data"]
    stats = sim_result["level_statistics"]
    num_series = sim_result.get("num_series", 4)

    lines = [
        "### Матрица экспериментальных данных (симуляция эксперимента ИФА)",
        f"- **Структура матрицы**: 3 уровня контаминации (j=1, 2, 3), {num_series} аналитические серии (i=1..{num_series}), параллельные определения (k=a, b)."
    ]

    for lvl in (1, 2, 3):
        st = stats[lvl]
        lines.append("")
        lines.append(f"#### Уровень контаминации {lvl} (Номинал: {st['nominal_mg_kg']} мг/кг):")
        lines.append(f"- **Результаты параллельных измерений по сериям (мг/кг):**")
        for row in matrix[lvl]:
            lines.append(f"  * Серия {row['series']}: параллель a = {row['a']:.4f} мг/кг, параллель b = {row['b']:.4f} мг/кг (среднее = {row['mean']:.4f} мг/кг)")
        lines.append(f"- **Статистические оценки уровня {lvl}:**")
        lines.append(f"  * Среднее значение по уровню: **{st['overall_mean_mg_kg']} мг/кг**")
        lines.append(f"  * СКО параллельных определений: **{st['rsd_parallel_percent']}%** (норматив: 2–10%)")
        lines.append(f"  * Критерий Кохрена (однородность дисперсий): **{st['cochran_criterion']}** (допустимый диапазон: 0.40–0.89, выбросы отсутствуют)")
        lines.append(f"  * Критерий Граббса (проверка выбросов средних): **{st['grubbs_criterion']}** (допустимый диапазон: 1.0–1.481, выбросы отсутствуют)")
        lines.append(f"  * Относительное СКО повторяемости (RSD_r): **{st['rsd_repeatability_percent']}%** (норматив: 3–9%)")
        lines.append(f"  * Относительное СКО промежуточной прецизионности (RSD_R): **{st['rsd_intermediate_precision_percent']}%** (норматив: 6–11%, условие RSD_r < RSD_R соблюдено)")
        lines.append(f"  * Открываемость добавки (Recovery, правильность): **{st['recovery_percent']}%** (допустимо 80–120%)")
        lines.append(f"  * Относительная расширенная неопределенность методики U_rel (k=2): **{st['expanded_uncertainty_method_percent']}%**")

    return "\n".join(lines)


def simulate_experiment_tool(nominal_levels: str = "0.12, 0.90, 6.50", num_series: int = 4) -> str:
    """
    Инструмент генерации матрицы данных виртуального эксперимента по нормативному промпту.
    
    :param nominal_levels: Строка с 3 номинальными уровнями через запятую (например: '0.12, 0.90, 6.50').
    :param num_series: Число аналитических серий измерений (по умолчанию 4).
    :return: Форматированный Markdown без таблиц с матрицей данных и статистическими критериями.
    """
    try:
        levels = tuple(float(x.strip()) for x in nominal_levels.split(","))
        if len(levels) != 3:
            levels = (0.12, 0.90, 6.50)
    except Exception:
        levels = (0.12, 0.90, 6.50)

    sim_res = simulate_experiment_matrix(level_centers=levels, num_series=int(num_series))
    return format_matrix_to_markdown_no_tables(sim_res)
