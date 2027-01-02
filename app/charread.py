# 念游標所在的字：按上下左右、Home、End 之後，念游標右邊的那個字（按 Delete 會刪掉的那個）。
# 這裡只決定念什麼、什麼時候念，不碰視窗、語音、UI Automation（測試：tests/test_charread.py）。
#
# * 按住不放時只念最後停下來的字；按著 Shift（選取）不念。
# * 按著 Ctrl 左右移一次跳一個詞：念那個詞。

import re

from autoread import _edited
from typeecho import NAMES

SIDE_KEYS = (0x23, 0x24, 0x25, 0x27)  # End、Home、左、右
KEYS = SIDE_KEYS + (0x26, 0x28)  # 上、下
DELAY = 0.1  # 停這麼久才念（按住不放時每次都重算）
WINDOW = 0.5  # 按鍵之後多久內游標動了才算是按鍵移動的
_BREAK = "\r\n\v\f\x07"
_HIDDEN = "\u200b\u200c\u200d\u2060\ufeff"
_LATIN_WORD = re.compile(r"[A-Za-z0-9\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u024f'’\-]+")


def charAt(text, off, word=None):
	"""text 的第 off 個字念成什麼。word：按 Ctrl 跳詞時游標所在的詞（""＝這個程式讀不到，自己找英文單字）。"""
	while off < len(text) and text[off] in _HIDDEN:
		off += 1
	if off >= len(text) or text[off] in _BREAK:
		start = max(text.rfind(c, 0, off) for c in _BREAK) + 1
		return "行尾" if text[start:off].strip() else "空白行"
	if word is not None:
		word = word.strip()
		if len(word) > 1 and text.startswith(word, off):
			return word
		m = _LATIN_WORD.match(text, off)
		if m:
			return m.group(0)
	c = text[off]
	return "物件" if c == "\ufffc" else NAMES.get(c, c)


class CharRead:
	def __init__(self):
		self.reset()

	def reset(self):
		self._at, self._side, self._ctrl, self._end, self._selected = -9.0, False, False, False, False
		self._key = self._math = self._pending = None

	def pressed(self, now, keys, ctrl, shift):
		"""剛剛按了 keys 裡的鍵。"""
		if shift:
			self._at, self._pending, self._selected = -9.0, None, True
			return
		self._at, self._side, self._ctrl = now, all(k in SIDE_KEYS for k in keys), ctrl
		self._end = 0x23 in keys and not ctrl
		if self._selected:
			self._key, self._selected = None, False  # 取消選取：游標位置可能沒變，也要念

	def cancel(self):
		self._pending = None

	def caret(self, key, text, off, now, word="", math=None, speech=""):
		"""讀到游標了。key：(哪個輸入框, 字, 位置)，沒變就是沒動。math：游標在數學式裡，念 speech。"""
		old, self._key = self._key, key
		oldMath, self._math = self._math, math
		if key == old or off is None:
			return
		self._pending = None
		if now - self._at > WINDOW:
			return
		if self._side and old and old[0] == key[0] and old[1] != text and _edited(old[1] or "", text):
			return  # 移動之後馬上打字、刪字
		if math:
			if math != oldMath:
				self._pending = now + DELAY, speech
			return
		if self._end and text[off:].strip(_BREAK):
			# 一段折成好幾行時，這一行的最後面就是下一行的最前面：按 End 是要到行尾
			self._pending = now + DELAY, "行尾"
			return
		self._pending = now + DELAY, charAt(text, off, word if self._ctrl and self._side else None)

	def due(self, now):
		if not self._pending or now < self._pending[0]:
			return None
		text, self._pending = self._pending[1], None
		return text
