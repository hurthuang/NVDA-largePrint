# YouTube、Netflix 字幕：滑鼠停在字幕上時，一次讀整塊字幕。
# 自動產生的字幕每個詞是分開的元件，從文字範圍只拿得到一個詞；所以找播放器裡字幕的框
# （SITES），把裡面的字照順序接起來。在抓字的背景執行緒跑。

import ctypes
import ctypes.wintypes as wt
import os

import comtypes

user32 = ctypes.WinDLL("user32")  # 自己一份：別的模組也設定同樣函式的參數型別
user32.WindowFromPoint.argtypes = [wt.POINT]
user32.WindowFromPoint.restype = wt.HWND
user32.GetAncestor.argtypes = [wt.HWND, wt.UINT]
user32.GetAncestor.restype = wt.HWND
user32.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
user32.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]

# (播放器的 class, 字幕框的 class)
SITES = (
	("html5-video-player", "caption-window ytp-caption-window"),  # YouTube；外面那層 ytp-caption-window-container 不算
	("watch-video--player-view", "player-timedtext-text-container"),  # Netflix
)
TITLES = ("YouTube", "Netflix")  # 視窗名稱，順序同 SITES
CONTROLS = ("ytp-chrome-bottom", "bottom-controls")  # 影片下面的控制列
BROWSERS = ("Chrome_WidgetWin", "MozillaWindowClass")
NAME, RECT, TYPE, CLASS = 30005, 30001, 30003, 30012
TEXT = 50020
# 滑鼠下面是這些才算指著影片：群組、文字、窗格、自訂；按鈕、進度列、選單照平常讀
VIDEO_TYPES = (50026, 50020, 50033, 50025)
DESCENDANTS, ELEMENT = 4, 1
MATCH_SUBSTRING = 2
NUDGE = 24  # 滑鼠移動不超過這麼多點，算是輕輕碰到，不是要去指別的


class Caption:
	"""lines：每一行的字；rects：每一行的位置 [(左, 上, 寬, 高)]；rolling：自動產生、一個詞一個詞加上去的。"""

	def __init__(self, lines, rects, rolling=False):
		self.lines, self.rects, self.rolling = lines, rects, rolling

	@property
	def text(self):
		return joinLines(self.lines)


def _wide(c):
	return ord(c) >= 0x2E80


def joinLines(lines):
	"""幾行接成一段：中文之間空一個全形，英文空一個半形；「-」開頭的是換人說話，另起一行。"""
	out = ""
	for line in lines:
		line = " ".join(line.split(" ")).strip()
		if not line:
			continue
		if not out:
			out = line
		elif line[0] in "-–—－":
			out += "\n" + line
		else:
			out += ("　" if _wide(out[-1]) and _wide(line[0]) else " ") + line
	return out


def group(words):
	"""[(字, 左, 上, 右, 下)]（照文件順序）→ (每行的字, 每行的位置)。同一個高度的算同一行。"""
	lines, boxes = [], []
	for text, left, top, right, bottom in words:
		if not text or right <= left or bottom <= top:
			continue
		if boxes and abs(top - boxes[-1][1]) < (bottom - top) / 2:
			b = boxes[-1]
			lines[-1] += text
			boxes[-1] = [min(b[0], left), min(b[1], top), max(b[2], right), max(b[3], bottom)]
		else:
			lines.append(text)
			boxes.append([left, top, right, bottom])
	keep = [i for i, s in enumerate(lines) if s.strip()]
	return [lines[i] for i in keep], [(b[0], b[1], b[2] - b[0], b[3] - b[1]) for b in (boxes[i] for i in keep)]


def bounds(rects):
	return (min(r[0] for r in rects), min(r[1] for r in rects),
		max(r[0] + r[2] for r in rects), max(r[1] + r[3] for r in rects))


def pick(caps, x, y, following=False):
	"""滑鼠指的是哪一塊字幕。following：已經在看字幕了，字幕高低變一點（一行變兩行、
	控制列收起來）也算，不用重新對準。都不是就回 None。"""
	best = None
	for cap in caps:
		left, top, right, bottom = bounds(cap.rects)
		h = cap.rects[0][3]
		gap = max(0, top - y, y - bottom)
		if following:
			if gap > max(6 * h, 130):  # 控制列出現時字幕往上推約 70 點，收起來又落回去
				continue
		elif gap > max(2.5 * h, 110) or not left - 6 * h <= x <= right + 6 * h:
			continue  # 第一次指：滑鼠一動控制列就出現，字幕這時可能在上面一截，也可能剛落回去
		if best is None or gap < best[0]:
			best = gap, cap
	return best and best[1]


class Speaker:
	"""念字幕：決定現在要不要念、念哪一句。只留最新的一句，念完手上這句才念它；自動產生的字幕不念。"""
	GAP = 0.6  # 字幕不見這麼久之後又出現同樣的字：是另一句，要再念

	def __init__(self):
		self.gone()

	def gone(self):
		"""滑鼠離開字幕了：之後再指回來從頭開始。"""
		self.last = self.pending = ""
		self.muted = False
		self._blankAt = None

	def show(self, cap, text):
		self._blankAt = None
		if cap.rolling:
			self.pending = ""
		elif text != self.last:
			self.last = text
			self.pending = "" if self.muted else text

	def blank(self, now):
		"""兩句中間沒有字幕。還沒念的那一句留著。"""
		if self._blankAt is None:
			self._blankAt = now
		elif now - self._blankAt >= self.GAP and not self.pending:
			self.last = ""

	def mute(self):
		"""按了 Ctrl：這次停在字幕上都不念了。"""
		self.muted, self.pending = True, ""

	def due(self, busy):
		if busy or not self.pending:
			return ""
		text, self.pending = self.pending, ""
		return text


class Reader:
	def __init__(self, uia, UIA):
		self.uia, self.UIA = uia, UIA
		self.walker = uia.RawViewWalker  # Netflix 的播放器沒有名稱，一般檢視（ControlView）會略過
		self._player = None
		self.root = None  # 播放器在哪個視窗
		self._following = False
		self._area = None  # 最近的字幕在哪裡（左, 上, 右, 下）：兩句中間沒有字幕時，指到這裡也算
		self._covered = False  # 滑鼠下面是控制列的按鈕、進度列：等它收起來再看字幕
		self._spot = None  # 正在看字幕時滑鼠的位置
		self._sites = [(player, uia.CreatePropertyConditionEx(CLASS, window, MATCH_SUBSTRING)) for player, window in SITES]
		self._window = None  # 這個播放器的字幕框要怎麼找
		self._text = uia.CreatePropertyCondition(TYPE, TEXT)
		self._cache = uia.CreateCacheRequest()
		for prop in (NAME, RECT, CLASS):
			self._cache.AddProperty(prop)
		self._cache.TreeFilter = uia.RawViewCondition

	def _root(self, x, y):
		hwnd = user32.WindowFromPoint(wt.POINT(x, y))
		root = user32.GetAncestor(hwnd, 2) if hwnd else None
		if not root:
			return None
		buf = ctypes.create_unicode_buffer(64)
		user32.GetClassNameW(root, buf, 64)
		return root if buf.value.startswith(BROWSERS) else None

	def _playerAt(self, x, y):
		"""滑鼠指著 YouTube、Netflix 的影片就回播放器。指著按鈕、進度列時 _covered 是 True。"""
		self._covered = False
		self.root = self._root(x, y)
		if not self.root:
			return None
		el = self.uia.ElementFromPoint(self.UIA.tagPOINT(x, y))
		if not el:
			return None
		kind = el.CurrentControlType
		self._covered = kind not in VIDEO_TYPES
		for _i in range(14):
			name = el.CurrentClassName or ""
			for player, window in self._sites:
				if player in name:
					self._window = window
					return el
			if kind == TEXT and any(c in name for c in CONTROLS):
				self._covered = True  # 控制列上的時間、片名
			el = self.walker.GetParentElement(el)
			if not el:
				break
		return self._playerIn(x, y)

	def _playerIn(self, x, y):
		"""從滑鼠下面的元件往上找不到播放器（Netflix 控制列出現時常常這樣）：視窗名稱是這兩個網站，
		就從整個視窗找，而且滑鼠要在播放器的範圍裡。"""
		buf = ctypes.create_unicode_buffer(300)
		user32.GetWindowTextW(self.root, buf, 300)
		for title, (player, window) in zip(TITLES, self._sites):
			if title in buf.value:
				cond = self.uia.CreatePropertyConditionEx(CLASS, player, MATCH_SUBSTRING)
				el = self.uia.ElementFromHandle(self.root).FindFirstBuildCache(DESCENDANTS, cond, self._cache)
				if el and self._inside(el.CachedBoundingRectangle, x, y):
					self._window = window
					return el
		return None

	@staticmethod
	def _inside(r, x, y):
		return r.left <= x < r.right and r.top <= y < r.bottom

	def _control(self, x, y):
		"""滑鼠下面還是控制列的按鈕、進度列。"""
		el = self.uia.ElementFromPoint(self.UIA.tagPOINT(x, y))
		return not el or el.CurrentControlType not in VIDEO_TYPES

	def _captions(self):
		out = []
		found = self._player.FindAllBuildCache(DESCENDANTS, self._window, self._cache)
		for i in range(found.Length):
			win = found.GetElement(i)
			words = win.FindAllBuildCache(DESCENDANTS, self._text, self._cache)
			got = []
			for j in range(words.Length):
				w = words.GetElement(j)
				r = w.CachedBoundingRectangle
				got.append((w.CachedName or "", r.left, r.top, r.right, r.bottom))
			lines, rects = group(got)
			if lines:
				out.append(Caption(lines, rects, "rollup" in (win.CachedClassName or "")))
		return out

	def _follow(self, x, y):
		cap = pick(self._captions(), x, y, self._following)
		if cap:
			self._following = True
			self._spot = x, y
			h = cap.rects[0][3]
			b = bounds(cap.rects)
			self._area = b[0] - 3 * h, b[1] - h, b[2] + 3 * h, b[3] + h
		return cap

	def at(self, x, y):
		"""滑鼠剛停在這裡：(是不是指著影片, Caption 或 None, 是不是在字幕的位置)。"""
		self._player, self._following = None, False
		try:
			self._player = self._playerAt(x, y)
			if not self._player:
				self._area = None
				return False, None, False
			a, s = self._area, self._spot
			self._following = bool(a and a[0] <= x <= a[2] and a[1] <= y <= a[3])
			if self._covered:
				# 看字幕看到一半，滑鼠輕輕碰到，控制列出現在滑鼠下面：繼續看字幕。真的移到按鈕上才念按鈕
				if not (a and s and abs(x - s[0]) <= NUDGE and abs(y - s[1]) <= NUDGE):
					return True, None, False
				self._covered, self._following = False, True
			cap = self._follow(x, y)
			return True, cap, self._following
		except comtypes.COMError:
			self._player = None
			return False, None, False

	def poll(self, x, y):
		"""滑鼠還停在原地：現在的字幕。(影片還在不在滑鼠下面, Caption 或 None)。
		影片剛剛被別的視窗（音量、通知）蓋住、換過播放器的，也在這裡重新找。"""
		try:
			if not self._player:
				self._following = False
				self._player = self._playerAt(x, y)
				if not self._player:
					return False, None
			if self._root(x, y) != self.root and not self._ours(x, y):
				self._player = None  # 換到別的視窗了
				return False, None
			r = self._player.CurrentBoundingRectangle
			if not self._inside(r, x, y):
				self._player = None  # 捲走了
				return False, None
			if self._covered:
				if self._control(x, y):
					return True, None
				self._covered = False
			return True, self._follow(x, y)
		except comtypes.COMError:
			self._player = None  # 換網頁了
			return False, None

	@staticmethod
	def _ours(x, y):
		pid = wt.DWORD()
		user32.GetWindowThreadProcessId(user32.WindowFromPoint(wt.POINT(x, y)), ctypes.byref(pid))
		return pid.value == os.getpid()
