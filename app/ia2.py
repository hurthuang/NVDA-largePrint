# IAccessible2 的 IAccessibleText：LibreOffice 這類程式的文字沒有 UI Automation 的 TextPattern
# （段落在 UIA 裡只是一個沒有名稱的元件），要從 MSAA 的 IAccessible 用 QueryService 拿 IAccessibleText，
# 才讀得到游標位置、一行的字、每個字在螢幕上的位置。NVDA 讀 LibreOffice 也是走這條路。
# 跨程序呼叫要的 proxy（ia2comproxy.dll）Windows 內建。
# 方法照 IDL 的順序宣告（只到用得到的 scrollSubstringTo），順序錯了會呼叫到別的方法。

import ctypes
from ctypes import POINTER, c_int, c_long

from comtypes import BSTR, COMMETHOD, GUID, HRESULT, IUnknown

BOUNDARY_LINE = 4
COORD_SCREEN = 0
SCROLL_TOP_EDGE, SCROLL_BOTTOM_EDGE = 0, 1


class IServiceProvider(IUnknown):
	_iid_ = GUID("{6D5140C1-7436-11CE-8034-00AA006009FA}")
	_methods_ = [
		COMMETHOD([], HRESULT, "QueryService",
			(["in"], POINTER(GUID), "guidService"),
			(["in"], POINTER(GUID), "riid"),
			(["out"], POINTER(POINTER(IUnknown)), "ppvObject")),
	]


def _offsets(name):
	return (["out"], POINTER(c_long), name)


class IAccessibleText(IUnknown):
	_iid_ = GUID("{24FD2FFB-3AAD-4a08-8335-A3AD89C0FB4B}")
	_methods_ = [
		COMMETHOD([], HRESULT, "addSelection", (["in"], c_long, "startOffset"), (["in"], c_long, "endOffset")),
		COMMETHOD([], HRESULT, "attributes", (["in"], c_long, "offset"), _offsets("startOffset"), _offsets("endOffset"),
			(["out"], POINTER(BSTR), "textAttributes")),
		COMMETHOD(["propget"], HRESULT, "caretOffset", (["out", "retval"], POINTER(c_long), "offset")),
		COMMETHOD([], HRESULT, "characterExtents", (["in"], c_long, "offset"), (["in"], c_int, "coordType"),
			_offsets("x"), _offsets("y"), _offsets("width"), _offsets("height")),
		COMMETHOD(["propget"], HRESULT, "nSelections", (["out", "retval"], POINTER(c_long), "n")),
		COMMETHOD([], HRESULT, "offsetAtPoint", (["in"], c_long, "x"), (["in"], c_long, "y"),
			(["in"], c_int, "coordType"), _offsets("offset")),
		COMMETHOD([], HRESULT, "selection", (["in"], c_long, "selectionIndex"), _offsets("startOffset"), _offsets("endOffset")),
		COMMETHOD([], HRESULT, "text", (["in"], c_long, "startOffset"), (["in"], c_long, "endOffset"),
			(["out"], POINTER(BSTR), "text")),
		COMMETHOD([], HRESULT, "textBeforeOffset", (["in"], c_long, "offset"), (["in"], c_int, "boundaryType"),
			_offsets("startOffset"), _offsets("endOffset"), (["out"], POINTER(BSTR), "text")),
		COMMETHOD([], HRESULT, "textAfterOffset", (["in"], c_long, "offset"), (["in"], c_int, "boundaryType"),
			_offsets("startOffset"), _offsets("endOffset"), (["out"], POINTER(BSTR), "text")),
		COMMETHOD([], HRESULT, "textAtOffset", (["in"], c_long, "offset"), (["in"], c_int, "boundaryType"),
			_offsets("startOffset"), _offsets("endOffset"), (["out"], POINTER(BSTR), "text")),
		COMMETHOD([], HRESULT, "removeSelection", (["in"], c_long, "selectionIndex")),
		COMMETHOD([], HRESULT, "setCaretOffset", (["in"], c_long, "offset")),
		COMMETHOD([], HRESULT, "setSelection", (["in"], c_long, "selectionIndex"), (["in"], c_long, "startOffset"),
			(["in"], c_long, "endOffset")),
		COMMETHOD(["propget"], HRESULT, "nCharacters", (["out", "retval"], POINTER(c_long), "n")),
		COMMETHOD([], HRESULT, "scrollSubstringTo", (["in"], c_long, "startIndex"), (["in"], c_long, "endIndex"),
			(["in"], c_int, "scrollType")),
	]


IID_IAccessible = GUID("{618736E0-3C3D-11CF-810C-00AA00389B71}")


def textOf(acc):
	"""MSAA 的 IAccessible → IAccessibleText；這個程式沒有 IAccessible2 就是 None。"""
	if not acc:
		return None
	try:
		sp = acc.QueryInterface(IServiceProvider)
		unk = sp.QueryService(ctypes.byref(IID_IAccessible), ctypes.byref(IAccessibleText._iid_))
		return unk.QueryInterface(IAccessibleText) if unk else None
	except Exception:
		return None


def lineAt(t, off, paragraph=False):
	"""off 所在的那一行（paragraph：整段）：(開頭, 結尾, 字)。"""
	n = t.nCharacters
	if paragraph or n == 0:
		return 0, n, (t.text(0, n) if n else "") or ""
	start, end, text = t.textAtOffset(min(max(off, 0), n), BOUNDARY_LINE)
	if end <= start and off >= n and n > 0:
		# 段落最後面（游標在最後一個字後面）有的程式給空的：改用最後一個字那一行
		start, end, text = t.textAtOffset(n - 1, BOUNDARY_LINE)
	return start, end, text or ""


def rects(t, start, end):
	"""start～end 在螢幕上的位置（一行一個框）；量不到是 []。
	每個字都問一次太慢（跨程序）：一行只量第一個字和最後一個字。"""
	out = []
	end = min(end, t.nCharacters)
	off = start
	for _i in range(200):
		if off >= end:
			break
		try:
			ls, le, _text = t.textAtOffset(off, BOUNDARY_LINE)
		except Exception:
			break
		le = min(max(le, off + 1), end)
		box = None
		for o in (max(ls, off), le - 1):
			try:
				x, y, w, h = t.characterExtents(o, COORD_SCREEN)
			except Exception:
				continue
			if h <= 1:
				continue
			box = [x, y, x + w, y + h] if box is None else [
				min(box[0], x), min(box[1], y), max(box[2], x + w), max(box[3], y + h)]
		if box:
			out.append((box[0], box[1], max(2, box[2] - box[0]), box[3] - box[1]))
		off = le
	return out


def caretRect(t, off):
	"""游標本身的位置（空白行量不到一行的範圍時用）。"""
	try:
		x, y, w, h = t.characterExtents(off, COORD_SCREEN)
	except Exception:
		return []
	return [(x, y, max(2, w), h)] if h > 0 else []
