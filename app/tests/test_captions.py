# YouTube、Netflix 字幕的規則：python tests/test_captions.py

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from captions import Caption, Speaker, group, joinLines, pick  # noqa: E402


class Words(unittest.TestCase):
	def test_auto_captions(self):
		"""自動字幕：一個詞一個元件，同一個高度接成一行。"""
		lines, rects = group([
			("I'm", 300, 640, 340, 671), (" going", 340, 640, 400, 671),
			("to", 300, 670, 320, 701), (" run", 320, 671, 370, 701)])
		self.assertEqual(lines, ["I'm going", "to run"])
		self.assertEqual(rects, [(300, 640, 100, 31), (300, 670, 70, 31)])

	def test_empty(self):
		self.assertEqual(group([]), ([], []))
		self.assertEqual(group([(" ", 1, 1, 9, 9), ("字", 5, 5, 5, 9)]), ([], []))

	def test_join(self):
		self.assertEqual(joinLines(["today we", "go home"]), "today we go home")
		self.assertEqual(joinLines(["今天我們", "去學校"]), "今天我們　去學校")
		self.assertEqual(joinLines(["使用 AI", "做菜"]), "使用 AI 做菜")
		self.assertEqual(joinLines(["- 你好", "- 早安"]), "- 你好\n- 早安")


class Pick(unittest.TestCase):
	low = Caption(["下"], [(400, 900, 300, 40)])
	high = Caption(["上"], [(100, 280, 200, 30)])

	def test_point(self):
		caps = [self.high, self.low]
		self.assertIs(pick(caps, 500, 910), self.low)
		self.assertIs(pick(caps, 150, 290), self.high)
		self.assertIsNone(pick(caps, 500, 600))
		self.assertIsNone(pick(caps, 1100, 910))  # 同一個高度，但離字幕很遠

	def test_controls_hide(self):
		"""指到字幕時控制列把字幕往上推；收起來後單行字幕落到底部，還是同一塊。"""
		self.assertTrue(pick([Caption(["單行"], [(260, 476, 250, 21)])], 385, 374, True))

	def test_following(self):
		self.assertIs(pick([self.high, self.low], 1100, 820, True), self.low)
		self.assertIsNone(pick([self.high], 500, 910, True))
		self.assertIsNone(pick([], 500, 910, True))


class Speak(unittest.TestCase):
	cap = Caption(["字"], [(0, 0, 10, 10)])
	auto = Caption(["字"], [(0, 0, 10, 10)], True)

	def setUp(self):
		self.s = Speaker()

	def test_each_once(self):
		self.s.show(self.cap, "一")
		self.assertEqual(self.s.due(False), "一")
		self.s.show(self.cap, "一")
		self.assertEqual(self.s.due(False), "")

	def test_newest_only(self):
		"""來不及念：手上這句念完，直接念最新的。"""
		for t in "一二三":
			self.s.show(self.cap, t)
			self.assertEqual(self.s.due(True), "")
		self.assertEqual(self.s.due(False), "三")
		self.assertEqual(self.s.due(False), "")

	def test_blank(self):
		"""還沒念的句子，字幕先不見了也要念；隔一下又出現同樣的字是另一句。"""
		self.s.show(self.cap, "好")
		self.s.blank(1.0)
		self.s.blank(2.0)
		self.assertEqual(self.s.due(False), "好")
		self.s.show(self.cap, "好")
		self.s.blank(3.0)
		self.s.blank(3.2)
		self.s.show(self.cap, "好")
		self.assertEqual(self.s.due(False), "")
		self.s.blank(4.0)
		self.s.blank(4.7)
		self.s.show(self.cap, "好")
		self.assertEqual(self.s.due(False), "好")

	def test_mute(self):
		"""按 Ctrl 之後不念；滑鼠移開再回來才念。"""
		self.s.show(self.cap, "一")
		self.s.mute()
		self.s.show(self.cap, "二")
		self.assertEqual(self.s.due(False), "")
		self.s.gone()
		self.s.show(self.cap, "二")
		self.assertEqual(self.s.due(False), "二")

	def test_auto_generated(self):
		self.s.show(self.auto, "一")
		self.assertEqual(self.s.due(False), "")


if __name__ == "__main__":
	unittest.main()
