# 大字視窗：排版、分頁、放的位置、畫字。不能 import NVDA 的東西（獨立 app 也用）。
# 用的那一邊（host）要先 setHost(host)，host 要有：
#   conf()：設定（dict 一樣用 c["fontSize"]，鍵跟附加元件的設定一樣）
#   currentView()：(內容, 句數, 角色狀態位置資訊, 游標位置)
#   pageIndex、_jumpToCaret：第幾頁、要不要翻到游標那一頁
#   _recentMouse()：最近在用滑鼠就傳回 (x, y)，不然 None
#   composing()、focusSpan()、focusPoint()：輸入法組字中、焦點的上下範圍、焦點的位置（沒有就 False／None）
#   gettext(s)：翻譯
#   fixedLines()：可以沒有。內容要固定幾行高（0＝照內容）。
#   mathPicture(內容, 字級, 顏色, 最寬, 最高)、mathWaiting()：可以沒有。內容是數學式時給畫好的圖，
#     "wait"＝還在畫（畫好 host 會再叫一次 update）、None＝照文字顯示
#   mathPictures([MathML], 字級, 顏色, 最寬, 最高)：可以沒有。文字夾數學式（mathtext.MathLine）時每個數學式的圖
#     （None＝畫不出來），或 "wait"

import bisect
import ctypes
import logging

import wx

from . import zhuyin
from .colours import schemeColours
from . import mathtext
from .text import locateCaret, wrapText


class _Log:
	"""NVDA 的 log 有 debugWarning；獨立 app 用 logging。附加元件會換成 NVDA 的 log。"""

	def __init__(self):
		self._l = logging.getLogger("largePrint")

	def debug(self, msg, *a, **k):
		self._l.debug(msg, *a, **k)

	def debugWarning(self, msg, *a, **k):
		self._l.warning(msg, *a, **k)


log = _Log()
_host = None


def setHost(host):
	global _host
	_host = host


def conf():
	return _host.conf()


def _(s):
	return _host.gettext(s) if _host else s


# 數學式的圖：最大的邊界、最多佔螢幕高度的幾 %、狀態列最大的字高
PIC_MARGIN = 24
PIC_HEIGHT = 70
PIC_STATUS = 48
DEFAULT_FACE = "Microsoft JhengHei"

GWL_EXSTYLE = -20
WS_EX_TRANSPARENT = 0x20
WS_EX_TOOLWINDOW = 0x80
WS_EX_LAYERED = 0x80000
WS_EX_NOACTIVATE = 0x08000000
LWA_ALPHA = 0x2
HWND_TOPMOST = -1
SWP_NOACTIVATE = 0x10

user32 = ctypes.windll.user32
user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.GetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int]
user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.SetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t]
user32.SetWindowPos.argtypes = [
	ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint,
]


def colors():
	bg, fg = schemeColours(conf())
	dim = tuple((a + b) // 2 for a, b in zip(bg, fg))
	return wx.Colour(*bg), wx.Colour(*fg), wx.Colour(*dim)


def _primaryDisplay():
	for i in range(wx.Display.GetCount()):
		if wx.Display(i).IsPrimary():
			return i
	return 0


def displayGeometry():
	"""大字要放在哪個螢幕（wx.Rect）。設定的螢幕不在了（拔掉外接螢幕）就用主螢幕。"""
	mode = conf()["display"]
	idx = -1
	try:
		if mode == "focus":
			pt = (_host._recentMouse() if _host else None) or (_host.focusPoint() if _host else None)
			if pt:
				idx = wx.Display.GetFromPoint(wx.Point(*pt))
		elif mode.isdigit() and 0 < int(mode) <= wx.Display.GetCount():
			idx = int(mode) - 1
	except Exception:
		log.debugWarning("largePrint: 找螢幕失敗", exc_info=True)
	if idx < 0:
		idx = _primaryDisplay()
	return wx.Display(idx).GetGeometry()


gdi32 = ctypes.windll.gdi32
gdi32.SetTextCharacterExtra.argtypes = [ctypes.c_void_p, ctypes.c_int]


def setCharSpacing(dc, px):
	"""每個字後面多空 px 像素（GDI 的 SetTextCharacterExtra：量字寬和畫字都算進去，游標、反白跟著對齊）。"""
	try:
		hdc = dc.GetHDC()
		if hdc:
			gdi32.SetTextCharacterExtra(hdc, int(px))
	except Exception:
		log.debugWarning("largePrint: 設定字距失敗", exc_info=True)


def zhuyinOn():
	"""設定開了注音，而且附的注音字型載入成功。"""
	return conf()["zhuyin"] and zhuyin.loadFont()


def makeFont(px, main=False):
	"""main：大字本文（開了注音就用注音字型）；狀態列用設定的字型。"""
	bold = conf()["bold"]
	face = zhuyin.FACE if main and zhuyinOn() else conf()["fontFace"]
	font = wx.Font(wx.FontInfo(wx.Size(0, px)).FaceName(face).Bold(bold))
	if not font.IsOk():
		font = wx.Font(wx.FontInfo(wx.Size(0, px)).FaceName(DEFAULT_FACE).Bold(bold))
	return font


class Script:
	"""上標、下標：照排版畫（縮小、抬高或放低），排版時跟數學式的圖一樣當成一個字。高度跟一般的字一樣，行距才不會忽大忽小。"""

	SMALL = 64  # 上下標的字是一般的字的百分之幾

	def __init__(self, dc, pieces, px, charPx):
		self.pieces, self.px, self.charPx = pieces, px, charPx
		self.widths = [self._font(dc, level, 1.0).GetTextExtent(s)[0] for s, level in pieces]
		self._font(dc, 0, 1.0)
		_w, self.height, self.depth = dc.GetFullTextExtent("國")[:3]

	def _font(self, dc, level, scale):
		part = self.SMALL if level else 100
		dc.SetFont(makeFont(max(8, round(self.px * part / 100 * scale)), main=True))
		setCharSpacing(dc, self.charPx * part // 100)
		return dc

	def GetWidth(self):
		return sum(self.widths)

	def GetHeight(self):
		return self.height

	def draw(self, dc, x, y, scale):
		for (s, level), w in zip(self.pieces, self.widths):
			# 上標的上緣跟一般的字一樣高；下標的下緣放在一般的字的下緣
			down = self.height * (102 - self.SMALL) // 100 if level < 0 else 0
			self._font(dc, level, scale).DrawText(s, x, y + down)
			x += w
		self._font(dc, 0, scale)


class BigTextFrame(wx.Frame):
	def __init__(self, plugin, title="Large Print"):
		super().__init__(
			None,
			title=title,
			style=wx.STAY_ON_TOP | wx.FRAME_NO_TASKBAR | wx.FRAME_TOOL_WINDOW | wx.BORDER_NONE,
		)
		self.plugin = plugin
		self.pageCount = 1
		self.pageLines = []
		self.layoutText, self.lines, self.perPage = None, [], 1
		self.status = ""
		self.info = ""
		self.caretPos = None  # (這一頁第幾行, 第幾個字)
		self.compMarks = []
		self.selMarks = []
		self.pageGlyphs = None  # 注音：每一行要換字形的字 {第幾個字: 字形編號}
		self._lastY = None
		self.statusPx = 16
		self.lineH = 0
		self.margin = 8
		self.pic = None  # 數學式的圖：有的話不畫字
		self.flow = None  # 文字夾數學式：mathtext.Flow
		self.pageStarts = [0]  # 每一頁從第幾行開始
		self.pageTops = []  # 這一頁每一行的 (高, 字的上緣多低)，只有文字夾數學式時用
		self.descent = 0
		self.statusH = 0
		self.fontPx = 0
		self.charPx = 0
		self.textH = 0
		self.geo = None  # 這次放在哪個螢幕
		self.atTop = False
		self.SetBackgroundStyle(wx.BG_STYLE_PAINT)
		self.Bind(wx.EVT_PAINT, self.onPaint)
		# NVDA 是 PerMonitorV2：視窗搬到縮放比例不同的螢幕（例如主螢幕 125%、外接螢幕 100%），
		# wx 會照比例改視窗大小，寬度就不滿整個螢幕。改完再設回要的大小。
		self._wantRect = None
		self._fontScale = (None, 1.0)  # (量的時候的字高, 畫字時字型要乘的倍數)
		if hasattr(wx, "EVT_DPI_CHANGED"):
			self.Bind(wx.EVT_DPI_CHANGED, self._onDpiChanged)
		hwnd = self.GetHandle()
		ex = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
		ex |= WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_LAYERED | WS_EX_NOACTIVATE
		user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, ex)
		user32.SetLayeredWindowAttributes(hwnd, 0, 255, LWA_ALPHA)
		self._alpha = 255

	def _applyRect(self):
		if self._wantRect:
			user32.SetWindowPos(self.GetHandle(), HWND_TOPMOST, *self._wantRect, SWP_NOACTIVATE)

	def _onDpiChanged(self, evt):
		evt.Skip()
		wx.CallAfter(self._applyRect)

	def _place(self, geo, h):
		"""依設定決定視窗的 y。"""
		mode = conf()["position"]
		top, bottom = geo.y, geo.y + geo.height - h
		if mode == "top":
			return top
		if mode == "bottom":
			return bottom
		if _host.composing() and self._lastY is not None:
			# 輸入法組字時游標位置不準，視窗留在原地不跳
			return min(max(top, self._lastY), bottom)
		mouse = self.plugin._recentMouse()
		mouseY = mouse[1] if mouse and geo.Contains(wx.Point(*mouse)) else None
		if mouseY is not None:
			# 跟隨滑鼠朗讀：避開滑鼠。沒擋到就不動，滑鼠進到視窗範圍才換到另一半（不然會跟著滑鼠跳來跳去）
			if self._lastY is not None and not (self._lastY <= mouseY < self._lastY + h):
				return min(max(top, self._lastY), bottom)
			self.atTop = mouseY > geo.y + geo.height // 2
			return top if self.atTop else bottom
		span = _host.focusSpan()
		if span and conf()["display"] != "focus":
			# 大字放在別的螢幕：焦點不在這個螢幕上就不用避開它
			pt = _host.focusPoint()
			if pt and not geo.Contains(wx.Point(*pt)):
				span = None
		if mode == "follow" and span:
			fTop, fBottom = span
			gap = max(4, self.margin // 2)
			if fBottom + gap + h <= geo.y + geo.height:
				return max(top, fBottom + gap)
			if fTop - gap - h >= geo.y:
				return fTop - gap - h
			# 上下都放不下：放在空間比較大的那邊
			return top if fTop - geo.y > geo.y + geo.height - fBottom else bottom
		if span:
			self.atTop = (span[0] + span[1]) // 2 > geo.y + geo.height // 2
		return top if self.atTop else bottom

	def locate(self, offset):
		"""原文第 offset 個字在第幾行第幾個字。"""
		if self.flow:
			return locateCaret(self.flow.disp, self.lines, self.flow.toDisp(offset))
		return locateCaret(self.layoutText, self.lines, offset)

	def pageText(self):
		"""這一頁要念的字（翻頁時用）：數學式是念法，不是畫面上的圖。"""
		if self.pageLines == [""]:
			return str(self.layoutText or "")  # 整段只有一個數學式：只有圖，沒有字
		text = ""
		for line in self.pageLines:
			if self.flow:
				line = self.flow.spoken(line)
			# 英文在行尾斷開的地方補回空格
			if text and text[-1].isascii() and text[-1].isalnum() and line[:1].isascii() and line[:1].isalnum():
				text += " "
			text += line
		return text

	def pageOf(self, line):
		"""第幾行在第幾頁。"""
		return max(0, bisect.bisect_right(self.pageStarts, line) - 1)

	def _marks(self, span, page):
		marks = []
		if not span or span[1] <= span[0]:
			return marks
		lines = self.lines
		a = self.locate(span[0])
		b = self.locate(span[1])
		if not (a and b):
			return marks
		for li in range(a[0], b[0] + 1):
			if self.pageOf(li) != page:
				continue
			c0 = a[1] if li == a[0] else 0
			c1 = b[1] if li == b[0] else len(lines[li])
			if c1 > c0:
				marks.append((li - self.pageStarts[page], c0, c1))
		return marks

	def update(self):
		"""重新排版、決定大小與位置，然後重畫。"""
		text, sentStatus, info, caret = self.plugin.currentView()
		self.info = info if conf()["structure"] == "status" else ""
		if not text and caret is None:
			self.Hide()
			return
		geo = self.geo = displayGeometry()
		size = conf()["fontSize"]
		self.fontPx = size
		self.margin = margin = max(8, size // 8)
		self.charPx = size * conf()["charSpacing"] // 100
		dc = wx.ScreenDC()
		pic = flow = None
		maths = mathtext.spansOf(text)
		if not hasattr(_host, "mathPictures"):
			maths = [m for m in maths if mathtext.isScript(m[2])]
		if maths and (caret is not None or isinstance(text, mathtext.MathLine)):
			# 文字夾數學式（或要畫游標）：每個數學式當成一個很寬的字排進去
			fg = "#%02x%02x%02x" % tuple(colors()[1].Get()[:3])
			mathMls = [m for _a, _b, m in maths if not mathtext.isScript(m)]
			pics = _host.mathPictures(mathMls, size, fg, geo.width - 2 * margin, geo.height * PIC_HEIGHT // 100) if mathMls else []
			if isinstance(pics, str):
				_host.mathWaiting()
				return
			pics = iter(pics)
			flow = mathtext.Flow(text, [Script(dc, m, size, self.charPx) if mathtext.isScript(m) else next(pics) for _a, _b, m in mathtext.spansOf(text)])
			if not flow.pics:
				flow = None
		elif hasattr(_host, "mathPicture"):
			# 最大的寬、高跟字級無關（不然放大時空間變少，圖反而縮小）。高度跟文字一樣：
			# 一行放不下「最多佔螢幕幾 %」時照樣放大，只是不超過螢幕的七成
			fg = "#%02x%02x%02x" % tuple(colors()[1].Get()[:3])
			pic = _host.mathPicture(text, size, fg, geo.width - 2 * PIC_MARGIN, geo.height * PIC_HEIGHT // 100)
			if isinstance(pic, str):
				_host.mathWaiting()
				return  # 先維持原本的畫面
		self.pic = pic
		self.flow = flow
		if pic:
			self.margin = margin = min(margin, PIC_MARGIN)
		dc.SetFont(makeFont(size, main=True))
		setCharSpacing(dc, self.charPx)
		self.textH = dc.GetTextExtent("國")[1]
		self.lineH = max(1, self.textH * conf()["lineSpacing"] // 100)
		compSpan = selSpan = None
		if isinstance(caret, tuple):
			parts = caret
			caret, compStart, compEnd = parts[:3]
			compSpan = (compStart, compEnd)
			selSpan = parts[3] if len(parts) > 3 else None
			cands = parts[4] if len(parts) > 4 else None
			if cands:
				# 候選字：只放選到的字附近、一行放得下的那幾個，選字移動時跟著捲動
				labels, si, offset = cands[:3]
				vertical = len(cands) > 3 and cands[3]
				if vertical:
					# 直排（跟微軟注音的選字框一樣，一個候選字一行）：放得下幾行就放幾個
					sep = "\n"
					dc.SetFont(makeFont(max(16, size // 3)))
					statusH = dc.GetTextExtent("國")[1]
					dc.SetFont(makeFont(size, main=True))
					setCharSpacing(dc, self.charPx)
					maxH = geo.height * conf()["heightPercent"] // 100
					head = text[:offset].rstrip("\n")
					headLines = len(wrapText(dc, head, geo.width - 2 * margin, keepSpaces=True)) if head else 0
					rows = max(1, (maxH - 2 * margin - statusH) // self.lineH - headLines)
					start = max(0, si - rows + 1)
					end = min(len(labels), start + rows)
				else:
					sep = "　"
					maxW = geo.width - 2 * margin

					def width(a, b):
						return dc.GetTextExtent(sep.join(labels[a:b]))[0]

					start = 0
					while start < si and width(start, si + 1) > maxW:
						start += 1
					end = si + 1
					while end < len(labels) and width(start, end + 1) <= maxW:
						end += 1
				flow = self.flow = None
				text = text[:offset] + sep.join(labels[start:end])
				s0 = offset + len(sep.join(labels[start:si])) + (1 if si > start else 0)
				selSpan = (s0, s0 + len(labels[si]))
		if pic:
			lines = [""]
		elif flow:
			self.descent = dc.GetFullTextExtent("國")[2]
			lines = wrapText(mathtext.Measure(dc, flow.pics), flow.disp, geo.width - 2 * margin, keepSpaces=caret is not None)
		else:
			lines = wrapText(dc, text, geo.width - 2 * margin, keepSpaces=caret is not None)
		self.statusPx = max(16, min(size // 3, PIC_STATUS) if pic else size // 3)
		dc.SetFont(makeFont(self.statusPx))
		setCharSpacing(dc, 0)  # 狀態列不加字距
		statusLineH = dc.GetTextExtent("國")[1]
		maxH = geo.height * conf()["heightPercent"] // 100
		perPage = max(1, (maxH - 2 * margin - statusLineH) // self.lineH)
		tops = [mathtext.lineMetrics(s, flow.pics, self.textH, self.descent, self.lineH) for s in lines] if flow else []
		# 一直加字的內容（自動產生的字幕）：固定幾行高，放不下就只留最後幾行，視窗才不會忽高忽低
		# （「最多佔螢幕幾 %」放不下這幾行時，最多用到半個螢幕）
		fixed = _host.fixedLines() if hasattr(_host, "fixedLines") else 0
		if fixed:
			room = (max(maxH, geo.height // 2) - 2 * margin - statusLineH) // self.lineH
			fixed = perPage = max(1, min(fixed, room))
			lines = lines[-fixed:]
		if flow:
			starts = mathtext.paginate([t[0] for t in tops], maxH - 2 * margin - statusLineH)
		else:
			starts = list(range(0, len(lines), perPage)) or [0]
		self.pageStarts = starts
		pages = [lines[a:b] for a, b in zip(starts, starts[1:] + [len(lines)])]
		self.pageCount = len(pages)
		# 跟著語音自動翻頁時，用這次的斷行找念到的字在第幾頁
		self.layoutText, self.lines = text, lines
		page = self.plugin.pageIndex
		loc = self.locate(caret) if caret is not None else None
		if loc and self.plugin._jumpToCaret:
			# 編輯區那一行很長時，翻到游標所在的那一頁
			page = self.pageOf(loc[0])
		self.plugin._jumpToCaret = False
		if page < 0 or page >= len(pages):
			page = len(pages) - 1 if page < 0 else 0
		self.plugin.pageIndex = page
		self.pageLines = pages[page]
		self.pageTops = tops[starts[page] : starts[page] + len(self.pageLines)]
		self.pageGlyphs = self._glyphs(lines, starts[page], len(self.pageLines)) if zhuyinOn() else None
		self.caretPos = None
		if loc and self.pageOf(loc[0]) == page:
			self.caretPos = (loc[0] - starts[page], loc[1])
		# 組字中的字畫底線、選到的候選字反白：[(這一頁第幾行, 從第幾個字, 到第幾個字)]
		self.compMarks = self._marks(compSpan, page)
		self.selMarks = self._marks(selSpan, page)
		parts = [s for s in (sentStatus, _("page {page}/{count}").format(page=page + 1, count=len(pages)) if len(pages) > 1 else "") if s]
		self.status = "　".join(parts)
		# 狀態列一直留著：組字的注音、角色資訊一下有一下沒有時，視窗高度才不會跟著變
		self.statusH = statusLineH
		# 同一句各頁高度一樣，翻頁時視窗不跳
		if pic:
			h = pic.GetHeight()
		elif flow:
			h = max(sum(t[0] for t in tops[a:b]) for a, b in zip(starts, starts[1:] + [len(lines)]))
		else:
			h = (fixed or min(len(lines), perPage)) * self.lineH
		h += 2 * margin + self.statusH
		y = self._lastY = self._place(geo, h)
		alpha = 255 * min(100, max(50, conf()["opacity"])) // 100
		if alpha != self._alpha:
			# 整個視窗（底色和字）一起半透明，看得到後面的畫面
			user32.SetLayeredWindowAttributes(self.GetHandle(), 0, alpha, LWA_ALPHA)
			self._alpha = alpha
		self._wantRect = (geo.x, y, geo.width, h)
		self._applyRect()
		if tuple(self.GetRect()) != self._wantRect:
			# 搬到縮放比例不同的螢幕時，wx 在 SetWindowPos 裡就照比例改了視窗大小：再設一次
			self._applyRect()
		if not self.IsShown():
			self.ShowWithoutActivating()
		self.Refresh()

	@staticmethod
	def _glyphs(lines, first, n):
		"""注音：這一頁每一行的破音字要畫哪個字形。前後行各帶幾個字當上下文（詞可能被斷行切開）。"""
		out = []
		for li in range(first, first + n):
			prev = lines[li - 1][-6:] if li > 0 else ""
			nxt = lines[li + 1][:6] if li + 1 < len(lines) else ""
			line = lines[li]
			g = zhuyin.glyphs(prev + line + nxt)
			out.append({p - len(prev): v for p, v in g.items() if len(prev) <= p < len(prev) + len(line)})
		return out

	def _drawRun(self, dc, line, li, c0, c1, m, y):
		"""畫這一頁第 li 行的 line[c0:c1]（m 是行首的 x）。開了注音時，破音字改畫對應讀音的字形。"""
		if self.flow:
			# 一段字、一個數學式輪流畫
			D, pics, at = mathtext.Measure(dc, self.flow.pics), self.flow.pics, c0
			for s, pic in D.runs(line[c0:c1]):
				x = m + D.GetTextExtent(line[:at])[0]
				if isinstance(pic, Script):
					pic.draw(dc, x, y, self._fontScale[1])
				elif pic:
					dc.DrawBitmap(pic, x, y + self.textH - self.descent - (pic.GetHeight() - pic.depth), True)
				else:
					self._drawText(dc, line, li, at, at + len(s), x, y)
				at += len(s)
			return
		self._drawText(dc, line, li, c0, c1, m + dc.GetTextExtent(line[:c0])[0], y)

	def _drawText(self, dc, line, li, c0, c1, m, y):
		"""畫沒有數學式的一段字，m 是 line[c0] 的 x。"""
		g = self.pageGlyphs[li] if self.pageGlyphs and li < len(self.pageGlyphs) else None
		pts = sorted(p for p in g if c0 <= p < c1) if g else []
		if not pts:
			dc.DrawText(line[c0:c1], m, y)
			return
		colour = dc.GetTextForeground()
		start = c0
		for p in pts:
			if p > start:
				dc.DrawText(line[start:p], m + dc.GetTextExtent(line[c0:start])[0], y)
			x = m + dc.GetTextExtent(line[c0:p])[0]
			if not zhuyin.drawGlyph(dc, g[p], x, y, colour):
				dc.DrawText(line[p], x, y)
			start = p + 1
		if start < c1:
			dc.DrawText(line[start:c1], m + dc.GetTextExtent(line[c0:start])[0], y)

	def _paintScale(self, dc):
		"""畫字時字型要乘的倍數。NVDA 是 PerMonitorV2，wx 在縮放比例跟主螢幕不同的螢幕上畫字時，
		會照比例把字型縮放（主螢幕 125%、外接 100% 時字只剩 80%），排版卻是照設定的大小量的，
		字就變小、右邊空一大塊。畫之前量一下字高，跟排版時不一樣就把字型調回來。"""
		dpi = self.GetDPI().y if hasattr(self, "GetDPI") else 0
		key = (dpi, self.fontPx, self.textH)
		if self._fontScale[0] == key:
			return self._fontScale[1]
		scale = 1.0
		try:
			dc.SetFont(makeFont(self.fontPx, main=True))
			setCharSpacing(dc, 0)
			got = dc.GetTextExtent("國")[1]
			if got and self.textH and abs(got - self.textH) > 1:
				scale = self.textH / got
				log.debug("largePrint: font scaled by wx on this display (dpi=%s): measured %s, drawn %s; correcting x%.3f" % (dpi, self.textH, got, scale))
		except Exception:
			log.debugWarning("largePrint: 量字高失敗", exc_info=True)
		self._fontScale = (key, scale)
		return scale

	def onPaint(self, evt):
		dc = wx.AutoBufferedPaintDC(self)
		bg, fg, dim = colors()
		w, h = self.GetClientSize()
		dc.SetBackground(wx.Brush(bg))
		dc.Clear()
		m = self.margin
		scale = self._paintScale(dc)
		if self.status or self.info:
			dc.SetFont(makeFont(round(self.statusPx * scale)))
			setCharSpacing(dc, 0)
			dc.SetTextForeground(dim)
			sw = 0
			if self.status:
				sw = dc.GetTextExtent(self.status)[0]
				dc.DrawText(self.status, w - m - sw, m // 2)
			if self.info:
				# 左邊放角色狀態位置資訊，太長就截掉
				room = w - 2 * m - (sw + self.statusPx if sw else 0)
				info = self.info
				if dc.GetTextExtent(info)[0] > room:
					while info and dc.GetTextExtent(info + "…")[0] > room:
						info = info[:-1]
					info += "…"
				dc.DrawText(info, m, m // 2)
		if self.pic:
			dc.DrawBitmap(self.pic, m, m + self.statusH, True)
			return
		dc.SetFont(makeFont(round(self.fontPx * scale), main=True))
		setCharSpacing(dc, self.charPx)
		dc.SetTextForeground(fg)
		# 字本身的高度（行距加大時，底線、行尾游標貼著字，不是貼著整行）
		textBottom = min(self.lineH, self.textH * 115 // 100)
		top = m + self.statusH
		D = mathtext.Measure(dc, self.flow.pics) if self.flow else dc
		for i, line in enumerate(self.pageLines):
			rowH, down = self.pageTops[i] if self.flow else (self.lineH, 0)
			y = top + down  # 這一行的字的上緣（有高的數學式時字要往下移）
			self._drawRun(dc, line, i, 0, len(line), m, y)
			for li, c0, c1 in self.selMarks:
				if li == i:
					# 選到的候選字：反白
					x0 = m + D.GetTextExtent(line[:c0])[0]
					seg = line[c0:c1]
					sw, sh = D.GetTextExtent(seg)
					dc.SetPen(wx.TRANSPARENT_PEN)
					dc.SetBrush(wx.Brush(fg))
					dc.DrawRectangle(x0, y, sw, sh)
					dc.SetTextForeground(bg)
					self._drawRun(dc, line, i, c0, c1, m, y)
					dc.SetTextForeground(fg)
			for li, c0, c1 in self.compMarks:
				if li == i:
					# 組字中（還沒送出）的字畫底線
					x0 = m + D.GetTextExtent(line[:c0])[0]
					x1 = m + D.GetTextExtent(line[:c1])[0]
					th = max(2, self.fontPx // 16)
					dc.SetPen(wx.TRANSPARENT_PEN)
					dc.SetBrush(wx.Brush(fg))
					dc.DrawRectangle(x0, y + textBottom - th, x1 - x0, th)
			if self.caretPos and self.caretPos[0] == i:
				# 游標的字：反白（底色、字色對調）；游標在行尾就畫一條直線
				ci = self.caretPos[1]
				x = m + D.GetTextExtent(line[:ci])[0]
				if self.flow and ci < len(line) and line[ci] in self.flow.pics:
					# 游標在數學式上：圖是字的顏色，反白會看不見，改成外面畫框
					pw = self.flow.pics[line[ci]].GetWidth()
					dc.SetPen(wx.Pen(fg, max(3, self.fontPx // 16)))
					dc.SetBrush(wx.TRANSPARENT_BRUSH)
					dc.DrawRectangle(x, top + 1, pw, rowH - 2)
				elif ci < len(line):
					ch = line[ci]
					cw, chH = dc.GetTextExtent(ch)
					dc.SetPen(wx.TRANSPARENT_PEN)
					dc.SetBrush(wx.Brush(fg))
					dc.DrawRectangle(x, y, max(cw, self.fontPx // 3), chH)
					dc.SetTextForeground(bg)
					self._drawRun(dc, line, i, ci, ci + 1, m, y)
					dc.SetTextForeground(fg)
				else:
					dc.SetPen(wx.TRANSPARENT_PEN)
					dc.SetBrush(wx.Brush(fg))
					dc.DrawRectangle(x + 2, y, max(3, self.fontPx // 12), textBottom)
			top += rowH
