# Word 的 MathType、方程式 3.0、EQ 欄位轉成 MathML（不用開 Word）。
import base64
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import eqfield  # noqa: E402
import wordmath  # noqa: E402
from mtconv import tomathml  # noqa: E402

ANGLE = "HAAAAAIApsIhAAAAAAAAALB9FgDceRYAAAAAAAMBAQMKCgEChiAiEoNCAAKGPQACiDkAAogwAAKGsAAAAA=="
LINE = "HAAAAAIAWMIYAAAAAAAAAFAqFwAsMRcAAAAAAAMBAQMKCgEDEQAAAQKBQgACgUMAAAAAAA=="


class TestMtef(unittest.TestCase):
	def test_angle(self):
		m = tomathml.fromEquationNative(base64.b64decode(ANGLE))
		self.assertIn("<mo>\u2220</mo><mi>B</mi><mo>=</mo><mn>90</mn>", m)

	def test_line(self):
		self.assertIn("<mover accent='true'><mtext>BC</mtext>", tomathml.fromEquationNative(base64.b64decode(LINE)))


class TestEq(unittest.TestCase):
	def test_math(self):
		self.assertEqual(eqfield.toLatex(r" EQ \f(10,7) "), r"\frac{10}{7}")
		m = eqfield.toMathMl(eqfield.toLatex(r" EQ \r(,18) "))
		self.assertIn("<msqrt>", m)
		self.assertIn("18", m)

	def test_not_math(self):
		self.assertIsNone(eqfield.toLatex(r" EQ \o\ac(\u25CB,1) ".replace("\\u25CB", "\u25CB")))


class TestRange(unittest.TestCase):
	def test_bad_one_is_skipped(self):
		class Range:
			Start, End = 3, 5

		def bad():
			raise IndexError("broken data")

		self.assertIsNone(wordmath._found(None, Range, bad))
		self.assertIsNone(wordmath._found(None, Range, lambda: None))


if __name__ == "__main__":
	unittest.main()
