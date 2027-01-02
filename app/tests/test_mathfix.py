# MathCAT 念錯的地方有沒有改對（要先有 app\math，見 getmath.py）：.venv\Scripts\python.exe tests\test_mathfix.py

import os
import re
import sys
import unittest

APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [APP, os.path.join(APP, "..", "globalPlugins", "largePrint")]
import mathspeech  # noqa: E402

mathspeech.capitals = "auto"  # 大部分的例子是照「自動」寫的

E = {"<": "&lt;", ">": "&gt;"}


def ml(s):
	"""c>d 這種寫法 → MathML。整個單字（cm、sin）用 {cm}，標籤照寫。"""
	out = []
	for t in re.findall(r"<[^>\s][^>]*>(?:[^<]*</(?:mo|mi|mn|mtext)>)?|\{[a-zA-Z]{2,}\}|\d+(?:\.\d+)?\.?|\S", s):
		if len(t) > 1 and t[0] == "<":
			out.append(t)
		elif t[0] == "{" and len(t) > 1:
			out.append("<mi>%s</mi>" % t[1:-1])
		else:
			k = "mn" if t[0].isdigit() else "mi" if t.isalpha() else "mo"
			out.append("<%s>%s</%s>" % (k, E.get(t, t), k))
	return '<math xmlns="http://www.w3.org/1998/Math/MathML">' + "".join(out) + "</math>"


FENCE = '<mfenced open="%s" close="%s"><mrow>%s</mrow></mfenced>'
SAID = [
	# 字母不是羅馬數字
	("c > d", "c 大於 d"), ("x + m", "x 加 m"), ("x = c", "x 等於 c"), ("C > D", "大寫 c 大於 大寫 d"), ("x + 1", "x 加 1"), ("{IV} + {II}", "4 加 2"),
	# 絕對值、整除、集合、機率
	("∣ a - b ∣", "絕對值開始 a 減 b 絕對值結束"), ("| a |", "a 的 絕對值"), ("｜ - 3 ｜ = 3", "負 3 的 絕對值，等於 3"), ("a ∣ b", "a 整除 b"),
	("5 + ∣ a ∣", "5 加 a 的 絕對值"), ("{ x ∣ x > 0 }", "集合 x 滿足 x 大於 0"), ("P ( A ∣ B )", "大寫 p，左小括，大寫 a 給定 大寫 b，右小括"),
	("| | a | - b |", "絕對值開始 a 的 絕對值 減 b，絕對值結束"), ("| a | | b |", "a 的 絕對值 b 的 絕對值"), ("5 + | a - b |", "5 加，絕對值開始 a 減 b 絕對值結束"), ("<msub><mi>log</mi><mi>a</mi></msub> x", "以 a 為底 x 的對數"), ("<msubsup><mi>P</mi><mn>3</mn><mn>5</mn></msubsup>", "P 5 取 3"), ("| a | + | b |", "a 的 絕對值 加 b 的 絕對值"),
	("| a | - | b | = | c |", "a 的 絕對值 減 b 的 絕對值，等於 c 的 絕對值"),
	# 比
	("3 : 4 = x : 8", "3 比 4 等於 x 比 8"), ("a : b : c", "a 比 b 比 c"), ("3 ： 4", "3 比 4"), ("f : A → B", "f 冒號，大寫 a 右箭頭 大寫 b"),
	# 座標、最大公因數、區間
	("( a , b ) = 1", "左小括 a，b 右小括，等於 1"), ("x ∈ ( a , b )", "x 屬於 開區間 a 逗號 b"), ("[ 2 , 3 ] = 6", "左中括 2，3 右中括，等於 6"),
	("A ( 3 , 4 )", "大寫 a，左小括 3，4 右小括"),
	# 百分比、正負、單位
	("15 % + 5 %", "15% 加 5%"), ("± 3", "正負 3"), ("a ± b", "a 加減 b"), ("5 {cm}", "5 公分"), ("5 {kg}", "5 公斤"), ("5 {km}", "5 公里"), ("5 {mL}", "5 毫升"),
	('5 <mi mathvariant="normal">m</mi>', "5 公尺"), ("5 <msup><mi>cm</mi><mn>2</mn></msup>", "5 平方公分"),
	# 離子、組合數、循環小數、幾何
	("<msup><mi>H</mi><mo>+</mo></msup>", "H 上標 正"), ("<msup><mi>x</mi><mn>2</mn></msup> + 1", "x 平方 加 1"),
	("<msubsup><mi>SO</mi><mn>4</mn><mrow><mn>2</mn><mo>-</mo></mrow></msubsup>", "S，O，下標 4 上標 2 負"),
	("<msubsup><mi>C</mi><mn>2</mn><mn>5</mn></msubsup>", "C 5 取 2"), ("<msubsup><mi>C</mi><mn>1</mn><mn>2</mn></msubsup>", "C 2 取 1"),
	("<mn>0.1</mn><mover><mn>6</mn><mo>¯</mo></mover>", "0.16，6 循環"), ("△ <mi>ABC</mi> ~ △ <mi>DEF</mi>", "三角形，A B C，相似於，三角形，D E F"),
	("⇒ x = 3", "推得 x 等於 3"), ("3 + □ = 5", "3 加 方框，等於 5"),
]
FENCED = [
	(FENCE % ("|", "|", FENCE % ("|", "|", "<mi>a</mi>") + "<mo>-</mo><mi>b</mi>"), "絕對值開始 a 的 絕對值 減 b，絕對值結束"),
	(FENCE % ("(", ")", "<mi>a</mi><mo>,</mo><mi>b</mi>") + "<mo>=</mo><mn>1</mn>", "左小括 a，b 右小括，等於 1"),
	("<mi>x</mi><mo>∈</mo>" + FENCE % ("(", ")", "<mi>a</mi><mo>,</mo><mi>b</mi>"), "x 屬於 開區間 a 逗號 b"),
	(FENCE % ("{", "}", "<mi>x</mi><mo>∣</mo><mi>x</mi><mo>&gt;</mo><mn>0</mn>"), "集合 x 滿足 x 大於 0"),
]
F2 = "<mrow><mo>%s</mo><mrow>%s</mrow><mo>%s</mo></mrow>"  # Word 轉出來的括號：裡面多包一層
WORD = [
	("<mover><mrow><mi>A</mi><mi>B</mi></mrow><mrow><mo>⇀</mo></mrow></mover>", "向量 A B"),
	("<mover><mrow><mi>A</mi><mi>B</mi></mrow><mrow><mo>→</mo></mrow></mover>", "射線 A B"),
	("<mover><mrow><mi>A</mi><mi>B</mi></mrow><mrow><mo>↔</mo></mrow></mover>", "直線 A B"),
	("<mover><mrow><mi>a</mi></mrow><mrow><mo>⇀</mo></mrow></mover>", "向量 a"),
	('<mover><mrow><mi>A</mi><mi>B</mi></mrow><mo>→</mo></mover>', '射線 A B'),
	('<mover><mrow><mi>A</mi><mi>B</mi></mrow><mo>⇀</mo></mover>', '向量 A B'),
	('<mover><mrow><mi>a</mi></mrow><mo>→</mo></mover>', '向量 a'),
	('<mi>a</mi><mo>±</mo><mi>b</mi>', 'a 加減 b'),
	('<mi>x</mi><mo>=</mo><mo>±</mo><mn>3</mn>', 'x 等於 正負 3'),
	('<mi>x</mi><mo>=</mo><mfrac><mrow><mo>-</mo><mi>b</mi><mo>±</mo><mn>3</mn></mrow><mn>2</mn></mfrac>', 'x 等於，分數 2 分之，負 b 加減 3 結束分數'),
	(F2 % ("(", "<mi>a</mi><mo>,</mo><mi>b</mi>", ")") + "<mo>=</mo><mn>1</mn>", "左小括 a，b 右小括，等於 1"),
	("<mi>x</mi><mo>∈</mo>" + F2 % ("(", "<mi>a</mi><mo>,</mo><mi>b</mi>", "]"), "x 屬於 開閉區間 a 逗號 b"),
	(F2 % ("{", "<mi>x</mi><mo>∣</mo><mi>x</mi><mo>&gt;</mo><mn>0</mn>", "}"), "集合 x 滿足 x 大於 0"),
	("<mn>5</mn><mo>+</mo>" + F2 % ("|", "<mi>a</mi><mo>-</mo><mi>b</mi>", "|"), "5 加，絕對值開始 a 減 b 絕對值結束"),
	("<mn>5</mn><mo>+</mo>" + F2 % ("|", "<mi>a</mi>", "|"), "5 加 a 的 絕對值"),
	("<mo>-</mo>" + F2 % ("|", "<mi>a</mi>", "|"), "負 絕對值開始 a 絕對值結束"),
	("<mover><mrow><mi>A</mi><mi>B</mi></mrow><mo>↔</mo></mover>", "直線 A B"),
	("<mn>30</mn><mo>°</mo><mn>15</mn><mo>′</mo><mn>20</mn><mo>″</mo>", "30 度，15 分 20 秒"),
	("<mrow><mo>{</mo><mtable><mtr><mtd><mi>x</mi><mo>=</mo><mn>1</mn></mtd></mtr><mtr><mtd><mi>y</mi><mo>=</mo><mn>2</mn></mtd></mtr></mtable></mrow>", "聯立 2 式，第 1 式，x 等於 1，第 2 式，y 等於 2"),
]
_sub = "<msub><mrow>%s</mrow><mn>%s</mn></msub>"
# 設定 mathCaps：(算式, 自動, 一律念, 一律不念)
CAPS = [
	("△ A B C", "三角形，A B C", "三角形，大寫 a 大寫 b 大寫 c", "三角形，A B C"), ("∠ A = a", "角 大寫 a 等於 a", "角 大寫 a 等於 a", "角 A 等於 a"),
	("A + B", "大寫 a 加 大寫 b", "大寫 a 加 大寫 b", "A 加 B"), ("A B c", "大寫 a 大寫 b，c", "大寫 a 大寫 b，c", "A B，c"),
	(_sub % ("<mi>C</mi><mi>a</mi><mi>C</mi><mi>O</mi>", 3), "C a，C，O，下標 3", "大寫 c a，大寫 c，大寫 o，下標 3", "C a，C，O，下標 3"),
	("N a C l", "N a，C l", "大寫 n a，大寫 c l", "N a，C l"), (_sub % ("<mi>C</mi><mi>a</mi><mi>C</mi><mi>l</mi>", 2), "C a，C l，下標 2", "大寫 c a，大寫 c l，下標 2", "C a，C l，下標 2"),
	("Δ A B C", "三角形，A B C", "三角形，大寫 a 大寫 b 大寫 c", "三角形，A B C"),
]
ENGLISH = [
	("c > d", "c is greater than d"), ("∣ a ∣", "the absolute value of eigh"), ("3 : 4", "3 is to 4"), ("15 % + 5 %", "15% plus 5%"),
]


class MathCat(unittest.TestCase):
	def test_chinese(self):
		for s, want in SAID + FENCED + WORD:
			with self.subTest(s):
				got = mathspeech.speech("<math>" + s + "</math>" if "<m" in s and (s, want) not in SAID else ml(s))
				self.assertEqual(got, want)

	def test_capitals(self):
		try:
			for s, *want in CAPS:
				for mode, said in zip(mathspeech.CAPITALS, want):
					with self.subTest(s, mode=mode):
						mathspeech.capitals = mode
						self.assertEqual(mathspeech.speech("<math>" + s + "</math>" if "<msub" in s else ml(s)), said)
			self.assertEqual(mathspeech.speech(ml("A + B"), "en"), "Eigh plus B")
		finally:
			mathspeech.capitals = "auto"

	def test_english(self):
		for s, want in ENGLISH:
			with self.subTest(s):
				got = mathspeech.speech(ml(s), "en")
				self.assertEqual(got, want)
				self.assertIsNone(re.search("[\u4e00-\u9fff]", got))
		self.assertEqual(mathspeech.speech(ml("c > d")), "c 大於 d")  # 換回中文

	def test_broken_is_kept(self):
		import mathfix
		self.assertEqual(mathfix.prepare("<math><mi>x</math>"), "<math><mi>x</math>")


if __name__ == "__main__":
	unittest.main()
