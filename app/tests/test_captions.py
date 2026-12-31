# YouTube 字幕的規則：python tests/test_captions.py

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from captions import Caption, group, joinLines, pick  # noqa: E402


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

	def test_following(self):
		self.assertIs(pick([self.high, self.low], 1100, 820, True), self.low)
		self.assertIsNone(pick([self.high], 500, 910, True))
		self.assertIsNone(pick([], 500, 910, True))


if __name__ == "__main__":
	unittest.main()
