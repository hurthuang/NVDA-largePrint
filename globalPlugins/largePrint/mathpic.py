# 數學式放大：念數學式時記下它的內容（MathML），大字改畫成排好的數學式（分數、根號、次方照原本的樣子）。
# 內容從 NVDA 的數學念法（MathCAT、Access8Math…）那裡拿，所以網頁、Word 的方程式都有；
# nemethWord 讓 NVDA 認得的 MathType、方程式 3.0、EQ 欄位、LibreOffice 也有。
# 畫圖：core/mathdraw.py（看不見的 WebView2 跑 MathJax）。畫不出來就照原本顯示念法的文字。
import ctypes
import os

import globalVars
from logHandler import log

from .core import mathdraw, mathtext
from .core.mathtext import MathLine, MathText

FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "math")


class Spoken(str):
	"""NVDA 念的一段字，屬於 math 這個數學式（MathText 的字是整個念法，念法可能分成好幾段）。"""

	def __new__(cls, s, math):
		self = super().__new__(cls, s)
		self.math = math
		return self


class _Math:
	def __init__(self, mathml):
		self.mathml = mathml


class Scripts:
	"""這一塊裡用上標、下標格式打的字（nemethWord 念成「的平方」）：spans 是 [(從第幾個字, 到第幾個字, 原本的樣子)]。"""

	def __init__(self, item, s):
		lead = len(item) - len(item.lstrip())  # s 去掉了開頭、結尾的空白
		self.spans = [(max(0, a - lead), min(len(s), b - lead), p) for a, b, p in item.spans]


def join(parts, maths):
	"""一段話的每一塊用空格接起來；maths 是每一塊屬於哪個數學式（不是就是 None）。"""
	spans, at, last = [], 0, None
	for s, m in zip(parts, maths):
		if isinstance(m, Scripts):
			spans += [(at + a, at + b, p) for a, b, p in m.spans]
		elif m is not None:
			if m is last:
				spans[-1] = (spans[-1][0], at + len(s), m.mathml)
			else:
				spans.append((at, at + len(s), m.mathml))
		last = m
		at += len(s) + 1
	return mathtext.make(" ".join(parts), spans)


class MathPictures:
	def __init__(self, onDone):
		self._provider = None  # 包過的念法提供者
		self._orig = None
		self.painter = None
		self._onDone = onDone
		if not globalVars.appArgs.secure and os.path.exists(os.path.join(FOLDER, "draw.html")):
			self.painter = mathdraw.Painter(onDone, FOLDER)

	def watch(self):
		"""包住 NVDA 念數學式的函式，念法的每個字串記著它是哪個數學式。別的附加元件換過就重新包。"""
		if not self.painter:
			return
		try:
			import mathPres

			provider = mathPres.speechProvider
			if provider is None or provider is self._provider:
				return
			self._unwatch()
			orig = provider.getSpeechForMathMl

			def getSpeechForMathMl(mathMl, *args, **kwargs):
				seq = orig(mathMl, *args, **kwargs)
				try:
					m = _Math(mathMl)
					return [Spoken(s, m) if isinstance(s, str) else s for s in seq]
				except Exception:
					log.debugWarning("largePrint: 記下數學式失敗", exc_info=True)
					return seq

			provider.getSpeechForMathMl = getSpeechForMathMl
			self._provider, self._orig = provider, getSpeechForMathMl
		except Exception:
			log.debugWarning("largePrint: 接不上數學念法", exc_info=True)

	def _unwatch(self):
		p, self._provider = self._provider, None
		if p is not None and p.__dict__.get("getSpeechForMathMl") is self._orig:
			del p.getSpeechForMathMl

	def picture(self, text, px, colour, maxW, maxH, bold):
		if self.painter is None or not isinstance(text, MathText):
			return None
		self._prepare()
		return self.painter.picture(text.mathml, px, colour, maxW, maxH, bold)

	def pictures(self, maths, px, colour, maxW, maxH, bold):
		if self.painter is None:
			return [None] * len(maths)
		self._prepare()
		return self.painter.pictures(maths, px, colour, maxW, maxH, bold)

	def _prepare(self):
		"""NVDA 沒有帶 WebView2Loader.dll：先載入我們帶的，wx 就找得到。
		WebView2 的資料放在自己的資料夾，不放進 NVDA 的。"""
		if getattr(self, "_dll", None) is None:
			self._dll = False
			os.environ["WEBVIEW2_USER_DATA_FOLDER"] = os.path.join(os.environ.get("LOCALAPPDATA", ""), "LargePrint", "nvda-webview")
			try:
				self._dll = ctypes.WinDLL(os.path.join(FOLDER, "WebView2Loader.dll"))
			except OSError:
				log.warning("largePrint: cannot load WebView2Loader.dll", exc_info=True)

	def close(self):
		self._unwatch()
		if self.painter:
			self.painter.onDone = lambda: None
			self.painter.close()
