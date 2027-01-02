# 存資料的名稱不能跟函式同名：同名會把函式蓋掉（2027-01-01：_where 蓋掉，滑鼠指到字都不放大）。
import ast
import glob
import os
import unittest

APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Names(unittest.TestCase):
	def test_no_attribute_hides_a_method(self):
		bad = []
		for path in glob.glob(os.path.join(APP, "*.py")):
			with open(path, encoding="utf-8-sig") as f:
				tree = ast.parse(f.read())
			for cls in (n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)):
				methods = {n.name for n in cls.body if isinstance(n, ast.FunctionDef)}
				for n in ast.walk(cls):
					if (isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Store)
							and isinstance(n.value, ast.Name) and n.value.id == "self" and n.attr in methods):
						bad.append((os.path.basename(path), cls.name, n.attr, n.lineno))
		self.assertEqual(bad, [])


if __name__ == "__main__":
	unittest.main()
