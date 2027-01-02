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
import time
from ctypes import wintypes as wt

import comtypes
import comtypes.automation
import comtypes.client
import comtypes.client.dynamic

import eqfield
import language
import mathspeech
import superscript
import symbolfont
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
	"""一個數學式。mathml；rects：在畫面上的位置；window、range：之後再量位置用；lang：旁邊的字是什麼語言。"""

	def __init__(self, window, rng, mathml, rects, lang="zh"):
		self.window, self.range, self.mathml, self.rects, self.lang = window, rng, mathml, rects, lang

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
	if not mathml:
		return None
	try:
		lang = _langOf(rng.Paragraphs.Item(1).Range.Text)
	except ERRORS:
		lang = "zh"
	return Found(window, rng, mathml, _rects(window, rng), lang)


def _langOf(text):
	"""這一段是什麼語言。欄位代碼（EMBED Equation…）不算字。"""
	text = text or ""
	while True:
		less = _CODE.sub(" ", text)
		if less == text:
			return language.of(text)
		text = less


_CODE = re.compile("\x13[^\x13\x14\x15]*\x14?|\x15")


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
	ns = OMML_NS
	# 格式設定裡可能有別的命名空間（修訂紀錄、新版 Word 的效果）：轉換用不到，有宣告就讀得懂
	for p in sorted(set(re.findall(r"[<\s](\w+):\w+(?=[\s=/>])", m[0]))):
		if p not in ("xml", "xmlns") and f"xmlns:{p}=" not in ns + m[0]:
			ns += f' xmlns:{p}="urn:{p}"'
	return re.sub(r"^<m:(oMathPara|oMath)\b", lambda g: f"<m:{g[1]} {ns}", m[0], count=1)


def _dom():
	d = comtypes.client.CreateObject("MSXML2.DOMDocument.6.0", dynamic=True)
	setattr(d, "async", False)
	return d


def toMathMl(app, rng):
	return _transform(app, ommlOf(rng.WordOpenXML))


def _transform(app, omml):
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


# ---- 一行字裡夾的數學式 ----
class _Item:
	"""從 Word 的第 start 到 end 個位置，念成 text；mathml 是 None 就不是數學式（題號、圈號、注音）。"""

	def __init__(self, start, end, text, mathml=None):
		self.start, self.end, self.text, self.mathml = start, end, text, mathml


def withScripts(hwnd, tp, rng, text, spans=()):
	"""用「上標」「下標」格式打的次方、單位、化學式（x²）：換成念法。回傳 (字, spans, where)，沒有就是 None。"""
	if not text or not _isDoc(hwnd):
		return None
	start = rng.CompareEndpoints(0, tp.DocumentRange, 0)
	stop = start - rng.CompareEndpoints(0, rng, 1)
	if stop <= start:
		return None
	got = superscript.forRange(_window(hwnd)[0].Document.Range(start, stop), text, spans)
	return _foreignScripts(text, spans, got) if got else None


def _foreignScripts(text, spans, got):
	"""英文、其他語言裡的上標、下標：大字照樣縮小抬高，念的照原本的字，不插中文「的平方」。"""
	keep = language.foreign(language.mask(text, [(a, b) for a, b, _m in spans]))
	if not keep:
		return got
	said, marks, where = got
	out, new, at, p = [], [], [], 0
	for a, b, m in marks + [(len(said), len(said), None)]:
		out += said[p:a]
		at += where[p:a]
		raw = said[a:b]
		i = where[a] if a < len(where) else len(text)
		if isinstance(m, tuple) and any(x <= i < y for x, y in keep):
			raw = "".join(c for c, _v in m)
			at += range(i, i + len(raw))
		else:
			at += where[a:b]
		if m is not None:
			new.append((len(out), len(out) + len(raw), m))
		out += raw
		p = b
	return "".join(out), new, at


class _Para:
	"""一段裡的數學式和題號。"""

	def __init__(self, doc, para):
		self.doc, self.para, self.at = doc, para, time.monotonic()
		self.items, self._xml, self._marks = [], None, None
		self.lang = _langOf(para.text)
		rng = doc.Range(para.start, para.end)
		count = rng.OMaths.Count
		self.omml = count > 0
		outer = [f for f in para.fields if f.end and _shown(para, f)]
		oles = [f for f in outer if _EMBED.match(f.code)]
		eqs = [f for f in outer if symbolfont.isEq(f.code)]
		maths = [f for f in eqs if eqfield.toText(f.code) is None]
		self.any = bool(count or oles or maths)
		if not self.any:
			return
		if count:
			omml = _OMATH.findall(self.xml())
			for i in range(1, min(count, MAX) + 1):
				r = rng.OMaths.Item(i).Range
				whole = ommlOf(omml[i - 1]) if len(omml) == count else None
				self._math(r.Start, r.End, lambda: _transform(r.Application, whole) if whole else toMathMl(r.Application, r))
		if oles:
			data = self._oles()
			for i, f in enumerate(oles[:MAX]):
				self._math(f.start, f.end, lambda: _oleMath(data[i] if len(data) == len(oles) else doc.Range(f.start, f.end).WordOpenXML))
		for f in eqs:
			if f in maths:
				self._math(f.start, f.end, _eq(doc.Range(f.start, f.end).Fields.Item(1))[1])
			else:
				text = eqfield.toText(f.code)
				if f.code.count("(") != f.code.count(")"):
					text = symbolfont.fieldSymbols(doc.Range(f.start, f.end).WordOpenXML) or text
				self.items.append(_Item(f.start, f.end, text))
		for a, b in getattr(para, "codes", ()):
			self.items.append(_Item(a, b, ""))
		shapes = rng.InlineShapes
		if shapes.Count != len(oles):  # 圖片：Range.Text 給的是「/」，不念
			for i in range(1, min(shapes.Count, MAX) + 1):
				r = shapes.Item(i).Range
				a, b = r.Start, r.End
				if not any(f.start <= a < f.end for f in outer):
					self.items.append(_Item(a, b, ""))
		self.items.sort(key=lambda i: i.start)

	def xml(self):
		if self._xml is None:
			try:
				self._xml = self.doc.Range(self.para.start, self.para.end).WordOpenXML
			except ERRORS:  # 段落裡有 Word 自己寫不出來的圖
				self._xml = ""
		return self._xml

	def _math(self, start, end, convert):
		try:
			mathml = convert()
		except Exception:  # 檔案裡的資料什麼都可能有
			log.info("cannot convert an equation", exc_info=True)
			mathml = None
		self.items.append(_Item(start, end, mathml and mathspeech.speech(mathml, self.lang) or "數學式", mathml))

	def _oles(self):
		"""這一段每個數學式物件的資料，照順序。一次問 Word，不用一個一個問。"""
		xml = self.xml()
		target = dict((i, t) for t, i in _REL.findall(xml))
		target.update((i, t) for i, t in _REL2.findall(xml))
		return [dict(_PARTS.findall(xml)).get("/word/" + target.get(i, ""), "") for i in _oleIds(xml)]

	def text(self, a, b):
		"""不是數學式的一段字，符號補好。"""
		if a >= b:
			return ""
		exact = self.para.exact and not self.omml
		text = self.para.part(a, b)[0] if exact else self.doc.Range(a, b).Text or ""
		if "(" in text and "<w:sym " in self.xml():
			if exact:
				if self._marks is None:
					self._marks = symbolfont.parens(self.xml())
				whole = self.para.part(self.para.start, self.para.end)[0]
				skip = self.para.part(self.para.start, a)[0].count("(")
				marks = self._marks[skip:] if len(self._marks) == whole.count("(") else []
			else:
				marks = symbolfont.marksFor(self.doc.Range(a, b))
				marks = marks if len(marks) == text.count("(") else []
			it = iter(marks)
			text = re.sub(r"\(", lambda m: next(it, None) or "(", text)
		return _HIDDEN.sub("", text)


_EMBED = re.compile(r"\s*EMBED\s+Equation\.(DSMT|3)", re.I)
_OMATH = re.compile(r"<m:oMath(?:>|\s[^>]*>).*?</m:oMath>", re.S)
_OLEOBJECT = re.compile(r"<o:OLEObject\b[^>]*>")
_REL = re.compile(r'<Relationship\b[^>]*?Target="([^"]*)"[^>]*?\bId="([^"]*)"')
_REL2 = re.compile(r'<Relationship\b[^>]*?\bId="([^"]*)"[^>]*?Target="([^"]*)"')
_PARTS = re.compile(r'<pkg:part pkg:name="(/word/embeddings/[^"]+)"[^>]*>\s*<pkg:binaryData>(.*?)</pkg:binaryData>', re.S)
_HIDDEN = re.compile("[\x00-\x08\x0e-\x1d\x1f]")
_paras = {}  # (視窗, 開頭, 整段的字) → _Para：滑鼠停著、換行時同一段會問很多次
KEEP_S = 30


def _oleIds(xml):
	"""每個數學式物件的關聯代號，照順序。"""
	out = []
	for t in _OLEOBJECT.findall(xml):
		prog, rid = re.search(r'ProgID="([^"]*)"', t), re.search(r'r:id="([^"]*)"', t)
		if prog and prog[1].startswith(PROG_IDS):
			out.append(rid[1] if rid else "")
	return out


def _oleMath(data):
	"""data：base64，或 WordOpenXML。"""
	for part in _OLE.findall(data) if data.lstrip()[:1] == "<" else [data]:
		native = cfb.read_streams(base64.b64decode(part)).get("Equation Native")
		if native:
			return tomathml.fromEquationNative(native)
	return None


def _paraOf(doc, hwnd, para):
	key = hwnd, para.start, para.text, mathspeech.capitals  # 念不念「大寫」改了要重念
	got = _paras.get(key)
	if got is None or time.monotonic() - got.at > KEEP_S:
		if len(_paras) > 40:
			_paras.clear()
		got = _paras[key] = _Para(doc, para)
	return got


def _shown(para, f):
	"""最外層的欄位，或包在一般欄位（QUOTE、超連結）結果裡的。"""
	while f.parent:
		p = f.parent
		if symbolfont.isEq(p.code) or _EMBED.match(p.code):
			return False
		before = para.text[p.start - para.start + 1:f.start - para.start]
		while True:
			inner = _INNER.sub("", before)
			if inner == before:
				break
			before = inner
		if "\x14" not in before:
			return False  # 在欄位代碼裡
		f = p
	return True


_INNER = re.compile("\x13[^\x13\x15]*\x15")


def _looseParagraph(doc, pos):
	"""字數跟位置對不起來的一段（有 Word 數學式時常常這樣）：欄位的位置一個一個問，字另外拿。"""
	rng = doc.Range(pos, pos)
	rng.Expand(4)  # wdParagraph
	para = symbolfont.Paragraph(rng.Start, "", False)
	para.text, para.end = rng.Text or "", rng.End
	fields, last, codeEnd, para.codes = rng.Fields, 0, 0, []
	for i in range(1, min(fields.Count, MAX) + 1):
		field = fields.Item(i)
		f = symbolfont.Field(field.Code.Start - 1, None)
		if f.start < max(last, codeEnd):
			continue  # 算式欄位裡、欄位代碼裡的欄位；包在別的欄位結果裡的照樣看得到
		f.end = field.Code.End + 1
		try:
			result = field.Result
			if result.End > result.Start:
				f.end = result.End + 1
		except ERRORS:
			pass
		f.code = field.Code.Text or ""
		if not symbolfont.isEq(f.code) and not _EMBED.match(f.code):
			codeEnd = field.Code.End + 1
			para.codes.append((f.start, codeEnd))  # 欄位代碼不念，只念結果
		else:
			last = f.end
		para.fields.append(f)
	return para


def lineText(hwnd, tp, rng, text, whole=True):
	"""Word 文件區的一段字，裡面有數學式的話：(字，數學式是念法, [(從第幾個字, 到第幾個字, MathML)])。
	沒有數學式、對不起來：None。text：UI Automation 給的字（自動編號只有它有）。
	whole=False：範圍結束在數學式裡面的話，那個數學式不算（量游標前面有幾個字用的）。"""
	if not _isDoc(hwnd):
		return None
	window = _window(hwnd)[0]
	info = _Info(tp, window, hwnd)
	start = rng.CompareEndpoints(0, tp.DocumentRange, 0)
	stop = start - rng.CompareEndpoints(0, rng, 1)
	out, spans, found, p = "", [], False, start
	for _i in range(40):
		if p >= stop:
			break
		para = symbolfont.paragraphAt(info, p) or _looseParagraph(window.Document, p)
		got = _paraOf(window.Document, hwnd, para)
		end = min(stop, para.end)
		if p == para.start and got.any:
			number = window.Document.Range(p, p).ListFormat.ListString or ""
			if number and (p > start or text.startswith(number)):
				rest = text[len(number):] if p == start else " "
				out += number + rest[:len(rest) - len(rest.lstrip())]
		for item in got.items:
			if item.end <= p or item.start >= end:
				continue
			if item.start < p and not (p == start and item.end >= stop):
				p = item.end  # 很長的數學式折到這一行的後半：念法在上一行
				continue
			out += got.text(p, item.start)
			if item.mathml:
				found = True
				if not whole and item.end > stop:
					return out + " " * bool(out and not out[-1].isspace()), spans
				if out and not out[-1].isspace():
					out += " "
				spans.append((len(out), len(out) + len(item.text), item.mathml))
			out += item.text
			p = item.end
			if item.mathml and p < end:
				out += " "
		out += got.text(p, end)
		p = para.end
	if p < stop or not found:
		return None
	return out, spans


class _Info:
	"""symbolfont 要的樣子：obj.UIATextPattern、obj.WinwordWindowObject。"""

	def __init__(self, tp, window, hwnd):
		self.obj, self.windowHandle = self, hwnd
		self.UIATextPattern, self.WinwordWindowObject = tp, window


def fillSymbols(hwnd, tp, rng, text):
	"""Word 文件區的一段字：漏掉或給錯的符號補好。tp：文件區的 TextPattern。"""
	if not _isDoc(hwnd):
		return text
	return symbolfont._uiaFill(_Info(tp, _window(hwnd)[0], hwnd), rng, text, 0, 1)
