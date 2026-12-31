# 組字放大的判斷：沒有組字小視窗的程式，用系統游標的位置猜是不是在組字。
import os
import sys
import time
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import largeprint_app as app  # noqa: E402


class TestCaretComposition(unittest.TestCase):
	def run_(self, process, *carets):
		"""系統游標依序在這些位置、讀到的那一行都沒變；回傳每次猜到的範圍。"""
		me = types.SimpleNamespace(_caretKey="line", _compBase=None, _caretComp=None,
			_sysCaretAt=(0, 0, 0.0), _caretResAt=time.monotonic() + 1000, _textHeight=lambda *a: 20)
		got = []
		with mock.patch.object(app.grab, "windowProcess", lambda h: process), \
				mock.patch.object(app.magnifier, "imeChinese", lambda h: True):
			for x, y in carets:
				with mock.patch.object(app.magnifier, "systemCaret", lambda: (1, x, y, 1, 20)):
					me._caretComp = app.Controller._caretComposition(me)
				got.append(me._caretComp)
		return got

	def test_line_composing(self):
		self.assertEqual(self.run_("line.exe", (100, 500), (140, 500)), [None, (100, 500, 40, 20)])

	def test_line_wrapped(self):
		self.assertEqual(self.run_("line.exe", (400, 500), (120, 520)), [None, (40, 520, 80, 20)])

	def test_scrolled(self):
		self.assertEqual(self.run_("line.exe", (100, 500), (100, 300), (100, 300)), [None] * 3)

	def test_composing_after_scroll(self):
		self.assertEqual(self.run_("line.exe", (100, 500), (100, 300), (140, 300))[-1], (100, 300, 40, 20))

	def test_word_never(self):
		self.assertEqual(self.run_("winword.exe", (100, 500), (140, 300), (180, 300)), [None] * 3)


if __name__ == "__main__":
	unittest.main()
