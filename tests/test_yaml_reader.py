"""
Тесты для чтения спецификации стандартных образцов rm.yaml.
"""

import unittest
from src.tools.lab_input_tool import read_rm_yaml_tool


class TestRMYamlReader(unittest.TestCase):
    """Тестирование инструмента извлечения параметров RM."""

    def test_read_existing_rm_yaml(self):
        """Проверка чтения эталонного файла rm.yaml."""
        output = read_rm_yaml_tool("rm.yaml")
        
        self.assertIn("успешно загружено стандартных образцов", output)
        self.assertIn("Афлатоксин B1", output)
        self.assertIn("98.5%", output)
        self.assertIn("Ацетонитрил", output)


if __name__ == "__main__":
    unittest.main()
