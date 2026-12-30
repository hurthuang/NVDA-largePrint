# 組字放大：記事本、LINE 這類程式組字中的字讀不到（只有 Word、Edge 讀得到），
# 改用 Windows 放大鏡的做法（Magnification API）把組字那一塊畫面放大顯示。
# 大字視窗、外框、放大視窗自己都排除在外，不會被拍進去。

import ctypes
import ctypes.wintypes as wt
import logging

import wx

log = logging.getLogger("largePrint.app")

user32 = ctypes.windll.user32
user32.FindWindowExW.argtypes = [wt.HWND, wt.HWND, wt.LPCWSTR, wt.LPCWSTR]
user32.FindWindowExW.restype = wt.HWND
user32.CreateWindowExW.argtypes = [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ctypes.c_int, ctypes.c_int,
	ctypes.c_int, ctypes.c_int, wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID]
user32.CreateWindowExW.restype = wt.HWND
user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.GetWindowLongPtrW.argtypes = [wt.HWND, ctypes.c_int]
user32.SetWindowLongPtrW.argtypes = [wt.HWND, ctypes.c_int, ctypes.c_ssize_t]

GWL_EXSTYLE = -20
WS_EX_LAYERED, WS_EX_TRANSPARENT, WS_EX_TOOLWINDOW, WS_EX_NOACTIVATE = 0x80000, 0x20, 0x80, 0x08000000
WS_CHILD, WS_VISIBLE = 0x40000000, 0x10000000
LWA_ALPHA = 2
HWND_TOPMOST = wt.HWND(-1)
SWP_NOACTIVATE, SWP_SHOWWINDOW = 0x10, 0x40
MW_FILTERMODE_EXCLUDE = 0
COMP_CLASS = "MSCTFIME Composition"


class MAGTRANSFORM(ctypes.Structure):
	_fields_ = [("v", ctypes.c_float * 9)]


def compositionRect():
	"""前景程式組字中的字在螢幕上的位置 (左, 上, 寬, 高)；沒有在組字（或看不到）是 None。"""
	fg = user32.GetForegroundWindow()
	if not fg:
		return None
	fgPid = wt.DWORD()
	user32.GetWindowThreadProcessId(fg, ctypes.byref(fgPid))
	h = None
	for _i in range(50):
		h = user32.FindWindowExW(None, h, COMP_CLASS, None)
		if not h:
			return None
		if not user32.IsWindowVisible(h):
			continue
		pid = wt.DWORD()
		user32.GetWindowThreadProcessId(h, ctypes.byref(pid))
		if pid.value != fgPid.value:
			continue
		r = wt.RECT()
		user32.GetWindowRect(h, ctypes.byref(r))
		if r.right - r.left > 2 and r.bottom - r.top > 2:
			return (r.left, r.top, r.right - r.left, r.bottom - r.top)
	return None


class GUITHREADINFO(ctypes.Structure):
	_fields_ = [("cbSize", wt.DWORD), ("flags", wt.DWORD), ("hwndActive", wt.HWND), ("hwndFocus", wt.HWND),
		("hwndCapture", wt.HWND), ("hwndMenuOwner", wt.HWND), ("hwndMoveSize", wt.HWND), ("hwndCaret", wt.HWND),
		("rcCaret", wt.RECT)]


user32.GetGUIThreadInfo.argtypes = [wt.DWORD, ctypes.POINTER(GUITHREADINFO)]
user32.SendMessageTimeoutW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM, wt.UINT, wt.UINT, ctypes.POINTER(ctypes.c_size_t)]
imm32 = ctypes.windll.imm32
imm32.ImmGetDefaultIMEWnd.restype = wt.HWND
imm32.ImmGetDefaultIMEWnd.argtypes = [wt.HWND]


def systemCaret():
	"""前景程式的系統游標 (hwnd, 左, 上, 寬, 高)，螢幕座標；沒有是 None。
	LINE 這類自己畫組字的程式沒有組字小視窗，但系統游標會跟著組字的字往後移。"""
	fg = user32.GetForegroundWindow()
	if not fg:
		return None
	gi = GUITHREADINFO(cbSize=ctypes.sizeof(GUITHREADINFO))
	if not user32.GetGUIThreadInfo(user32.GetWindowThreadProcessId(fg, None), ctypes.byref(gi)) or not gi.hwndCaret:
		return None
	r = gi.rcCaret
	pt = wt.POINT(r.left, r.top)
	user32.ClientToScreen(gi.hwndCaret, ctypes.byref(pt))
	return (gi.hwndCaret, pt.x, pt.y, r.right - r.left, r.bottom - r.top)


def focusHwnd():
	"""前景程式裡有焦點的視窗；沒有是 None。"""
	fg = user32.GetForegroundWindow()
	if not fg:
		return None
	gi = GUITHREADINFO(cbSize=ctypes.sizeof(GUITHREADINFO))
	if user32.GetGUIThreadInfo(user32.GetWindowThreadProcessId(fg, None), ctypes.byref(gi)) and gi.hwndFocus:
		return gi.hwndFocus
	return fg


def imeChinese(hwnd):
	"""輸入法開著、在中文模式（打的鍵會變成組字）。"""
	ime = imm32.ImmGetDefaultIMEWnd(hwnd)
	if not ime:
		return False
	res = ctypes.c_size_t()
	vals = []
	for wp in (5, 1):  # IMC_GETOPENSTATUS、IMC_GETCONVERSIONMODE
		if not user32.SendMessageTimeoutW(ime, 0x0283, wp, 0, 2, 100, ctypes.byref(res)):  # WM_IME_CONTROL
			return False
		vals.append(res.value)
	return bool(vals[0]) and bool(vals[1] & 1)  # IME_CMODE_NATIVE


def dpiScale(hwnd):
	try:
		return (user32.GetDpiForWindow(hwnd) or 96) / 96
	except Exception:
		return 1.0


class Magnifier:
	"""一個放在最上層、點不到的視窗，裡面是放大鏡控制項。show(來源, 目的, 倍數)、hide()。"""

	def __init__(self, exclude):
		self._exclude = exclude  # 呼叫後回傳不要拍進去的視窗 hwnd 清單（大字視窗、外框）
		self.ok = False
		self.host = None
		self.mag = None
		self._dest = None
		try:
			self._mag = ctypes.WinDLL("Magnification.dll")
			self._mag.MagSetWindowSource.argtypes = [wt.HWND, wt.RECT]
			self._mag.MagSetWindowTransform.argtypes = [wt.HWND, ctypes.POINTER(MAGTRANSFORM)]
			self._mag.MagSetWindowFilterList.argtypes = [wt.HWND, wt.DWORD, ctypes.c_int, ctypes.POINTER(wt.HWND)]
			if not self._mag.MagInitialize():
				raise OSError("MagInitialize failed")
			self.host = wx.Frame(None, style=wx.STAY_ON_TOP | wx.FRAME_NO_TASKBAR | wx.FRAME_TOOL_WINDOW | wx.BORDER_NONE)
			hwnd = self.host.GetHandle()
			ex = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
			user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, ex | WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE)
			user32.SetLayeredWindowAttributes(hwnd, 0, 255, LWA_ALPHA)
			hinst = ctypes.windll.kernel32.GetModuleHandleW(None)
			self.mag = user32.CreateWindowExW(0, "Magnifier", "LargePrintMagnifier", WS_CHILD | WS_VISIBLE,
				0, 0, 100, 100, hwnd, None, hinst, None)
			if not self.mag:
				raise OSError("cannot create magnifier window")
			self.ok = True
		except Exception:
			log.exception("magnifier not available")

	def shown(self):
		return bool(self.host) and bool(user32.IsWindowVisible(self.host.GetHandle()))

	def show(self, src, dest, scale):
		"""src：要放大的螢幕範圍 (左, 上, 寬, 高)；dest：放大後放在哪 (左, 上, 寬, 高)。"""
		if not self.ok:
			return False
		try:
			if dest != self._dest:
				self._dest = dest
				user32.SetWindowPos(self.host.GetHandle(), HWND_TOPMOST, *dest, SWP_NOACTIVATE | SWP_SHOWWINDOW)
				user32.MoveWindow(self.mag, 0, 0, dest[2], dest[3], True)
			t = MAGTRANSFORM()
			t.v[0] = t.v[4] = float(scale)
			t.v[8] = 1.0
			self._mag.MagSetWindowTransform(self.mag, ctypes.byref(t))
			hwnds = [h for h in self._exclude() if h] + [self.host.GetHandle()]
			arr = (wt.HWND * len(hwnds))(*hwnds)
			self._mag.MagSetWindowFilterList(self.mag, MW_FILTERMODE_EXCLUDE, len(hwnds), arr)
			self._mag.MagSetWindowSource(self.mag, wt.RECT(src[0], src[1], src[0] + src[2], src[1] + src[3]))
			user32.InvalidateRect(self.mag, None, True)
			return True
		except Exception:
			log.debug("magnifier show failed", exc_info=True)
			return False

	def hide(self):
		if self.host and self.shown():
			user32.ShowWindow(self.host.GetHandle(), 0)
		self._dest = None

	def destroy(self):
		self.hide()
		if self.ok:
			try:
				self._mag.MagUninitialize()
			except Exception:
				pass
		if self.host:
			self.host.Destroy()
