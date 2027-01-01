"""數學式畫圖：等太久先顯示文字、畫太久過一下再試（不真的開 WebView2）。"""
import os
import sys
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "globalPlugins", "largePrint"))
import wx  # noqa: E402
from core import mathdraw as M  # noqa: E402

app = wx.App(False)


class Waiting(unittest.TestCase):
	def setUp(self):
		self.p = M.Painter(lambda: None, "")
		self.p._open = lambda: None

	def tearDown(self):
		self.p.close()

	def ask(self):
		return self.p.pictures(["<a/>", "<b/>"], 100, "#fff", 900, 500)

	def test_late_shows_text(self):
		self.assertIs(self.ask(), M.WAIT)
		self.assertIs(self.ask(), M.WAIT)
		self.p._since -= 2
		self.assertEqual(self.ask(), [None, None])
		self.p._done("圖")
		self.assertIn("圖", self.ask())

	def test_timeout_tries_again(self):
		self.ask()
		self.p._fail("timeout")
		self.assertEqual(self.ask(), [None, None])
		self.assertFalse(self.p._broken)
		self.p._rest = 0
		self.assertIs(self.ask(), M.WAIT)
		self.p._fail("timeout")
		self.p._rest = 0
		self.p._fail("timeout")
		self.assertTrue(self.p._broken)


if __name__ == "__main__":
	unittest.main()
