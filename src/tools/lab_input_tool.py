"""
Инструменты сбора исходных данных для агента 'Лаборант'.
"""

import os
import yaml
from typing import Optional

def lab_console_input_tool(prompt_message: str, default_value: Optional[str] = None) -> str:
    """
    Запрашивает недостающую информацию у пользователя через стандартный консольный ввод (функция input()).
    Используется лаборантом ТОЛЬКО тогда, когда нужных параметров нет ни в базе данных, ни в rm.yaml.

    Args:
        prompt_message: Понятный для биолога/пользователя вопрос с указанием недостающего параметра и единиц измерения.
        default_value: Значение по умолчанию (будет использовано, если пользователь просто нажмет Enter).
    """
    prompt_display = f"\n[ЗАПРОС ЛАБОРАНТА]: {prompt_message}"
    if default_value:
        prompt_display += f" (по умолчанию: '{default_value}')"
    prompt_display += "\nВведите значение > "

    try:
        user_response = input(prompt_display).strip()
        if not user_response and default_value is not None:
            print(f"[ИНФО] Пользователь выбрал значение по умолчанию: {default_value}")
            return default_value

        print(f"[ИНФО] Получен ответ пользователя: {user_response}")
        return user_response

    except EOFError:
        fallback = default_value or "нет данных"
        print(f"[ПРЕДУПРЕЖДЕНИЕ] Консольный ввод недоступен (EOF). Применено значение: {fallback}")
        return fallback
    except Exception as error_msg:
        print(f"[ОШИБКА] Сбой при запросе ввода у пользователя: {error_msg}")
        return default_value or str(error_msg)


def read_rm_yaml_tool(file_path: str = "rm.yaml") -> str:
    """
    Читает первичные параметры стандартных образцов (название, производитель,
    массовая доля PRM, растворитель, его чистота) из локального файла rm.yaml.

    Args:
        file_path: Путь к файлу конфигурации стандартных образцов (rm.yaml).
    """
    print(f"[ИНСТРУМЕНТ RM] Чтение параметров стандартных образцов из: {file_path}")
    if not os.path.exists(file_path):
        project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        candidates = (
            os.path.join("references", file_path),
            os.path.join(project_root, file_path),
            os.path.join(project_root, "references", os.path.basename(file_path)),
        )
        resolved = next((p for p in candidates if os.path.exists(p)), None)
        if resolved:
            file_path = resolved
        else:
            error_msg = f"[ОШИБКА] Файл стандартных образцов {file_path} не найден!"
            print(error_msg)
            return error_msg

    try:
        with open(file_path, "r", encoding="utf-8") as yaml_file:
            rm_data = yaml.safe_load(yaml_file)

        if not rm_data or "reference_materials" not in rm_data:
            return f"Файл {file_path} прочитан, но список 'reference_materials' пуст."

        materials = rm_data["reference_materials"]
        output_lines = [f"Из файла '{file_path}' успешно загружено стандартных образцов: {len(materials)}\n"]
        
        for idx, mat in enumerate(materials, start=1):
            output_lines.append(
                f"Образец #{idx}:\n"
                f"  - Наименование (name): {mat.get('name')}\n"
                f"  - Производитель (manufacturer): {mat.get('manufacturer')}\n"
                f"  - Каталожный номер (catalog_number): {mat.get('catalog_number')}\n"
                f"  - Номер серии (lot_number): {mat.get('lot_number', 'не указан')}\n"
                f"  - CAS-номер (cas_number): {mat.get('cas_number', 'не указан')}\n"
                f"  - Молярная масса (molecular_weight): {mat.get('molecular_weight', 'не указана')}\n"
                f"  - Массовая доля основного вещества P_RM: {mat.get('purity_percent')}%\n"
                f"  - Допуск чистоты ΔP_RM: {mat.get('purity_tolerance_percent', 'не указан')}\n"
                f"  - Расширенная неопределенность U (P_RM): {mat.get('purity_expanded_uncertainty_percent', 'не указана')}%\n"
                f"  - Растворитель: {mat.get('solvent')}\n"
                f"  - Производитель растворителя: {mat.get('solvent_manufacturer')}\n"
                f"  - Каталожный номер растворителя: {mat.get('solvent_catalog_number')}\n"
                f"  - Массовая доля растворителя: {mat.get('solvent_purity_percent')}%\n"
            )

        return "\n".join(output_lines)

    except Exception as error_msg:
        err = f"[ОШИБКА] Не удалось прочитать YAML-файл {file_path}: {error_msg}"
        print(err)
        return err
