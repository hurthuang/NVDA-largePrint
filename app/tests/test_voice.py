# 中英文分開用不同語音：python tests/test_voice.py

import os
import re
import sys
import unittest
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(1, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "globalPlugins", "largePrint"))
from mathspeech import MathLine, MathText, withMath  # noqa: E402
from language import mask  # noqa: E402
import voice  # noqa: E402
from voice import mixed, parts, sayable  # noqa: E402


def english(text):
	xml, where = mixed(text, "Zira")
	if xml is None:
		return []
	root = ET.fromstring("<x>" + xml + "</x>")
	assert "".join(root.itertext()) == text
	assert len(where) == len(xml) and where == sorted(where)
	for m in re.finditer("[\u4e00-\u9fff]", xml):
		assert text[where[m.start()]] == m.group(0)
	return ["".join(v.itertext()) for v in root]


class Sayable(unittest.TestCase):
	def test_symbols(self):
		for text, said in (
			("(A) (−12,10)　選", "(A) (負12,10)　選"),
			("△ABC中，∠CAB = θ", "三角形ABC中，角CAB = theta"),
			("− 2 ≤ α ≤ 2，求", "負 2 小於或等於 alpha 小於或等於 2，求"),
			("2πr 是圓周", "2 pi r 是圓周"),
			("x−2", "x減2"),
		):
			out, where = sayable(text)
			self.assertEqual(out, said)
			self.assertEqual(len(where), len(out))
			self.assertEqual(where, sorted(where))
			self.assertEqual(text[where[-1]], text[-1])
			for c, i in zip(out, where):
				self.assertTrue(text[i] == c or not text[i].isascii())

	def test_unchanged(self):
		for text in ("△ 注意事項", "→ 下一步", "The value − is small", "Καλημέρα 希臘文", ""):
			self.assertEqual(sayable(text), (text, None))


class Math(unittest.TestCase):
	TEXT = "若 x 分之 y = 2，選 A box"
	SPANS = [(2, 8, "<math/>")]

	def test_math_is_not_english(self):
		t = withMath(self.TEXT, self.SPANS)
		self.assertIsInstance(t, MathLine)
		masked = mask(str(t), [(a, b) for a, b, _m in t.spans])
		self.assertEqual(len(masked), len(t))
		self.assertEqual([str(t)[a:b] for en, a, b in parts(str(t), masked) if en], ["A box"])
		self.assertIn("x 分之 y", mixed(str(t), "Zira", masked)[0])

	def test_slice_keeps_math(self):
		t = withMath(self.TEXT, self.SPANS)
		self.assertEqual(t[2:].spans, [(0, 6, "<math/>")])
		self.assertEqual(type(t[4:]), str)
		self.assertIsInstance(withMath("x 分之 y", [(0, 6, "<math/>")]), MathText)


class Capitals(unittest.TestCase):
	def at(self, text, maths=()):
		return [str(text)[a:b] for a, b in voice.capitalSpans(text, maths)]

	def test_where(self):
		self.assertEqual(self.at(MathText("三角形，A B C", "<math/>")), ["A", "B", "C"])
		self.assertEqual(self.at(MathText("角 大寫 a 等於 a", "<math/>")), ["a"])
		self.assertEqual(self.at(MathText("N a，C l", "<math/>")), ["N", "C"])
		self.assertEqual(self.at("A"), ["A"])
		self.assertEqual(self.at("a"), [])
		self.assertEqual(self.at("Apple 和 AB"), [])  # 文章不變調
		self.assertEqual(self.at("AB 是 A B 長", [(5, 8)]), ["A", "B"])

	def test_xml(self):
		xml, where = voice.mixed("角 A＜b", None, None, [(2, 3)])
		self.assertEqual(xml, '角 <pitch absmiddle="10">A</pitch>＜b')
		self.assertEqual(len(xml), len(where))
		self.assertEqual(where[xml.index("A<")], 2)
		self.assertEqual(where[-1], 4)
		self.assertEqual(voice.mixed("沒有", None, None, []), (None, None))


class Mixed(unittest.TestCase):
	def test_split(self):
		self.assertEqual(english("我們去公園，3 點見"), [])
		self.assertEqual(english("15"), [])
		self.assertEqual(english("a"), ["a"])
		self.assertEqual(english("I am 15."), ["I am 15."])
		self.assertEqual(english("Room 101"), ["Room 101"])
		self.assertEqual(english("(A) 15000"), ["A"])
		self.assertEqual(english("(A) 3 (B) 15"), ["A", "B"])
		self.assertEqual(english("MP3"), ["MP3"])
		self.assertEqual(english("答案是 (A) 3 (B) 15 (C) A4"), ["A", "B", "C", "A4"])
		self.assertEqual(english("我有 my cat & dog 很好"), ["my cat & dog"])
		self.assertEqual(english("打開 Windows 11 的 Word，再存成 MP3。"), ["Windows", "Word", "MP3"])
		self.assertEqual(english("他說 I don't know. OK? 然後 <b> 走"), ["I don't know. OK", "b"])

	def test_times_is_not_english(self):
		# × ÷ 在 À～ɏ 這段字母的中間：當成英文的話會念 times
		for text in ("(A)\t2 的 3 次方×3 的 3 次方", "(A) 2×3", "a×b", "6÷3", "長×寬"):
			for en, a, b in parts(text):
				if en:
					self.assertNotRegex(text[a:b].strip(), "^[×÷]|[×÷]$")
			xml, _where = mixed(text, "Zira")
			if xml:
				self.assertFalse(re.search("<voice[^>]*>[^<]*[×÷]", xml), xml)

	def test_parts(self):
		for text in ("打開 Windows 11 的 Word，再存成 MP3。", "I am 15.", "我們去公園", "Word", "「OK」", "", "，。"):
			got = parts(text)
			self.assertEqual("".join(text[a:b] for _e, a, b in got), text)
		self.assertEqual([(e, "打開 Word。"[a:b]) for e, a, b in parts("打開 Word。")], [(False, "打開 "), (True, "Word。")])


if __name__ == "__main__":
	unittest.main()
