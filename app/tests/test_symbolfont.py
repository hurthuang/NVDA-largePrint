# Word「插入符號」的字（Symbol 字型的負號、等號）補回來
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import symbolfont as S

XML = (
	'<pkg:x><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p>%s</w:p>'
	"</w:body></w:document></pkg:x>"
)


def sym(code, font="Symbol"):
	return '<w:r><w:sym w:font="%s" w:char="%s"/></w:r>' % (font, code)


class Symbols(unittest.TestCase):
	def test_table(self):
		self.assertEqual(len(S._SYMBOL), 224)
		for code, ch in (("F02D", "−"), ("F03D", "="), ("F0A3", "≤"), ("F0B3", "≥"), ("F0D0", "∠"), ("F061", "α"), ("F0B9", "≠"), ("F0FE", "⎭")):
			self.assertEqual(S.symbolChar("Symbol", code), ch)
		self.assertEqual(S.symbolChar("Wingdings", "F081"), "①")
		self.assertEqual(S.symbolChar("Webdings", "F081"), "")
		self.assertEqual(S.symbolChar("Times New Roman", "2264"), "≤")

	def test_parens(self):
		xml = XML % ("<w:r><w:t>(</w:t></w:r>" + sym("F02D") + "<w:r><w:t>12(</w:t></w:r>")
		self.assertEqual(S.parens(xml), [None, "−", None])
		code = '<w:r><w:fldChar w:fldCharType="begin"/></w:r>' + sym("F03D") + '<w:r><w:fldChar w:fldCharType="separate"/></w:r>'
		self.assertEqual(S.parens(XML % (code + sym("F02B") + '<w:r><w:fldChar w:fldCharType="end"/></w:r>')), ["+"])
		self.assertEqual(S.parens(XML % "<w:r><w:t>(a)</w:t></w:r>"), [])

	def test_missing(self):
		self.assertEqual(S.fillMissing("(12,10)", "((12,10)", [None, "−"]), "(−12,10)")
		self.assertEqual(S.fillMissing("", "(", ["="]), "=")
		self.assertEqual(S.fillMissing("1. ab", "a(b", ["+"]), "1. a+b")
		self.assertEqual(S.fillMissing("ab", "a((b", ["=", "−"]), "a=−b")
		self.assertEqual(S.fillMissing("，\r", "\x01(\x01，\r", ["="]), "=，\r")

	def test_wrong(self):
		self.assertEqual(S.fillMissing("a>b@ 3", "a(b( 3", ["=", "="]), "a=b= 3")
		self.assertEqual(S.fillMissing("x>y", "x(y", [""]), "x>y")

	def test_fields(self):
		"""EQ 欄位排的題號：Word 兩邊都沒給，照位置加進去"""
		self.assertEqual(S.fillMissing("（D）正十二", "（D）正十二", [], [(3, "１.")]), "（D）１.正十二")
		self.assertEqual(S.fillMissing("", "", [], [(0, "①")]), "①")
		self.assertEqual(S.fillMissing("x2", "x(2", ["−"], [(2, "①")]), "x−①2")
		self.assertEqual(S.fillMissing("x>2", "x(2", ["="], [(2, "①")]), "x=①2")
		self.assertEqual(S._toText(" EQ \\o(　,１.)"), "１.")
		self.assertEqual(S._toText(" EQ \\o\\ac(○,12)"), "⑫")
		self.assertIsNone(S._toText(" EQ \\f(1,2)"))

	def test_paragraph(self):
		"""一段的欄位碼一次問完：題號、注音、分數裡再包欄位"""
		p = S.Paragraph(100, "（D）\x13EQ \\o(　,１.)\x15正\x13EQ \\f(\x13EQ \\r(2)\x15,3)\x15(二")
		self.assertEqual(p.part(100, p.end), ("（D）正(二", [(3, "１.")]))
		self.assertEqual(p.part(103, 116), ("", [(0, "１.")]))
		self.assertEqual(p.part(116, p.end), ("正(二", []))
		inner = p.fields[2]
		self.assertIs(p.outer(inner), p.fields[1])
		self.assertIs(p.fieldAt(103), p.fields[0])
		self.assertEqual(p.fields[0].end, 116)
		q = S.Paragraph(0, "見\x13 REF a \x14第3頁\x15\r")
		self.assertEqual(q.part(0, q.end), ("見第3頁\r", []))

	def test_align(self):
		"""Word 少給的位置：MathType 的結果、錨定的浮動圖"""
		t = "a\x13 EMBED Equation.3  \x15b\r"
		self.assertEqual(S._align(t, 10, 10 + len(t) + 2, None), ("a\x13 EMBED Equation.3  \x14\x01\x15b\r", True))

		class Fields:
			Count = 1

			@staticmethod
			def Item(i):
				return type("F", (), {"Code": type("C", (), {"Start": 15})})
		t = "（A）\x13 EQ \\o(　,６.)\x15如\r"
		got, exact = S._align(t, 10, 10 + len(t) + 1, type("R", (), {"Fields": Fields}))
		self.assertEqual((got, exact), ("（A）\0" + t[3:], False))
		p = S.Paragraph(10, got, exact)
		self.assertEqual(p.part(14, 28)[1], [(0, "６.")])

	def test_several_characters(self):
		"""UIA 給好幾個字的符號"""
		self.assertEqual(S.fillMissing("100％ ==>23", "100％ (23", ["⇒"]), "100％ ⇒23")
		self.assertEqual(S.fillMissing("b2－4ac(,)0時", "b2－4ac(0時", ["≥"]), "b2－4ac≥0時")

	def test_different_text(self):
		self.assertEqual(S.fillMissing("xy", "a(b", ["+"]), "xy")
		self.assertEqual(S.fillMissing("ab", "a(b", []), "ab")


if __name__ == "__main__":
	unittest.main()
