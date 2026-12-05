# 外框：把大字顯示的那一行在原文上框起來（像 NVDA 的 Focus Highlight）。
# 透明、滑鼠穿得過去、不搶焦點的置頂視窗，中間挖空（顏色鍵），只畫外框：外圈、內圈黑色，中間是外框的顏色，
# 白底、黑底的文件上都看得清楚。可以再加一層半透明的底色（像螢光筆），最醒目，但原文會變淡一點。
# 也可以把外框以外的地方調暗（閱讀尺）：外框上下左右四塊半透明的黑色，只蓋外框所在的那個螢幕，
# 放在大字視窗下面；滑鼠穿得過去，換行時只搬位置、不重畫內容。

import ctypes

import wx

user32 = ctypes.windll.user32
user32.SetWindowPos.argtypes = [
	ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint,
]
user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.GetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int]
user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.SetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t]
user32.SetLayeredWindowAttributes.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_ubyte, ctypes.c_uint]

GWL_EXSTYLE = -20
WS_EX_TRANSPARENT = 0x20
WS_EX_TOOLWINDOW = 0x80
WS_EX_LAYERED = 0x80000
WS_EX_NOACTIVATE = 0x08000000
LWA_COLORKEY = 0x1
LWA_ALPHA = 0x2
HWND_TOPMOST = -1
SWP_NOACTIVATE = 0x10
SWP_SHOWWINDOW = 0x40
KEY = (1, 2, 3)  # 挖空用的顏色（不會出現在框上）
FILL_ALPHA = 70  # 底色的不透明度（0～255）

# 外框粗細：字高的幾分之一
WIDTHS = {"thin": 10, "medium": 6, "thick": 4, "heavy": 3}


# 外框用 SetWindowPos(SWP_SHOWWINDOW) 直接顯示，wx 不知道（IsShown() 一直是 False、Hide() 不做事），
# 所以顯示、隱藏都直接問 Windows
user32.IsWindowVisible.argtypes = [ctypes.c_void_p]
user32.ShowWindow.argtypes = [ctypes.c_void_p, ctypes.c_int]
SW_HIDE = 0


def _visible(f):
	return bool(user32.IsWindowVisible(f.GetHandle()))


def _hide(f):
	if _visible(f):
		user32.ShowWindow(f.GetHandle(), SW_HIDE)


def _overlay(alpha=None):
	"""透明、滑鼠穿得過去、不搶焦點的置頂視窗。alpha：整個視窗半透明；None：用顏色鍵挖空。"""
	f = wx.Frame(None, style=wx.STAY_ON_TOP | wx.FRAME_NO_TASKBAR | wx.FRAME_TOOL_WINDOW | wx.BORDER_NONE)
	hwnd = f.GetHandle()
	ex = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
	user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, ex | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_LAYERED | WS_EX_NOACTIVATE)
	if alpha is None:
		r, g, b = KEY
		user32.SetLayeredWindowAttributes(hwnd, r | (g << 8) | (b << 16), 0, LWA_COLORKEY)
	else:
		user32.SetLayeredWindowAttributes(hwnd, 0, alpha, LWA_ALPHA)
	return f


def _dimmer(alpha):
	f = _overlay(alpha)
	f.SetBackgroundColour(wx.Colour(0, 0, 0))
	return f


class Highlight:
	def __init__(self, options, above=None):
		"""options()：傳回 (外框顏色 wx.Colour, 粗細代號, 要不要底色, 外框以外調暗幾 %（0＝不調暗）)。
		above()：調暗的那幾塊要放在哪個視窗下面（大字視窗的 hwnd），不把大字也調暗。"""
		self.options = options
		self.above = above
		self.dims = []
		self._dimAlpha = None
		self.border = _overlay()
		self.border.SetBackgroundStyle(wx.BG_STYLE_PAINT)
		self.border.Bind(wx.EVT_PAINT, self._paintBorder)
		self.fill = _overlay(FILL_ALPHA)
		self.fill.SetBackgroundStyle(wx.BG_STYLE_PAINT)
		self.fill.Bind(wx.EVT_PAINT, self._paintFill)
		self.thick = 4
		self._rect = None

	def show(self, rects):
		"""框住這些範圍（螢幕座標 [(左, 上, 寬, 高)]）；沒有就收起來。"""
		if not rects:
			self.hide()
			return
		colour, width, fill, dim = self.options()
		left = min(r[0] for r in rects)
		top = min(r[1] for r in rects)
		right = max(r[0] + r[2] for r in rects)
		bottom = max(r[1] + r[3] for r in rects)
		# 框的粗細跟著字高（大螢幕、高縮放比例時也看得到），框跟字之間留一點空。
		# 框住整個視窗、大按鈕時高度很大，粗細最多算到 80 像素高（約 200% 縮放的一行字），不然框會粗到蓋住畫面
		h = max(8, min(80, min(r[3] for r in rects)))
		self.thick = max(4, h // WIDTHS.get(width, 4))
		pad = self.thick + max(2, h // 8)
		rect = (left - pad, top - pad, right - left + 2 * pad, bottom - top + 2 * pad)
		key = (rect, colour.GetRGB(), width, fill, dim)
		if key != self._rect or not _visible(self.border):
			self._rect = key
			self._showDim(rect, dim)
			if fill:
				t = self.thick
				inner = (rect[0] + t, rect[1] + t, rect[2] - 2 * t, rect[3] - 2 * t)
				user32.SetWindowPos(self.fill.GetHandle(), HWND_TOPMOST, *inner, SWP_NOACTIVATE | SWP_SHOWWINDOW)
				self.fill.Refresh()
			else:
				_hide(self.fill)
			user32.SetWindowPos(self.border.GetHandle(), HWND_TOPMOST, *rect, SWP_NOACTIVATE | SWP_SHOWWINDOW)
			self.border.Refresh()

	def hide(self):
		self._rect = None
		for f in [self.border, self.fill] + self.dims:
			_hide(f)

	def hwnds(self):
		"""組字放大時不要拍進去的視窗。"""
		return [f.GetHandle() for f in [self.border, self.fill] + self.dims]

	def _showDim(self, rect, percent):
		"""外框以外的地方調暗：外框所在的螢幕，扣掉外框，分成上、下、左、右四塊。"""
		if not percent:
			for f in self.dims:
				_hide(f)
			return
		alpha = max(1, min(255, round(percent * 255 / 100)))
		if alpha != self._dimAlpha:
			for f in self.dims:
				f.Destroy()
			self.dims = [_dimmer(alpha) for _i in range(4)]
			self._dimAlpha = alpha
		left, top, w, h = rect
		right, bottom = left + w, top + h
		i = wx.Display.GetFromPoint(wx.Point(left + w // 2, top + h // 2))
		g = wx.Display(i if i >= 0 else 0).GetGeometry()
		mx, my, mr, mb = g.x, g.y, g.x + g.width, g.y + g.height
		top, bottom = max(my, top), min(mb, bottom)
		left, right = max(mx, left), min(mr, right)
		pieces = [
			(mx, my, mr - mx, top - my),  # 上
			(mx, bottom, mr - mx, mb - bottom),  # 下
			(mx, top, left - mx, bottom - top),  # 左
			(right, top, mr - right, bottom - top),  # 右
		]
		after = self.above() if self.above else None
		for f, (x, y, pw, ph) in zip(self.dims, pieces):
			if pw <= 0 or ph <= 0:
				_hide(f)
				continue
			# 放在大字視窗正下面（還是在一般視窗上面）；不知道大字視窗時放最上面
			user32.SetWindowPos(f.GetHandle(), after or HWND_TOPMOST, x, y, pw, ph, SWP_NOACTIVATE | SWP_SHOWWINDOW)

	def Destroy(self):
		self.border.Destroy()
		self.fill.Destroy()
		for f in self.dims:
			f.Destroy()

	def _paintBorder(self, evt):
		dc = wx.AutoBufferedPaintDC(self.border)
		w, h = self.border.GetClientSize()
		t = self.thick
		edge = max(1, t // 5)  # 兩邊黑色的粗細，中間是外框的顏色
		dc.SetPen(wx.TRANSPARENT_PEN)
		layers = ((0, wx.Colour(0, 0, 0)), (edge, self.options()[0]), (t - edge, wx.Colour(0, 0, 0)), (t, wx.Colour(*KEY)))
		for inset, colour in layers:
			dc.SetBrush(wx.Brush(colour))
			dc.DrawRectangle(inset, inset, w - 2 * inset, h - 2 * inset)

	def _paintFill(self, evt):
		dc = wx.AutoBufferedPaintDC(self.fill)
		dc.SetBackground(wx.Brush(self.options()[0]))
		dc.Clear()
