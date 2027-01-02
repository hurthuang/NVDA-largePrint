# 自動朗讀：滑鼠指到的、鍵盤移到的自動念出來。這裡只決定「什麼時候念什麼」，
# 不碰視窗、語音、UI Automation（測試：tests/test_autoread.py）。
#
# * 滑鼠停滿 mouseDelay 才念；鍵盤移到的等 KEY_DELAY（按得很快時只念最後停下來的）。
# * 一次只排一則，最後動的為準；念到一半移到沒有字的地方照樣念完。
# * 文章裡只有游標換到別行才念，打字、左右鍵在同一行裡移動不念。

import re

KEY_DELAY = 0.2
WINDOW_DELAY = 0.4  # 換視窗：等焦點跟上，視窗名稱和焦點的項目一起念
NAV_WINDOW = 0.6  # 按了方向鍵、Tab 之後多久內換行算是鍵盤移動的


_EDGE = re.compile(r"( 和其他 \d+ 個頁面)?( - (個人|工作|設定檔 ?\d+|Personal|Work|Profile \d+))? - Microsoft\u200b? Edge$")


def shortTitle(title):
	"""念視窗名稱用：Edge 後面固定那一串（- 個人 - Microsoft Edge）不念。"""
	return _EDGE.sub("", title) or title


def resumeAt(text, pos):
	"""念到第 pos 個字停下來：再念時從那一小句的開頭開始。數學式念法裡的逗號不算。"""
	i = min(pos, len(text))
	while i > 0:
		at = next((a for a, b, _m in getattr(text, "spans", ()) if a < i <= b), None)
		if at is not None:
			i = at
		elif text[i - 1] in "，。；：！？、,;!?\n":
			break
		else:
			i -= 1
	return i


def stopAt(text, pos):
	"""朗讀停在第 pos 個字（None＝剛好念完）：文字游標要放在哪個字前面——那一小句的開頭。"""
	last = max((i for i, c in enumerate(text) if c.isalnum()), default=0)
	return resumeAt(text, last if pos is None else max(0, min(pos, last)))


def seen(text):
	"""看得到的字（不算空白、佔位字元、零寬字元）。"""
	return [c for c in text or "" if not c.isspace() and c not in "\ufffc\u200b\u200c\u200d\u2060\ufeff"]


def rawIndex(raw, view, off):
	"""大字的字（view，整理過）的第 off 個字，是原文 raw 的第幾個字；不是同一段是 None。
	整理時只會拿掉空白、看不見的字元，部首換回國字也是一個換一個，所以數看得到的字。"""
	if len(seen(raw)) != len(seen(view)):
		return None
	k = len(seen(view[:off]))
	end = 0
	for i, c in enumerate(raw):
		if seen(c):
			if k == 0:
				return i
			k -= 1
			end = i + 1
	return end  # 最後面：換行字元的前面，不然會跑到下一段


def _edited(old, new):
	"""同一行打了字、刪了字（不是換到別行）：前後相同的部分佔一半以上。"""
	n = min(len(old), len(new))
	a = 0
	while a < n and old[a] == new[a]:
		a += 1
	b = 0
	while b < n - a and old[-1 - b] == new[-1 - b]:
		b += 1
	return a + b > 0 and 2 * (a + b) >= max(len(old), len(new))


def startIn(view, text, row, caret):
	"""念 text 時，它的第一個字在大字顯示的 view 的第幾個字（前面多念了視窗、輸入框的名稱就是負的）；
	大字顯示的不是這些字是 None。row：游標那一行，大字顯示整段時只念這一行；caret：游標在 view 的位置。"""
	if view and text.endswith(view):
		return len(view) - len(text)
	if row and caret is not None and text.endswith(row):
		at = view.rfind(row, 0, caret + len(row))  # 同樣的字有好幾處：游標所在的那一處
		if at >= 0 and caret <= at + len(row):
			return at - (len(text) - len(row))
	return None


class AutoRead:
	def __init__(self, mouseDelay=0.5):
		self.mouseDelay = mouseDelay
		self._typed = 0  # 看到幾次打字
		self.reset()

	def reset(self):
		self._mouse = None  # 滑鼠上次念（或排著要念）的 (字, 位置)
		self._focus = None  # 上次看到的焦點項目
		self._row = None  # 上次看到的游標那一行 (哪個輸入框, 字, 高度)
		self._title = ""  # 剛換到的視窗，還沒念的名稱
		self._switched = ""  # 切換視窗的畫面（Alt+Tab）上次念的視窗名稱
		self._switchKey = None  # 上次是切換畫面的哪一項
		self._after = False  # 視窗名稱在 Alt+Tab 時念過了：等它念完再念焦點的項目
		self._windowAt = -9.0
		self._pending = None  # (到什麼時候念, 種類, 字)
		self._last = ""

	def cancel(self):
		"""按 Ctrl、開始打字：排著的不念了。"""
		if self._pending and self._pending[1] == "mouse":
			self._mouse = None
		self._pending, self._title, self._after = None, "", False

	# ---- 滑鼠 ----
	def mouseMoved(self):
		"""滑鼠又動了：還沒念的先取消，停下來再算。"""
		if self._pending and self._pending[1] == "mouse":
			self._pending = self._mouse = None

	def mouse(self, text, where, movedAt):
		"""滑鼠停在這些字上。同一行不重念。"""
		if (text, where) == self._mouse:
			return
		self._mouse = text, where
		self._title, self._after = "", False
		self._pending = (movedAt + self.mouseDelay, "mouse", text)

	def blank(self):
		"""滑鼠移到沒有字的地方：正在念的照樣念完，之後移回同一行要再念。"""
		self.mouseMoved()
		self._mouse = None

	# ---- 鍵盤 ----
	def switcher(self, key, title, now):
		"""按著 Alt 一直按 Tab：選到的視窗。馬上念，打斷前一個，聽到前幾個字就能繼續往後找。"""
		if key == self._switchKey:
			return  # 同一項有時會通知兩次
		self._switchKey = key
		self._switched, self._title, self._after = title, "", False
		self._pending = (now, "key", title)

	def window(self, title, now):
		"""換到別的視窗。名稱在切換的畫面念過（或正要念）就不重念。"""
		self._windowAt = now
		self._focus = self._row = None
		same, self._switched = title == self._switched, ""
		self._title, self._after = ("", True) if same else (title, False)
		if same and self._pending:
			self._title, self._after = title, False  # 放得很快，還沒念到
		self._pending = (now + WINDOW_DELAY, "key", "")

	def focus(self, key, text, now, active=True, navAt=-9.0):
		"""焦點在按鈕、選單、清單項目這類。active：剛剛有按鍵或點滑鼠（程式自己更新的不念）。"""
		if key == self._focus:
			return
		self._focus, self._row = key, None
		self._moved(navAt)
		if active or self._title or self._after:
			self._key(text, now)

	def row(self, rid, text, top, now, navAt=-9.0, name="", active=True):
		"""焦點在輸入框、文章：游標那一行的字、在畫面上的高度。navAt：上次按方向鍵、Tab、翻頁鍵的時間；
		name：輸入框的名稱，剛移進來時先念。"""
		old, self._row = self._row, (rid, text, top)
		self._focus = None
		nav = now - navAt < NAV_WINDOW
		self._moved(navAt)
		if old is None or old[0] != rid:
			if self._title or self._after or active and nav:
				self._key(" ".join(s for s in (name, text.strip()) if s), now)
			return
		if (text, top) == old[1:]:
			return
		moved = text != old[1] and not _edited(old[1], text) or abs(top - old[2]) > 4 and nav
		if nav and moved:
			self._key(text.strip() or "空白行", now)
		elif text != old[1]:
			self.typed()

	def state(self):
		return self._typed

	def rowText(self):
		"""游標那一行的字；焦點不在輸入框、文章是空字串。"""
		return self._row[1].strip() if self._row else ""

	def typedSince(self, state):
		"""state() 之後看到有打字。"""
		return self._typed != state

	def typed(self):
		"""打了字：鍵盤排著的不念。"""
		self._typed += 1
		if self._pending and self._pending[1] == "key" and not self._title:
			self._pending = None

	def _moved(self, navAt):
		if navAt > self._windowAt:
			self._after = False  # 換過去之後又按了方向鍵、Tab：不用等視窗名稱念完

	def _key(self, text, now):
		if self._title or self._after:
			due = max(self._pending[0] if self._pending else 0.0, now)
			self._pending = (due, "key", text)
		elif text and text == self._last and self._mouse and self._mouse[0] == text:
			self._pending = None  # 用滑鼠點的：滑鼠指到時才念過
		else:
			self._pending = (now + KEY_DELAY, "key", text)

	# ---- 念 ----
	def due(self, now, speaking=False):
		"""到時間了：回傳 (種類, 要念的字)，不然 None。speaking：正在念。"""
		if not self._pending or now < self._pending[0] or self._after and speaking:
			return None
		self._after = False
		_at, kind, text = self._pending
		title, self._title, self._pending = self._title, "", None
		if title and title != text:
			text = f"{title}。{text}" if text else title
		if kind == "key":
			self._mouse = None if self._mouse and self._mouse[0] != text else self._mouse
		self._last = text
		return (kind, text) if text else None
