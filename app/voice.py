# 念出來：Windows 內建語音（SAPI 5）。預設不念，按快速鍵才念。
# 念的時候用 Status.InputWordPosition 知道念到第幾個字，大字跟著翻頁。
# SAPI 物件要在主執行緒（wx 的 STA）建立、使用。

import logging
import bisect
import re
import time
import unicodedata
from xml.sax.saxutils import escape, quoteattr

import comtypes.client

import saymath
from core.mathtext import MathLine, isScript, spansOf
from mathspeech import MathText

log = logging.getLogger("largePrint.app")

SVSF_ASYNC = 1
SVSF_PURGE = 2
SVSF_IS_XML = 8
SVSF_IS_NOT_XML = 16
RUNNING = 2
SAME = "same"  # 英文也用同一個語音

_LATIN = "A-Za-z\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u024f"  # 不含夾在中間的 ×（D7）、÷（F7）：會被當成英文念 times
# 一段英文：從字母開始，中間可以有空白、數字、半形標點，到最後一個英文單字為止（Windows 11 的 11 用中文念）
_ENGLISH = re.compile(f"[{_LATIN}](?:[{_LATIN}0-9 \\t'’.,;:?!()\"“”&/\\-]*[{_LATIN}])?[0-9]*")
# 真的英文單字：兩個字母以上、沒有跟數字連在一起。「(A) 15000」只有代號，不算英文句子，數字用中文念
_WORD = re.compile(f"(?<![{_LATIN}0-9])[{_LATIN}]{{2,}}(?![{_LATIN}0-9])")
_CODE = re.compile(f"[{_LATIN}][{_LATIN}0-9]*")
_CJK = re.compile("[\u3040-\u30ff\u3100-\u312f\u3400-\u9fff\uf900-\ufaff\U00020000-\U0003ffff]")


def _isEnglish(text):
	"""整句都是英文。只有 sin、cm、AB 這種算式裡的字不算。"""
	return not _CJK.search(text) and any(
		w.lower() not in saymath.MATH_WORDS and not (w.isupper() and len(w) <= 4) for w in _WORD.findall(text))


def englishSpans(text):
	"""要用英文語音念的部分 [(開始, 結束)]。"""
	if _isEnglish(text):
		return [(0, len(text))]  # 整句英文：數字也用英文念
	out = []
	for m in _ENGLISH.finditer(text):
		if _WORD.search(m[0]) or not re.search("[0-9]", m[0]):
			out.append(m.span())
		else:  # 只有代號（A) 3 (B）：一個一個分開，中間的數字用中文念
			out += [(m.start() + c.start(), m.start() + c.end()) for c in _CODE.finditer(m[0])]
	return out


def sayable(text, spans=()):
	"""數學符號換成念法（saymath.py）：回傳 (要念的字, 每個字對到原文第幾個字)；不用換是 (原文, None)。
	整句英文交給英文語音，不插中文。"""
	if _isEnglish(text):
		return text, None
	try:
		return saymath.rewrite(text, spans)
	except Exception:  # 規則寫錯也不能變成沒有聲音
		log.exception("cannot rewrite symbols")
		return text, None


def mask(text, spans):
	"""數學式的念法換成一樣長的國字：裡面的 x、y 不算英文。"""
	for a, b in spans:
		text = text[:a] + "國" * (b - a) + text[b:]
	return text


def mixed(text, english, masked=None):
	"""英文的部分換成 english 這個語音：回傳 (SAPI 的 XML, 每個 XML 字元對到原文第幾個字)；沒有英文是 (None, None)。"""
	spans = englishSpans(masked or text)
	if not spans:
		return None, None
	out, where = [], []

	def add(xml, at):
		out.append(xml)
		where.extend([at] * len(xml))

	pos = 0
	for a, b in spans + [(len(text), len(text))]:
		for i in range(pos, a):
			add(escape(text[i]), i)
		if b > a:
			add(f"<voice required={quoteattr('Name=' + english)}>", a)
			for i in range(a, b):
				add(escape(text[i]), i)
			add("</voice>", b - 1)
		pos = b
	return "".join(out), where


def parts(text, masked=None):
	"""照語音切開：[(是不是英文, 開始, 結束)]，沒有字可以念的（空白、標點）併進前一段；
	× ÷ ＋ ＝ 這類符號要念，用中文念。"""
	out, pos = [], 0
	text = masked or text
	for a, b in englishSpans(text) + [(len(text), len(text))]:
		if a > pos:
			if out and not any(c.isalnum() or unicodedata.category(c)[0] == "S" for c in text[pos:a]):
				out[-1] = (True, out[-1][1], a)
			else:
				out.append((False, pos, a))
		if b > a:
			out.append((True, a, b))
		pos = b
	return out


# Windows 設定裡加的語音（OneCore，例如雅婷、志威）：SAPI 的清單沒有，但可以直接拿來用
ONECORE = "HKEY_LOCAL_MACHINE\\SOFTWARE\\Microsoft\\Speech_OneCore\\Voices"


class Voice:
	def __init__(self, name="", rate=0, prefer="404", english=""):
		"""name：語音的名稱（空的就自動選）；prefer：自動選時先找這種語言（404＝中文（台灣）），沒有就用預設語音。
		english：念英文的語音，空的自動選，SAME＝跟中文同一個。"""
		self._v = None
		self._text, self._at, self._mouth, self._quiet = "", 0.0, False, 0
		self._english = None  # 念英文的語音（SAPI 的 Name），None＝不換
		self._said = None  # 符號換成念法時：念的每個字對到原文第幾個字
		self._where = None  # 念的是 XML 時：每個字元對到原文第幾個字
		self._main = self._englishTok = None  # 選的語音、念英文的語音
		self._split = False  # 有 OneCore 語音：不能在 XML 裡換語音，中英文切成一段一段念
		self._streams = {}  # 切開念時：SAPI 的第幾段 -> (從原文第幾個字開始, 幾個字)
		self._mouthStream = 0  # 最後一次看到嘴形是第幾段
		self.base = 0  # 這次念的字是從原文第幾個字開始
		try:
			self._v = comtypes.client.CreateObject("SAPI.SpVoice")
		except Exception:
			log.warning("SAPI not available", exc_info=True)
			self._v = None
			return
		self.configure(name, rate, prefer, english)

	def _tokens(self):
		"""這台電腦的語音：SAPI 5 的，再加 OneCore 的（名稱一樣的不重複）。"""
		vs = self._v.GetVoices()
		out = [vs.Item(i) for i in range(vs.Count)]
		try:
			cat = comtypes.client.CreateObject("SAPI.SpObjectTokenCategory")
			cat.SetId(ONECORE, False)
			vs = cat.EnumerateTokens()
			names = {t.GetDescription() for t in out}
			out += [t for t in (vs.Item(i) for i in range(vs.Count)) if t.GetDescription() not in names]
		except Exception:
			log.info("no OneCore voices")
		return out

	def voices(self):
		"""這台電腦的語音名稱。"""
		try:
			return [t.GetDescription() for t in self._tokens()]
		except Exception:
			return []

	def configure(self, name="", rate=0, prefer="404", english=""):
		if not self._v:
			return
		try:
			toks = self._tokens()
			pick = next((t for t in toks if name and t.GetDescription() == name), None)
			if pick is None:
				pick = next((t for t in toks if prefer in (t.GetAttribute("Language") or "").lower().split(";")), None)
			if pick is not None:
				self._v.Voice = pick
				log.info("voice: %s", pick.GetDescription())
			self._main = self._v.Voice
			self._englishTok = self._pickEnglish(toks, english)
			self._english = self._englishTok.GetAttribute("Name") if self._englishTok is not None else None
			self._split = self._englishTok is not None and any(
				t.Id.startswith(ONECORE) for t in (self._main, self._englishTok))
			self._v.Rate = max(-10, min(10, int(rate)))
		except Exception:
			log.warning("choosing voice failed", exc_info=True)

	def _pickEnglish(self, toks, english):
		"""念英文用哪個語音；不用換（同一個、選的語音本來就是英文、沒有英文語音）是 None。"""
		def isEnglish(t):
			return any(x.strip().endswith("09") for x in (t.GetAttribute("Language") or "").lower().split(";"))
		if english == SAME or isEnglish(self._v.Voice):
			return None
		pick = next((t for t in toks if english and t.GetDescription() == english), None)
		if pick is None:
			pick = next((t for t in toks if "409" in (t.GetAttribute("Language") or "").split(";")), None)
		if pick is None:
			pick = next((t for t in toks if isEnglish(t)), None)
		return pick

	@property
	def ok(self):
		return self._v is not None

	def speak(self, text, base=0):
		if not self._v:
			return
		self.base = base
		self._said = None
		masked = None
		if not isinstance(text, MathText):
			spans = [(a, b) for a, b, _m in spansOf(text)] if isinstance(text, MathLine) else []
			maths = [(a, b) for a, b, m in spansOf(text) if not isScript(m)] if spans else ()
			text, self._said = sayable(str(text), maths)
			if spans and self._said:  # 換過字，位置跟著換
				spans = [(bisect.bisect_left(self._said, a), bisect.bisect_left(self._said, b)) for a, b in spans]
			if spans:
				masked = mask(text, spans)
		self._text, self._at, self._mouth, self._quiet = text, time.monotonic(), False, 0
		self._streams, self._mouthStream = {}, 0
		if isinstance(text, MathText):
			# 數學式：全部用同一個語音念，x、y 不換成英文語音（一直換會斷斷續續）
			self._where = None
			self._v.Voice = self._main
			self._v.Speak(str(text), SVSF_ASYNC | SVSF_PURGE | SVSF_IS_NOT_XML)
			return
		if self._split:
			self._where = None
			self._speakParts(text, masked)
			return
		xml, self._where = mixed(text, self._english, masked) if self._english else (None, None)
		self._v.Speak(xml or text, SVSF_ASYNC | SVSF_PURGE | (SVSF_IS_XML if xml else SVSF_IS_NOT_XML))

	def _speakParts(self, text, masked=None):
		flags = SVSF_ASYNC | SVSF_PURGE | SVSF_IS_NOT_XML
		for isEnglish, a, b in parts(text, masked) or [(False, 0, len(text))]:
			self._v.Voice = self._englishTok if isEnglish else self._main
			self._streams[self._v.Speak(text[a:b], flags)] = (a, b - a)
			flags = SVSF_ASYNC | SVSF_IS_NOT_XML

	def _wordAt(self, s):
		"""念到 self._text 的第幾個字。"""
		p = s.InputWordPosition
		if self._streams:
			start, n = self._streams.get(s.CurrentStreamNumber, (0, 0))
			return start + (p if p < n else 0)  # 剛換段時還是上一段的位置
		return self._where[min(p, len(self._where) - 1)] if self._where else p

	def stop(self):
		if self._v:
			try:
				self._v.Speak("", SVSF_ASYNC | SVSF_PURGE)
			except Exception:
				pass

	def done(self):
		"""念完了（或根本沒在念）。剛叫它念、還沒開始出聲時是 False。"""
		try:
			return not self._v or bool(self._v.WaitUntilDone(0))
		except Exception:
			return True

	def heard(self):
		"""聽得到的部分念完了（done 還要等後面約 0.6 秒的靜音，打字時接下一個字會太慢）。
		中文：嘴形回到 0（沒聲音），而且已經念到最後一個字。英文字母沒有嘴形，用長度估。每 0.03 秒問一次。"""
		if self.done():
			return True
		try:
			s = self._v.Status
			viseme = s.CurrentVisemeId if hasattr(s, "CurrentVisemeId") else s.VisemeId
			if viseme:
				self._mouth, self._quiet = True, 0
				self._mouthStream = s.CurrentStreamNumber
				return False
			if self._streams and self._mouth and self._mouthStream != max(self._streams):
				return False  # 後面還有別的語音要念
			if not self._mouth:
				n = sum(1 for c in self._text if not c.isspace())
				letters = max((len(w) for w in self._text.split()), default=1) == 1
				if not self._text.isascii():
					return False
				need = 0.15 + n * (0.32 if letters else 0.17)
				return time.monotonic() - self._at > need * 3 ** (-self._v.Rate / 10)
			end = len(self._text)
			while end and not self._text[end - 1].isalnum():
				end -= 1
			self._quiet += 1
			return self._quiet >= 2 and self._wordAt(s) + s.InputWordLength >= end
		except Exception:
			return False

	def speaking(self):
		try:
			return bool(self._v) and self._v.Status.RunningState == RUNNING
		except Exception:
			return False

	def position(self):
		"""念到原文第幾個字（沒在念就 None）。"""
		try:
			if not self.speaking():
				return None
			p = self._wordAt(self._v.Status)
			if self._said:
				p = self._said[min(p, len(self._said) - 1)]
			return self.base + p
		except Exception:
			return None
