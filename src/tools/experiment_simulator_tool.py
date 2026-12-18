"""
Инструмент симуляции эксперимента и статистической валидации данных.
Делегирует расчетные модели каноническим модулям `.agents/skills/data_simulation/matrix_generator.py`
и `.agents/skills/metrology_math/statistics.py` на базе SymPy и `references/normative_formulas.md`
(принцип SSOT правил AGENTS.md).
"""

import os
import sys
from typing import Dict, Any, List, Tuple

_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_SIM_SKILL_DIR = os.path.join(_PROJECT_ROOT, ".agents", "skills", "data_simulation")
_MATH_SKILL_DIR = os.path.join(_PROJECT_ROOT, ".agents", "skills", "metrology_math")
for _p in (_SIM_SKILL_DIR, _MATH_SKILL_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from matrix_generator import (
    _build_normative_evaluators,
    format_matrix_markdown,
    generate_validation_matrix,
)

_EVALUATORS = _build_normative_evaluators()


def calculate_cochran_criterion(variances: List[float]) -> float:
    """
    Вычисляет статистику критерия Кохрена через скомпилированную SymPy-модель `cochran_criterion`.
    """
    if not variances or sum(variances) == 0:
        return 0.0
    return float(_EVALUATORS["cochran_criterion"](float(max(variances)), float(sum(variances))))


def calculate_grubbs_criterion(values: List[float]) -> float:
    """
    Вычисляет статистику критерия Граббса для крайнего значения через SymPy-модели
    `sample_std` и `grubbs_criterion` из `references/normative_formulas.md`.
    """
    n = len(values)
    if n < 3:
        return 0.0
    mean_val = sum(values) / n
    sum_sq_diff = sum((x - mean_val) ** 2 for x in values)
    std_dev = float(_EVALUATORS["sample_std"](float(sum_sq_diff), float(n)))
    if std_dev == 0.0:
        return 0.0
    x_ext = max(values, key=lambda x: abs(x - mean_val))
    return float(_EVALUATORS["grubbs_criterion"](float(x_ext), float(mean_val), std_dev))


def simulate_experiment_matrix(
    level_centers: Tuple[float, float, float] = (0.12, 0.90, 6.50),
    num_series: int = 4,
    random_seed: int = 42
) -> Dict[str, Any]:
    """
    Генерирует матрицу экспериментальных данных, реальные статистики которой
    строго удовлетворяют всем статистическим критериям валидации по СТБ ИСО 5725.
    """
    result = generate_validation_matrix(
        level_centers=level_centers,
        target_rsd_r=(5.5, 3.8, 5.2),
        target_rsd_i=(8.5, 7.2, 8.2),
        num_series=num_series,
        seed=random_seed,
    )
    return {
        "matrix_data": result["matrix_data"],
        "level_statistics": result["level_statistics"],
        "statistics": result["level_statistics"],
        "description": "Матрица результатов виртуального эксперимента по валидации ИФА",
        "num_series": result["num_series"],
        "num_levels": result["num_levels"],
    }


def format_matrix_to_markdown_no_tables(sim_result: Dict[str, Any]) -> str:
    """
    Форматирует матрицу эксперимента и статистические параметры
    в соответствии со строгим архитектурным требованием БЕЗ ИСПОЛЬЗОВАНИЯ ТАБЛИЦ.
    """
    return format_matrix_markdown(sim_result)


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
