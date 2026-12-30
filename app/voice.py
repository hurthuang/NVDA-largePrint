# 念出來：Windows 內建語音（SAPI 5）。預設不念，按快速鍵才念。
# 念的時候用 Status.InputWordPosition 知道念到第幾個字，大字跟著翻頁。
# SAPI 物件要在主執行緒（wx 的 STA）建立、使用。

import logging
import time

import comtypes.client

log = logging.getLogger("largePrint.app")

SVSF_ASYNC = 1
SVSF_PURGE = 2
SVSF_IS_NOT_XML = 16
RUNNING = 2


class Voice:
	def __init__(self, name="", rate=0, prefer="404"):
		"""name：語音的名稱（空的就自動選）；prefer：自動選時先找這種語言（404＝中文（台灣）），沒有就用預設語音。"""
		self._v = None
		self._text, self._at, self._mouth, self._quiet = "", 0.0, False, 0
		self.base = 0  # 這次念的字是從原文第幾個字開始
		try:
			self._v = comtypes.client.CreateObject("SAPI.SpVoice")
		except Exception:
			log.warning("SAPI not available", exc_info=True)
			self._v = None
			return
		self.configure(name, rate, prefer)

	def voices(self):
		"""這台電腦的語音名稱。"""
		out = []
		try:
			vs = self._v.GetVoices()
			for i in range(vs.Count):
				out.append(vs.Item(i).GetDescription())
		except Exception:
			pass
		return out

	def configure(self, name="", rate=0, prefer="404"):
		if not self._v:
			return
		try:
			vs = self._v.GetVoices()
			toks = [vs.Item(i) for i in range(vs.Count)]
			pick = next((t for t in toks if name and t.GetDescription() == name), None)
			if pick is None:
				pick = next((t for t in toks if prefer in (t.GetAttribute("Language") or "").lower().split(";")), None)
			if pick is not None:
				self._v.Voice = pick
				log.info("voice: %s", pick.GetDescription())
			self._v.Rate = max(-10, min(10, int(rate)))
		except Exception:
			log.warning("choosing voice failed", exc_info=True)

	@property
	def ok(self):
		return self._v is not None

	def speak(self, text, base=0):
		if not self._v:
			return
		self.base = base
		self._text, self._at, self._mouth, self._quiet = text, time.monotonic(), False, 0
		self._v.Speak(text, SVSF_ASYNC | SVSF_PURGE | SVSF_IS_NOT_XML)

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
				return False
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
			return self._quiet >= 2 and s.InputWordPosition + s.InputWordLength >= end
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
			return self.base + self._v.Status.InputWordPosition
		except Exception:
			return None
