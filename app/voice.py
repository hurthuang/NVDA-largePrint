# 念出來：Windows 內建語音（SAPI 5）。預設不念，按快速鍵才念。
# 念的時候用 Status.InputWordPosition 知道念到第幾個字，大字跟著翻頁。
# SAPI 物件要在主執行緒（wx 的 STA）建立、使用。

import logging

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
