# 文字夾數學式：位置對照、斷行量寬、分頁。
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "globalPlugins", "largePrint"))
from core import mathtext  # noqa: E402
from core.text import locateCaret, wrapText  # noqa: E402


class Pic:
	def __init__(self, w, h, depth):
		self.w, self.h, self.depth = w, h, depth

	def GetWidth(self):
		return self.w

	def GetHeight(self):
		return self.h


class DC:
	def GetTextExtent(self, s):
		return 10 * len(s), 20


def line(*parts):
	"""字串是一般的字，("念法", "MathML") 是數學式"""
	text, spans = "", []
	for p in parts:
		if isinstance(p, tuple):
			spans.append((len(text), len(text) + len(p[0]), p[1]))
			p = p[0]
		text += p
	return mathtext.make(text, spans)


class TestMake(unittest.TestCase):
	def test_kinds(self):
		self.assertIs(type(line("沒有")), str)
		self.assertIsInstance(line(" ", ("2 分之 1", "m"), " "), mathtext.MathText)
		self.assertIsInstance(line("求", ("x", "m")), mathtext.MathLine)
		self.assertIsInstance(line(("x", "m"), ("y", "n")), mathtext.MathLine)

	def test_insert(self):
		t = mathtext.insert(line("求", ("x", "m"), "值"), 2, "ㄅ")
		self.assertEqual((str(t), t.spans), ("求xㄅ值", [(1, 2, "m")]))
		t = mathtext.insert(line("求", ("x", "m"), "值"), 0, "ㄅ")
		self.assertEqual(t.spans, [(2, 3, "m")])
		self.assertIs(type(mathtext.insert(line("求", ("xy", "m")), 2, "ㄅ")), str)


class TestFlow(unittest.TestCase):
	def test_spaces(self):
		# 中文旁邊念法用的空格拿掉，英文旁邊留著
		f = mathtext.Flow(line("已知 ", ("一半", "m"), " ，if ", ("x", "n"), " is"), [Pic(50, 40, 10)] * 2)
		a, b = f.pics
		self.assertEqual(f.disp, f"已知{a}，if {b} is")

	def test_positions(self):
		t = line("已知 ", ("2 分之 1", "m"), " 求")
		f = mathtext.Flow(t, [Pic(50, 40, 10)])
		self.assertEqual([f.toDisp(i) for i in (0, 1)], [0, 1])
		self.assertEqual({f.toDisp(i) for i in range(3, 9)}, {2})  # 在數學式裡
		self.assertEqual(f.toDisp(t.index("求")), 3)
		self.assertEqual(f.toDisp(len(t)), 4)

	def test_cannot_draw(self):
		f = mathtext.Flow(line("求 ", ("x", "m"), " 和 ", ("y", "n")), [None, Pic(50, 40, 10)])
		self.assertEqual(len(f.pics), 1)
		self.assertTrue(f.disp.startswith("求 x 和"))

	def test_wrap(self):
		t = line("一二三", ("x", "m"), "四五")
		f = mathtext.Flow(t, [Pic(50, 40, 10)])
		lines = wrapText(mathtext.Measure(DC(), f.pics), f.disp, 60)
		self.assertEqual([len(s) for s in lines], [3, 2, 1])
		self.assertEqual(locateCaret(f.disp, lines, f.toDisp(3)), (1, 0))


class TestSpoken(unittest.TestCase):
	"""翻頁時念的字：每個數學式都要念到，不能念到畫圖用的代號。"""

	def test_all_pages(self):
		t = line("已知", (" 大寫 p 大寫 a 向量 ", "<a/>"), "= (4, 3)，", ("大寫 q", "<b/>"), "\u3000在", ("線段 大寫 a", "<c/>"), "上且 2", ("線段 大寫 b", "<d/>"))
		flow = mathtext.Flow(t, [Pic(30, 20, 4), Pic(30, 20, 4), None, Pic(30, 20, 4)])
		lines = wrapText(mathtext.Measure(DC(), flow.pics), flow.disp, 70)
		self.assertGreater(len(lines), 3)
		said = "".join(flow.spoken(s) for s in lines)
		self.assertEqual("".join(said.split()), "".join(t.split()))
		self.assertFalse([ch for ch in said if ord(ch) >= 0xF0000])
		self.assertIn("2 線段 大寫 b", said)


class TestHeights(unittest.TestCase):
	def test_metrics(self):
		ch = chr(0xF0000)
		self.assertEqual(mathtext.lineMetrics("字", {}, 20, 4, 24), (24, 0))
		self.assertEqual(mathtext.lineMetrics("字" + ch, {ch: Pic(9, 50, 20)}, 20, 4, 24), (54, 14))

	def test_pages(self):
		self.assertEqual(mathtext.paginate([10, 10, 30, 10, 99, 10], 40), [0, 2, 4, 5])
		self.assertEqual(mathtext.paginate([], 40), [0])


class Scripts(unittest.TestCase):
	def test_script(self):
		t = mathtext.make("2 的平方×3", [(1, 5, (("2", 1),))])
		self.assertIsInstance(t, mathtext.MathLine)
		f = mathtext.Flow(t, ["pic"])
		self.assertEqual(f.disp, "2" + chr(0xF0000) + "×3")
		self.assertEqual(f.spoken(f.disp).split(), ["2", "的平方", "×3"])
		self.assertIsInstance(mathtext.make("平方公分", [(0, 4, (("cm", 0), ("2", 1)))]), mathtext.MathLine)


if __name__ == "__main__":
	unittest.main()
