"""數學式的念法：MathCAT（NVDA 用的同一套）把 MathML 變成中文。

只在抓字的執行緒用（MathCAT 的設定是每個執行緒各一份）。檔案在 app\\math（getmath.py 準備）。
"""

import importlib.util
import logging
import os
import re
import sys

from core import mathtext

log = logging.getLogger("largePrint.mathspeech")
MATH_DIR = os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__))), "math")
_mc = None  # None＝還沒載入、False＝載入失敗


class MathText(mathtext.MathText):
	"""一個數學式：字是念法，mathml 是用來畫的。跟一般的一則字一樣放進紀錄。"""

	def __getitem__(self, key):
		return MathText(super().__getitem__(key), self.mathml)  # 從中間接著念也算數學式


class MathLine(mathtext.MathLine):
	"""文字夾數學式；切一段出來時，整個在那一段裡的數學式還是數學式。"""

	def __getitem__(self, key):
		s = str.__getitem__(self, key)
		if not isinstance(key, slice) or key.step not in (None, 1):
			return s
		a, b, _step = key.indices(len(self))
		return withMath(s, [(p - a, q - a, m) for p, q, m in self.spans if p >= a and q <= b])


def withMath(text, spans):
	"""spans：[(從第幾個字, 到第幾個字, MathML)]，那幾段是數學式的念法。"""
	got = mathtext.make(str(text), spans)
	if isinstance(got, mathtext.MathText):
		return MathText(got, got.mathml)
	return MathLine(got, got.spans) if isinstance(got, mathtext.MathLine) else got


def _load():
	global _mc
	if _mc is None:
		_mc = False
		try:
			spec = importlib.util.spec_from_file_location("libmathcat_py", os.path.join(MATH_DIR, "libmathcat_py.pyd"))
			mc = importlib.util.module_from_spec(spec)
			spec.loader.exec_module(mc)
			mc.SetRulesDir(os.path.join(MATH_DIR, "Rules"))
			mc.SetPreference("TTS", "none")
			mc.SetPreference("Language", "zh-tw")
			mc.SetPreference("Verbosity", "Medium")
			_mc = mc
			log.info("MathCAT %s", mc.GetVersion())
		except Exception:
			log.warning("MathCAT not available", exc_info=True)
	return _mc


def fix(speech, mathml=""):
	"""MathCAT 中文念法不合台灣習慣的地方。"""
	if "\u2245" in mathml and "\u2248" not in mathml:
		speech = speech.replace("近似等於", "全等於")  # ≅
	speech = re.sub(r"\s+", " ", speech.replace(";", "，").replace(",", "，"))
	speech = re.sub(r"\s*，[\s，]*", "，", speech)
	return speech.strip("， ")


def speech(mathml):
	"""念法；念不出來是空字串。"""
	mc = _load()
	if not mc:
		return ""
	try:
		mc.SetMathML(mathml)
		return fix(mc.GetSpokenText(), mathml)
	except Exception:
		log.info("cannot speak math", exc_info=True)
		return ""
