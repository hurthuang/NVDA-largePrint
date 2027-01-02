# Word 的 MathType、方程式 3.0、EQ 欄位轉成 MathML（不用開 Word）。
import base64
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(1, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "globalPlugins", "largePrint"))
import eqfield  # noqa: E402
import symbolfont  # noqa: E402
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


class Omml(unittest.TestCase):
	def test_unknown_prefix(self):
		import xml.etree.ElementTree as ET
		xml = '<a><m:oMath><m:r><w:rPr><w99:x w99:y="1"/></w:rPr><m:t>2</m:t></m:r></m:oMath></a>'
		ET.fromstring(wordmath.ommlOf(xml))


class Nested(unittest.TestCase):
	def test_shown(self):
		para = symbolfont.Paragraph(0, "甲\x13 QUOTE \x14\x13 eq a \x15\x15乙\x13 IF \x13 eq b \x15 \x14c\x15\x13 eq \x13 eq d \x15\x15")
		self.assertEqual([f.code.strip() for f in para.fields if wordmath._shown(para, f) and symbolfont.isEq(f.code)],
			["eq a", "eq \x13 eq d \x15"])


class Line(unittest.TestCase):
	"""一行字夾數學式：假的 Word。"""

	def line(self, a, b, text=""):
		class Doc:
			def Range(self, *_a):
				return type("R", (), {"ListFormat": type("L", (), {"ListString": "1."})})
		para = symbolfont.Paragraph(0, "若\x13 eq 1 \x14\x15，則\x13 eq 2 \x14\x15的值\r")
		got = object.__new__(wordmath._Para)
		got.doc, got.para, got.any, got.omml, got._xml, got._marks = Doc(), para, True, False, "", None
		got.items = [wordmath._Item(f.start, f.end, "%d 分之 1" % (i + 2), "<m%d/>" % i) for i, f in enumerate(para.fields)]

		class Rng:
			def CompareEndpoints(self, end, other, _o):
				return a if other != self else a - b
		window = type("W", (), {"Document": Doc()})
		with mock.patch.multiple(wordmath, _isDoc=lambda h: True, _window=lambda h: (window, h), _paraOf=lambda *_a: got), \
				mock.patch.object(symbolfont, "paragraphAt", lambda *_a: para):
			return wordmath.lineText(1, type("T", (), {"DocumentRange": None}), Rng(), text), para

	def test_whole(self):
		(text, spans), _p = self.line(0, 24, "1. 若，則的值")
		self.assertEqual(text, "1. 若 2 分之 1 ，則 3 分之 1 的值\r")
		self.assertEqual([text[a:b] for a, b, _m in spans], ["2 分之 1", "3 分之 1"])

	def test_part(self):
		_got, p = self.line(0, 24)
		(text, _s), _p = self.line(p.fields[0].end, 24)
		self.assertEqual(text, "，則 3 分之 1 的值\r")
		self.assertIsNone(self.line(p.fields[1].end, 24)[0])  # 沒有數學式：照原本的方式讀


if __name__ == "__main__":
	unittest.main()
