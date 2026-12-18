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
        
        self.assertIn("успешно загружено стандартных образцов: 3", output)
        self.assertIn("Фумонизин B1", output)
        self.assertIn("Cayman Chemical", output)
        self.assertIn("62580", output)
        self.assertIn("Фумонизин B2", output)
        self.assertIn("Toronto Research Chemicals", output)
        self.assertIn("F862755", output)
        self.assertIn("Фумонизин B3", output)
        self.assertIn("Qingdao IniKem BioPharmaTech Co.,Ltd", output)
        self.assertIn("IK-FB3", output)
        self.assertIn("99.5%", output)
        self.assertIn("0.5%", output)


if __name__ == "__main__":
    unittest.main()
