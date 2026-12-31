"""Word 裡的數學式（OMML）：滑鼠指的、游標所在的那一個，轉成 MathML，還有它在畫面上的位置。

UI Automation 只給 Word 自己的念法（「平方根 方格陰影」），位置也只有中間那一條，
所以改問 Word 的物件模型。OMML 用 Office 自己附的 OMML2MML.XSL 轉（做法跟 nemethWord 的 wordMath.py 一樣）。
只在抓字的執行緒用；Word 沒回應、版本太舊、沒有數學式：都回傳 None，照原本的方式讀。
"""

import ctypes
import logging
import os
import re
from ctypes import wintypes as wt

import comtypes
import comtypes.automation
import comtypes.client
import comtypes.client.dynamic

log = logging.getLogger("largePrint.wordmath")
user32 = ctypes.WinDLL("user32")  # 自己的一份：ctypes.windll 是共用的，別的模組宣告的參數型別會衝突
DOC_CLASS = "_WwG"  # Word 的文件區
OBJID_NATIVEOM = 0xFFFFFFF0
OMML_NS = 'xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math" xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
_OMML = re.compile(r"<m:oMathPara\b.*?</m:oMathPara>|<m:oMath\b.*?</m:oMath>", re.S)
ERRORS = (comtypes.COMError, OSError, AttributeError, TypeError, ValueError)
_xsl = {}


class Found:
	"""一個數學式。mathml；rects：在畫面上的位置；window、range：之後再量位置用。"""

	def __init__(self, window, rng, mathml, rects):
		self.window, self.range, self.mathml, self.rects = window, rng, mathml, rects

	def where(self):
		"""現在在畫面上的位置（捲動之後）；看不到是 []。"""
		try:
			return _rects(self.window, self.range)
		except ERRORS:
			return []


def docWindowAt(x, y):
	"""畫面上這一點是不是 Word 的文件區：傳回視窗，不是就 None。"""
	hwnd = user32.WindowFromPoint(wt.POINT(x, y))
	return hwnd if hwnd and _isDoc(hwnd) else None


def _isDoc(hwnd):
	buf = ctypes.create_unicode_buffer(16)
	user32.GetClassNameW(wt.HWND(hwnd), buf, 16)
	return buf.value == DOC_CLASS


def _window(hwnd):
	"""文件區視窗 → Word 物件模型的 Window。"""
	disp = ctypes.POINTER(comtypes.automation.IDispatch)()
	ctypes.oledll.oleacc.AccessibleObjectFromWindow(
		wt.HWND(hwnd), wt.DWORD(OBJID_NATIVEOM), ctypes.byref(comtypes.automation.IDispatch._iid_), ctypes.byref(disp))
	return comtypes.client.dynamic.Dispatch(disp), hwnd


def _rects(window, rng):
	win, hwnd = window
	v = [ctypes.c_long() for _i in range(4)]
	win.GetPoint(*[ctypes.byref(a) for a in v], rng)
	left, top, w, h = (a.value for a in v)
	r = wt.RECT()
	user32.GetWindowRect(wt.HWND(hwnd), ctypes.byref(r))  # 捲到文件區外面的部分不算
	x0, y0, x1, y1 = max(left, r.left), max(top, r.top), min(left + w, r.right), min(top + h, r.bottom)
	return [(x0, y0, x1 - x0, y1 - y0)] if x1 > x0 and y1 > y0 else []


def _maths(rng):
	maths = rng.OMaths
	return [maths.Item(i) for i in range(1, min(maths.Count, 200) + 1)]


def _whole(para, om):
	"""這一段是不是只有這個數學式。"""
	a, b, start, end = para.Start, para.End, om.Start, om.End
	if a >= start and b - 1 <= end:
		return True
	doc = para.Document
	rest = (doc.Range(a, start).Text or "" if start > a else "") + (doc.Range(end, b).Text or "" if b > end else "")
	return not rest.strip("\r\n\x07 \u3000\xa0")


def _found(window, om):
	rng = om.Range
	rects = _rects(window, rng)
	return Found(window, rng, toMathMl(window[0].Application, rng), rects)


def atPoint(x, y, whole=False):
	"""畫面上這一點的數學式。whole：那一段只有這個數學式才算（一行一行往下念時，句子裡夾的不算）。"""
	hwnd = docWindowAt(x, y)
	if not hwnd:
		return None
	try:
		window = _window(hwnd)
		rng = window[0].RangeFromPoint(x, y)
		if rng is None:
			return None
		para = rng.Paragraphs.Item(1).Range
		for om in _maths(para):
			for left, top, w, h in _rects(window, om.Range):
				if left - 2 <= x < left + w + 2 and top - 2 <= y < top + h + 2:
					return _found(window, om) if not whole or _whole(para, om.Range) else None
	except ERRORS:
		log.debug("no math at point", exc_info=True)
	return None


def atCaret():
	"""游標所在的數學式（游標在裡面、緊接在前後，或那一段只有這個數學式）。"""
	info = _GUITHREADINFO(cbSize=ctypes.sizeof(_GUITHREADINFO))
	if not user32.GetGUIThreadInfo(0, ctypes.byref(info)) or not info.hwndFocus or not _isDoc(info.hwndFocus):
		return None
	try:
		window = _window(info.hwndFocus)
		sel = window[0].Selection
		para = sel.Paragraphs.Item(1).Range
		at = sel.Start
		for om in _maths(para):
			r = om.Range
			if r.Start <= at <= r.End or _whole(para, r):
				return _found(window, om)
	except ERRORS:
		log.debug("no math at caret", exc_info=True)
	return None


class _GUITHREADINFO(ctypes.Structure):
	_fields_ = [
		("cbSize", wt.DWORD), ("flags", wt.DWORD), ("hwndActive", wt.HWND), ("hwndFocus", wt.HWND),
		("hwndCapture", wt.HWND), ("hwndMenuOwner", wt.HWND), ("hwndMoveSize", wt.HWND), ("hwndCaret", wt.HWND),
		("rcCaret", wt.RECT),
	]


def ommlOf(xml):
	"""WordOpenXML 裡的數學式，補上命名空間（單獨拿出來才讀得懂）；沒有就是 None。"""
	m = _OMML.search(xml or "")
	if not m:
		return None
	return re.sub(r"^<m:(oMathPara|oMath)\b", lambda g: f"<m:{g[1]} {OMML_NS}", m[0], count=1)


def _dom():
	d = comtypes.client.CreateObject("MSXML2.DOMDocument.6.0", dynamic=True)
	setattr(d, "async", False)
	return d


def toMathMl(app, rng):
	omml = ommlOf(rng.WordOpenXML)
	if not omml:
		raise ValueError("no OMML in range")
	src = _dom()
	if not src.loadXML(omml):
		raise ValueError("cannot parse OMML")
	path = os.path.join(app.Path, "OMML2MML.XSL")
	xsl = _xsl.get(path)
	if xsl is None:
		xsl = _dom()
		xsl.setProperty("AllowXsltScript", True)
		if not xsl.load(path):
			raise ValueError("cannot load " + path)
		_xsl[path] = xsl
	mml = re.sub(r"^<\?xml[^>]*\?>", "", src.transformNode(xsl)).strip()
	# 沒有分數線（二項式係數）寫成 0pt，MathCAT 只認 0
	return mml.replace('linethickness="0pt"', 'linethickness="0"')
