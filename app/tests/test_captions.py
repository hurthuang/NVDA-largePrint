# YouTube、Netflix 字幕的規則：python tests/test_captions.py

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import captions  # noqa: E402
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

	def test_first_point_near(self):
		"""剛指過去：滑鼠一動控制列就出現，字幕在上面一截；或控制列剛收起來，字幕落回下面。"""
		low = Caption(["單行"], [(882, 883, 156, 47)])
		self.assertIs(pick([low], 960, 960), low)
		self.assertIs(pick([low], 960, 800), low)
		self.assertIsNone(pick([low], 960, 700))

	def test_following(self):
		self.assertIs(pick([self.high, self.low], 1100, 820, True), self.low)
		self.assertIsNone(pick([self.high], 500, 910, True))
		self.assertIsNone(pick([], 500, 910, True))


class Rect:
	def __init__(self, *r):
		self.left, self.top, self.right, self.bottom = r


class Element:
	CurrentClassName = ""
	CurrentBoundingRectangle = CachedBoundingRectangle = Rect(0, 100, 1900, 1000)

	def __init__(self, kind):
		self.CurrentControlType = kind


class FakeUia:
	"""滑鼠下面的元件往上都找不到播放器（Netflix 控制列出現時）；播放器要從視窗找。"""
	RawViewWalker = RawViewCondition = None
	under = 50026

	def __init__(self):
		self.RawViewWalker = self
		self.player = Element(50026)

	def CreatePropertyConditionEx(self, *a):
		return a

	CreatePropertyCondition = CreatePropertyConditionEx

	def CreateCacheRequest(self):
		return self

	def AddProperty(self, p):
		pass

	def ElementFromPoint(self, p):
		return Element(self.under)

	def GetParentElement(self, el):
		return None

	def ElementFromHandle(self, h):
		return self

	def FindFirstBuildCache(self, *a):
		return self.player


class Follow(unittest.TestCase):
	BUTTON = 50000

	def setUp(self):
		class UIA:
			tagPOINT = staticmethod(lambda x, y: (x, y))
		self.uia = FakeUia()
		self.r = r = captions.Reader(self.uia, UIA)
		r._root = lambda x, y: 1
		self.cap = Caption(["字"], [(800, 883, 300, 47)])
		r._captions = lambda: [self.cap] if self.cap else []
		old = captions.user32.GetWindowTextW
		self.addCleanup(lambda: setattr(captions.user32, "GetWindowTextW", old))
		self.title = "Netflix - Brave"

		def text(h, buf, n):
			buf.value = self.title
		captions.user32.GetWindowTextW = text

	def test_player_from_window(self):
		self.assertEqual(self.r.at(950, 900), (True, self.cap, True))
		self.title = "LINE"
		self.assertEqual(self.r.at(950, 900), (False, None, False))

	def test_controls_cover(self):
		"""停下來時指到控制列的按鈕：等控制列收起來就看字幕。"""
		self.uia.under = self.BUTTON
		self.assertEqual(self.r.at(950, 900), (True, None, False))
		self.assertEqual(self.r.poll(950, 900), (True, None))
		self.uia.under = 50026
		self.assertEqual(self.r.poll(950, 900), (True, self.cap))

	def test_nudge(self):
		"""看到一半輕輕碰到滑鼠：繼續看。移到遠一點的按鈕：讀按鈕。"""
		self.r.at(950, 900)
		self.uia.under = self.BUTTON
		self.assertEqual(self.r.at(955, 905), (True, self.cap, True))
		self.assertEqual(self.r.at(1100, 905), (True, None, False))

	def test_lost_and_back(self):
		"""被音量、通知蓋住，收起來之後接著看。"""
		self.r.at(950, 900)
		self.r._root = lambda x, y: None
		self.assertEqual(self.r.poll(950, 900), (False, None))
		self.assertEqual(self.r.poll(950, 900), (False, None))
		self.r._root = lambda x, y: 1
		self.assertEqual(self.r.poll(950, 900), (True, self.cap))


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

	def test_translated(self):
		"""翻譯的自動字幕：新加的字照標點一小句一小句念，捲動、斷行改變不重念。"""
		s, said = self.s, []
		steps = [
			["錄製"], ["錄製，即"], ["錄製，即每秒 "], ["錄製，即每秒 30 幀的 ", "3K 解析度"],
			["錄製，即每秒 30 幀的 3K 解析度", "。 Ray-Ban "], ["。 Ray-Ban Meta ", "和Meta AI 眼鏡都"],
			["和Meta AI 眼鏡都配備了麥克風，即"]]
		for i, lines in enumerate(steps):
			s.show(Caption(lines, [], True, True), "".join(lines), i * 0.3)
			said.append(s.due(False, i * 0.3))
		self.assertEqual([t for t in said if t],
			["錄製，", "即每秒 30 幀的 3K 解析度。", "Ray-Ban Meta 和Meta AI 眼鏡都配備了麥克風，"])
		self.assertEqual(s.due(False, 2.0), "")
		self.assertEqual(s.due(False, 3.1), "即")  # 停住了：沒有標點也念
		self.assertEqual(s.due(False, 9.0), "")

	def test_translated_lag(self):
		"""來不及念：前面的跳過，從一小句的開頭接。"""
		text = "".join(f"第{n}句有十個字左右喔，" for n in "一二三四五六七八九")
		self.s.show(Caption([text], [], True, True), text, 0.0)
		self.assertEqual(self.s.due(True, 0.1), "")
		out = self.s.due(False, 0.2)
		self.assertTrue(out.startswith("第") and out.endswith("第九句有十個字左右喔，"))
		self.assertLess(len(out), 72)

	def test_translated_long(self):
		"""很長都沒有標點：先念；英文換行的地方要有空白；小數點不切開。"""
		self.s.show(Caption(["大" * 31], [], True, True), "", 0.0)
		self.assertEqual(self.s.due(False, 0.1), "大" * 31)
		self.s.show(Caption(["大" * 31 + "共 3.5 the", "Meta。"], [], True, True), "", 0.2)
		self.assertEqual(self.s.due(False, 0.3), "共 3.5 the Meta。")

	def test_translated_mute(self):
		self.s.show(Caption(["一二三。"], [], True, True), "一二三。", 0.0)
		self.s.mute()
		self.s.show(Caption(["一二三。四五六。"], [], True, True), "一二三。四五六。", 0.1)
		self.assertEqual(self.s.due(False, 9.0), "")

	def test_auto_generated(self):
		self.s.show(self.auto, "一")
		self.assertEqual(self.s.due(False), "")


if __name__ == "__main__":
	unittest.main()
