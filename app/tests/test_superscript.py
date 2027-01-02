# 上標、下標的念法（不用開 Word）。寫法：^{…} 上標、_{…} 下標。
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import superscript as s  # noqa: E402


def parse(t):
	text, marks = "", []
	for m in re.finditer(r"([\^_])\{(.*?)\}|(.)", t, re.S):
		x = m[2] if m[1] else m[3]
		text += x
		marks += [{"^": 1, "_": -1, None: 0}[m[1]]] * len(x)
	return text, marks


def say(t):
	got = s.rewrite(*parse(t))
	return got[0] if got else None


class Say(unittest.TestCase):
	def test_all(self):
		for t, want in (
			("(D) 2^{2}×3^{2}×5×7^{2}", "(D) 2 的平方×3 的平方×5×7 的平方"),
			("2^{3}×3^{3}", "2 的 3 次方×3 的 3 次方"),
			("x^{2}y", "x 的平方 y"),
			("(a+b)^{2}=", "(a+b) 的平方="),
			("10^{－3}公尺", "10 的負 3 次方 公尺"),
			("x^{n+1}", "x 的 n 加 1 次方"),
			("面積12cm^{2}，體積5 cm^{3}", "面積12平方公分，體積5 立方公分"),
			("CO_{2}和H_{2}O", "C O 2 和H 2 O"),
			("(A)H_{2}SO_{4}", "(A)H 2 S O 4"),
			("Ca(OH)_{2}", "Ca (O H) 2"),
			("氧氣(O_{2})", "氧氣(O 2)"),
			("2H_{2}+O_{2}", "2H 2+O 2"),
			("a_{1}，L_{甲}", "a 下標 1，L 下標 甲"),
			("P_{1}V_{1}=P_{2}V_{2}", "P 下標 1 V 下標 1=P 下標 2 V 下標 2"),
			("a_{1}^{2}", "a 下標 1 的平方"),
			("SO_{4}^{2-}", "S O 4 上標 2 負"),
			("Na^{+}", "Na 上標 正"),
			("30^{o}C", "30度 C"),
			("見附註^{1}", "見附註 上標 1"),
			("the word^{1}", "the word 上標 1"),
			("sin^{2}θ", "sin 的平方 θ"),
			("^{14}C", "上標 14 C"),
			("AB^{2}", "AB 的平方"),
			("3^{□}=", "3 的 □ 次方="),
			("C_{6}H_{12}O_{6}2C_{2}H_{5}OH", "C 6 H 1 2 O 6 2C 2 H 5 O H".replace("1 2", "12")),
		):
			self.assertEqual(say(t).strip(), want, t)
		self.assertIsNone(say("22×32"))

	def test_spans_and_where(self):
		text, marks = parse("2^{2}×3")
		said, spans, where = s.rewrite(text, marks)
		self.assertEqual(said[spans[0][0]:spans[0][1]], " 的平方")
		self.assertEqual(spans[0][2], (("2", 1),))
		self.assertEqual(len(where), len(said))
		self.assertEqual([s.offset(where, i) for i in range(4)], [0, 1, 5, 6])

	def test_math_before(self):
		text = "根號 2 ^"
		got = s.rewrite("根號 2 2是", [0, 0, 0, 0, 0, 1, 0], [(0, 4, "<m/>")])
		self.assertEqual(got[0], "根號 2 的平方 是")
		self.assertEqual(got[1][0], (0, 4, "<m/>"))
		self.assertTrue(text)


class Align(unittest.TestCase):
	def test_xml(self):
		x = ('<w:document xmlns:w="%s"><w:r><w:t>2</w:t></w:r><w:r><w:rPr><w:vertAlign w:val="superscript"/></w:rPr><w:t>2</w:t></w:r>'
			'<w:r><w:t>×3</w:t></w:r></w:document>') % s._W.strip("{}")
		got = s.levels(x)
		self.assertEqual(got, [("2", 0), ("2", 1), ("×", 0), ("3", 0)])
		self.assertEqual(s.align("(1) 22×3", got), [0, 0, 0, 0, 0, 1, 0, 0])  # 題號只有 UIA 有
		self.assertEqual(s.align("22×3", got), [0, 1, 0, 0])


if __name__ == "__main__":
	unittest.main()
