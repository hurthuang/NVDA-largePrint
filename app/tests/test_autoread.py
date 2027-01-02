# 自動朗讀的規則：python tests/test_autoread.py

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import autoread  # noqa: E402
from autoread import AutoRead, resumeAt, shortTitle  # noqa: E402


def drain(a, until, start=0.0):
	out, t = [], start
	while t <= until:
		got = a.due(t)
		if got:
			out.append(got[1])
		t += 0.02
	return out


class Mouse(unittest.TestCase):
	def test_dwell_and_repeat(self):
		a = AutoRead(0.5)
		a.mouse("第一行", (0, 0), 0.0)
		self.assertIsNone(a.due(0.4))
		self.assertEqual(a.due(0.52), ("mouse", "第一行"))
		a.mouseMoved()
		a.mouse("第一行", (0, 0), 1.0)  # 同一行裡移動
		self.assertEqual(drain(a, 3, 1), [])
		a.mouse("第一行", (0, 90), 3.0)  # 別的地方一樣的字
		self.assertEqual(drain(a, 4, 3), ["第一行"])

	def test_moving_on(self):
		a = AutoRead(0.5)
		a.mouse("一", (0, 0), 0.0)
		a.mouseMoved()
		a.mouse("二", (0, 30), 0.3)
		self.assertEqual(drain(a, 2), ["二"])
		a.blank()
		a.mouse("二", (0, 30), 3.0)  # 離開過再回來
		self.assertEqual(drain(a, 4, 3), ["二"])

	def test_interrupted_before_read(self):
		"""還沒念就動了，回到同一行還是要念。"""
		a = AutoRead(0.5)
		a.mouse("一", (0, 0), 0.0)
		a.mouseMoved()
		a.mouse("一", (0, 0), 0.4)
		self.assertEqual(drain(a, 2), ["一"])


class Keyboard(unittest.TestCase):
	def test_focus(self):
		a = AutoRead()
		a.focus(1, "確定", 0.0)
		a.focus(2, "取消", 0.1)  # 按得快：只念最後的
		self.assertEqual(drain(a, 1), ["取消"])
		a.focus(2, "取消", 1.0)
		a.focus(3, "自己更新", 1.1, active=False)
		self.assertEqual(drain(a, 2, 1), [])

	def test_click_not_repeated(self):
		a = AutoRead()
		a.mouse("確定", (0, 0), 0.0)
		self.assertEqual(drain(a, 1), ["確定"])
		a.focus(1, "確定", 1.0)
		self.assertEqual(drain(a, 2, 1), [])
		a.focus(2, "檔名", 2.0)
		self.assertEqual(drain(a, 3, 2), ["檔名"])

	def test_rows(self):
		a = AutoRead()
		a.row(1, "今天天氣很好", 100, 0.0)  # 用滑鼠點進來：滑鼠會念
		self.assertEqual(drain(a, 1), [])
		a.row(1, "我們去公園玩", 130, 1.0, navAt=0.95)
		self.assertEqual(drain(a, 2, 1), ["我們去公園玩"])
		a.row(1, "我們去公園玩", 130, 2.0, navAt=1.95)  # 左右鍵
		a.row(1, "我們去公園玩球", 130, 2.1, navAt=1.95)  # 接著打字
		self.assertEqual(drain(a, 3, 2), [])
		a.row(1, "下一行捲上來", 130, 3.0, navAt=2.95)  # 捲動：高度沒變
		self.assertEqual(drain(a, 4, 3), ["下一行捲上來"])
		a.row(1, "", 160, 4.0, navAt=3.95)
		a.row(1, "", 160, 4.05, navAt=3.95)
		self.assertEqual(drain(a, 5, 4), ["空白行"])
		a.row(1, "打字換到新的一行", 190, 6.0, navAt=3.95)
		self.assertEqual(drain(a, 7, 6), [])

	def test_typing_cancels(self):
		a = AutoRead()
		a.row(1, "第一行的字", 100, 0.0)
		a.row(1, "第二行的字喔", 130, 1.0, navAt=0.95)
		a.row(1, "第二行的字喔我", 130, 1.1, navAt=0.95)
		self.assertEqual(drain(a, 2, 1), [])

	def test_enter_field(self):
		a = AutoRead()
		a.row(1, "內容", 100, 1.0, navAt=0.9, name="搜尋")
		self.assertEqual(drain(a, 2, 1), ["搜尋 內容"])

	def test_window(self):
		a = AutoRead()
		a.window("信件.docx - Word", 0.0)
		a.row(1, "親愛的", 100, 0.1)
		self.assertEqual(drain(a, 1), ["信件.docx - Word。親愛的"])
		a.window("小算盤", 2.0)
		self.assertEqual(drain(a, 3, 2), ["小算盤"])
		a.window("設定", 4.0)
		a.focus(5, "首頁", 4.2, active=False)
		self.assertEqual(drain(a, 5, 4), ["設定。首頁"])

	def test_switcher(self):
		a = AutoRead()
		out = []
		for i, name in enumerate(("LINE", "信件", "小算盤")):
			a.switcher(i, name, i * 0.3)
			out.append(a.due(i * 0.3)[1])
		self.assertEqual(out, ["LINE", "信件", "小算盤"])
		a.window("小算盤", 1.0)  # 念過名稱：等它念完，只接著念焦點的項目
		a.focus(1, "等於", 1.1)
		self.assertIsNone(a.due(2.0, speaking=True))
		self.assertEqual(a.due(2.1), ("key", "等於"))
		a.switcher(9, "信件", 3.0)
		a.due(3.0)
		a.switcher(9, "信件", 3.05)  # 重複的通知
		self.assertIsNone(a.due(3.06))
		a.window("信件", 3.1)
		a.focus(2, "檔案", 3.6, navAt=3.5)  # 換過去馬上按方向鍵：不等
		self.assertEqual(a.due(3.9, speaking=True), ("key", "檔案"))
		a.window("小算盤", 5.0)  # 沒看到切換的畫面：照樣念名稱
		self.assertEqual(drain(a, 6, 5), ["小算盤"])

	def test_last_wins(self):
		a = AutoRead(0.5)
		a.mouse("滑鼠", (0, 0), 0.0)
		a.focus(1, "按鈕", 0.2)
		self.assertEqual(drain(a, 2), ["按鈕"])
		a.focus(2, "選單", 3.0)
		a.mouse("滑鼠", (0, 0), 3.1)
		self.assertEqual(drain(a, 5, 3), ["滑鼠"])

	def test_ctrl(self):
		a = AutoRead(0.5)
		a.mouse("一", (0, 0), 0.0)
		a.cancel()
		self.assertEqual(drain(a, 2), [])


class Text(unittest.TestCase):
	def test_title(self):
		for t, want in (
			("天氣 - 個人 - Microsoft\u200b Edge", "天氣"),
			("天氣 和其他 3 個頁面 - 個人 - Microsoft\u200b Edge", "天氣"),
			("新聞 - 公視 - Microsoft Edge", "新聞 - 公視"),
			("Microsoft Edge", "Microsoft Edge"),
			("信件.docx - Word", "信件.docx - Word"),
		):
			self.assertEqual(shortTitle(t), want)

	def test_resume(self):
		t = "今天天氣很好，我們去公園。然後回家"
		self.assertEqual(t[resumeAt(t, 9):], "我們去公園。然後回家")
		self.assertEqual(resumeAt(t, 3), 0)
		self.assertEqual(resumeAt("", 5), 0)


class TestStartIn(unittest.TestCase):
	def test_same(self):
		self.assertEqual(autoread.startIn("甲乙丙", "甲乙丙", "", None), 0)

	def test_title(self):
		self.assertEqual(autoread.startIn("甲乙丙", "文件。甲乙丙", "", None), -3)

	def test_row(self):
		self.assertEqual(autoread.startIn("甲乙丙丁戊己", "丁戊己", "丁戊己", 4), 3)
		self.assertEqual(autoread.startIn("甲乙丙丁戊己", "作文 丁戊己", "丁戊己", 6), 0)

	def test_repeated_row(self):
		self.assertEqual(autoread.startIn("甲乙甲乙甲乙", "甲乙", "甲乙", 1), 0)
		self.assertEqual(autoread.startIn("甲乙甲乙甲乙丙", "甲乙", "甲乙", 3), 2)

	def test_other(self):
		self.assertIsNone(autoread.startIn("甲乙丙", "丁", "丁", 1))
		self.assertIsNone(autoread.startIn("甲乙丙", "好的按鈕", "", None))
		self.assertIsNone(autoread.startIn("", "好的", "", None))


class TestStopAt(unittest.TestCase):
	def test_clause(self):
		self.assertEqual(autoread.stopAt("甲乙，丙丁戊。己庚", 4), 3)
		self.assertEqual(autoread.stopAt("甲乙，丙丁戊。己庚", 1), 0)

	def test_finished(self):
		self.assertEqual(autoread.stopAt("甲乙，丙丁戊。", None), 3)
		self.assertEqual(autoread.stopAt("甲乙，丙丁戊。", 7), 3)

	def test_before_start(self):
		self.assertEqual(autoread.stopAt("甲乙", -5), 0)
		self.assertEqual(autoread.stopAt("", None), 0)


class TestRawIndex(unittest.TestCase):
	def test_plain(self):
		self.assertEqual(autoread.rawIndex("甲乙丙", "甲乙丙", 2), 2)

	def test_leading_space_and_object(self):
		self.assertEqual(autoread.rawIndex("\u3000\u3000\ufffc甲乙\u200b丙\r", "甲乙丙", 2), 6)

	def test_start_skips_indent(self):
		self.assertEqual(autoread.rawIndex("\u3000甲乙", "甲乙", 0), 1)

	def test_end(self):
		self.assertEqual(autoread.rawIndex("甲乙\r", "甲乙", 2), 2)

	def test_different_text(self):
		self.assertIsNone(autoread.rawIndex("甲乙丙丁", "甲乙", 1))


class StopInMath(unittest.TestCase):
	def test_comma_inside_math(self):
		class Line(str):
			spans = [(4, 13, "<m/>")]
		t = Line("甲，若 根號 17，減 2 大於 1")
		self.assertEqual(t[4:13], "根號 17，減 2")
		self.assertEqual(autoread.stopAt(t, 12), 2)  # 算式裡的逗號不算，退到「若」
		self.assertEqual(autoread.stopAt(t, 16), 2)


if __name__ == "__main__":
	unittest.main()
