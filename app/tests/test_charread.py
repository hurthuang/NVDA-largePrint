# 念游標所在的字：念什麼、什麼時候念。
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from charread import CharRead, charAt  # noqa: E402

LEFT, RIGHT, DOWN = 0x25, 0x27, 0x28


class TestCharAt(unittest.TestCase):
	def test_names(self):
		self.assertEqual([charAt("甲，a 1", i) for i in range(5)], ["甲", "逗號", "a", "空白", "1"])

	def test_ends(self):
		self.assertEqual(charAt("甲乙", 2), "行尾")
		self.assertEqual(charAt("甲乙\r", 2), "行尾")
		self.assertEqual(charAt("\r", 0), "空白行")
		self.assertEqual(charAt("甲\v\v乙", 2), "空白行")
		self.assertEqual(charAt("", 0), "空白行")

	def test_hidden(self):
		self.assertEqual(charAt("甲\u200b乙", 1), "乙")
		self.assertEqual(charAt("\ufffc", 0), "物件")

	def test_word(self):
		self.assertEqual(charAt("說 hello world", 2, ""), "hello")
		self.assertEqual(charAt("今天天氣很好", 2, "天氣"), "天氣")
		self.assertEqual(charAt("今天，天氣", 2, "，"), "逗號")


class TestWhen(unittest.TestCase):
	def setUp(self):
		self.r = CharRead()
		self.r.caret((1, "甲乙丙", 0), "甲乙丙", 0, 0)

	def move(self, off, now, text="甲乙丙", **k):
		self.r.caret((1, text, off), text, off, now, **k)

	def test_arrow(self):
		self.r.pressed(1, [RIGHT], False, False)
		self.move(1, 1.05)
		self.assertIsNone(self.r.due(1.1))
		self.assertEqual(self.r.due(1.2), "乙")
		self.assertIsNone(self.r.due(1.3))

	def test_held(self):
		for i, t in ((1, 1.0), (2, 1.06)):
			self.r.pressed(t, [RIGHT], False, False)
			self.move(i, t)
			self.assertIsNone(self.r.due(t + 0.05))
		self.assertEqual(self.r.due(1.2), "丙")

	def test_not_a_key(self):
		self.move(2, 5)
		self.assertIsNone(self.r.due(6))

	def test_selecting(self):
		self.r.pressed(1, [RIGHT], False, True)
		self.move(1, 1.05)
		self.assertIsNone(self.r.due(2))

	def test_collapse_selection(self):
		self.r.pressed(1, [RIGHT], False, True)
		self.move(1, 1.05)
		self.r.pressed(2, [RIGHT], False, False)
		self.move(1, 2.05)
		self.assertEqual(self.r.due(3), "乙")

	def test_end_of_wrapped_line(self):
		self.r.pressed(1, [0x23], False, False)
		self.move(2, 1.05)
		self.assertEqual(self.r.due(2), "行尾")
		self.r.pressed(3, [0x23], False, False)
		self.move(0, 3.05, "\r")
		self.assertEqual(self.r.due(4), "空白行")

	def test_typed_after_arrow(self):
		self.r.pressed(1, [RIGHT], False, False)
		self.move(1, 1.05)
		self.move(2, 1.1, "甲丁乙丙")
		self.assertIsNone(self.r.due(2))

	def test_down_to_similar_line(self):
		self.r.pressed(1, [DOWN], False, False)
		self.move(0, 1.05, "丁乙丙")
		self.assertEqual(self.r.due(2), "丁")

	def test_math_once(self):
		self.r.pressed(1, [RIGHT], False, False)
		self.move(1, 1.05, math="<m/>", speech="二分之一")
		self.assertEqual(self.r.due(1.2), "二分之一")
		self.r.pressed(1.3, [RIGHT], False, False)
		self.move(2, 1.35, math="<m/>", speech="二分之一")
		self.assertIsNone(self.r.due(2))


if __name__ == "__main__":
	unittest.main()
