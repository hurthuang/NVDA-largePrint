"""Word 裡的數學式：滑鼠指的、游標所在的那一個，轉成 MathML，還有它在畫面上的位置。

UI Automation 只給 Word 自己的念法（「平方根 方格陰影」），位置也只有中間那一條，
所以改問 Word 的物件模型。OMML 用 Office 自己附的 OMML2MML.XSL 轉（做法跟 nemethWord 的 wordMath.py 一樣）。
MathType、Microsoft 方程式 3.0 讀物件裡的 MTEF（mtconv），EQ 欄位讀欄位碼（eqfield）：這兩份是從 nemethWord 原樣複製來的，
要改先改 nemethWord 再複製過來。不用裝 MathType。
只在抓字的執行緒用；Word 沒回應、版本太舊、沒有數學式：都回傳 None，照原本的方式讀。
"""

import base64
import ctypes
import logging
import os
import re
from ctypes import wintypes as wt

import comtypes
import comtypes.automation
import comtypes.client
import comtypes.client.dynamic

import eqfield
from mtconv import cfb, tomathml

log = logging.getLogger("largePrint.wordmath")
user32 = ctypes.WinDLL("user32")  # 自己的一份：ctypes.windll 是共用的，別的模組宣告的參數型別會衝突
DOC_CLASS = "_WwG"  # Word 的文件區
OBJID_NATIVEOM = 0xFFFFFFF0
OMML_NS = 'xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math" xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
_OMML = re.compile(r"<m:oMathPara\b.*?</m:oMathPara>|<m:oMath\b.*?</m:oMath>", re.S)
_OLE = re.compile(r'<pkg:part pkg:name="/word/embeddings/[^"]+"[^>]*>\s*<pkg:binaryData>(.*?)</pkg:binaryData>', re.S)
PROG_IDS = ("Equation.DSMT", "Equation.3")  # MathType、Microsoft 方程式 3.0
FIELD_EQ = 49  # wdFieldExpression
MAX = 200  # 一段最多看幾個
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


def _maths(para):
	"""這一段裡可能是數學式的：(範圍, 轉成 MathML 的函式)。不是數學式的，函式傳回 None（圖片、注音欄位）。"""
	for c, make in ((para.OMaths, _omml), (para.InlineShapes, _ole), (para.Fields, _eq)):
		for i in range(1, min(c.Count, MAX) + 1):
			try:
				yield make(c.Item(i))
			except ERRORS:
				log.debug("cannot look at an equation", exc_info=True)


def _omml(om):
	rng = om.Range
	return rng, lambda: toMathMl(rng.Application, rng)


def _ole(shape):
	rng = shape.Range

	def convert():
		try:
			if not shape.OLEFormat.ProgID.startswith(PROG_IDS):
				return None
		except ERRORS:
			return None  # 圖片
		for m in _OLE.finditer(rng.WordOpenXML):
			native = cfb.read_streams(base64.b64decode(m[1])).get("Equation Native")
			if native:
				return tomathml.fromEquationNative(native)
		return None

	return rng, convert


def _eq(field):
	code = field.Code
	rng = code.Document.Range(max(code.Start - 1, 0), code.End + 1)  # 連欄位的頭尾

	def convert():
		if field.Type != FIELD_EQ:
			return None
		latex = eqfield.toLatex(_codeWithScripts(code))  # 欄位裡再包欄位：外層的先找到，已經含裡面的
		return eqfield.toMathMl(latex) if latex else None

	return rng, convert


def _codeWithScripts(code):
	"""EQ 欄位碼；用 Word 上標／下標排的字包成 eqfield 的記號（同 nemethWord 的 codeWithScripts）。"""
	font = code.Font
	if not font.Superscript and not font.Subscript:
		return code.Text
	out, kind = [], None
	for i in range(1, code.Characters.Count + 1):
		ch = code.Characters.Item(i)
		t = ch.Text
		k = eqfield.SUP if ch.Font.Superscript else eqfield.SUB if ch.Font.Subscript else None
		if k != kind:
			if kind:
				out.append(eqfield.SCRIPT_END)
			kind = k if t.strip() else None
			if kind:
				out.append(kind)
		out.append(t)
	if kind:
		out.append(eqfield.SCRIPT_END)
	return "".join(out)


def _whole(para, rng):
	"""這一段是不是只有這個數學式。"""
	a, b, start, end = para.Start, para.End, rng.Start, rng.End
	if a >= start and b - 1 <= end:
		return True
	doc = para.Document
	rest = (doc.Range(a, start).Text or "" if start > a else "") + (doc.Range(end, b).Text or "" if b > end else "")
	return not rest.strip("\r\n\x07 \u3000\xa0")


def _found(window, rng, convert):
	"""不是數學式、轉不出來：None。"""
	try:
		mathml = convert()
	except Exception:  # 檔案裡的資料什麼都可能有：這一個讀不懂就照原本的方式讀
		log.info("cannot convert an equation", exc_info=True)
		return None
	return Found(window, rng, mathml, _rects(window, rng)) if mathml else None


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
		for r, convert in _maths(para):
			for left, top, w, h in _rects(window, r):
				if left - 2 <= x < left + w + 2 and top - 2 <= y < top + h + 2:
					found = _found(window, r, convert) if not whole or _whole(para, r) else None
					if found:
						return found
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
		for r, convert in _maths(para):
			if r.Start <= at <= r.End or _whole(para, r):
				found = _found(window, r, convert)
				if found:
					return found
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
