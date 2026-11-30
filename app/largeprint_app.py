# 大字顯示（獨立版）：不用 NVDA，滑鼠指到哪一行，就用大字顯示那一行。給用滑鼠的低視力學生。
# 畫大字、排版、注音跟 NVDA 附加元件共用 globalPlugins/largePrint/core/。
# 預設不出聲；按 Ctrl+Alt+S 才用 Windows 內建語音念，念的時候大字跟著翻頁。

import ctypes
import ctypes.wintypes as wt
import gettext
import json
import logging
import os
import subprocess
import sys
import time

# 座標要跟 UI Automation 一致：在建立任何視窗之前設成 PerMonitorV2
try:
	ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
except Exception:
	pass

HERE = os.path.dirname(os.path.abspath(__file__))
if getattr(sys, "frozen", False):
	sys.path.insert(0, sys._MEIPASS)  # 打包後 core 放在 exe 裡
else:
	sys.path.insert(0, os.path.join(os.path.dirname(HERE), "globalPlugins", "largePrint"))

import wx  # noqa: E402
import wx.adv  # noqa: E402

from core import frame as coreFrame  # noqa: E402
from core import zhuyin  # noqa: E402
from core.colours import parseColour  # noqa: E402
from core.text import cleanText, locateCaret  # noqa: E402

import grab  # noqa: E402
import highlight  # noqa: E402
import settingsdlg  # noqa: E402
import voice  # noqa: E402

APP_NAME = "大字顯示"
DATA_DIR = os.path.join(os.environ.get("APPDATA") or HERE, "LargePrintApp")
SETTINGS_FILE = os.path.join(DATA_DIR, "settings.json")
LOG_FILE = os.path.join(DATA_DIR, "app.log")

# 鍵跟附加元件的設定一樣（core.frame 用），後面幾個是獨立版自己的
DEFAULTS = {
	"fontSize": 120,
	"heightPercent": 50,
	"position": "auto",
	"display": "focus",  # 滑鼠所在的螢幕
	"fontFace": coreFrame.DEFAULT_FACE,
	"bold": False,
	"colors": "yellowOnBlack",
	"fgColor": "#FFFF00",
	"bgColor": "#000000",
	"opacity": 90,
	"lineSpacing": 115,
	"charSpacing": 0,
	"zhuyin": False,
	"structure": "status",
	# 獨立版
	# 滑鼠停多久才抓字（毫秒）。太短時往下滑過的每一行都會閃過，太長會覺得慢
	"dwellMs": 150,
	# 停在沒有字的地方多久，大字收起來（毫秒，從滑鼠停下來算；0＝不收）
	"hideMs": 300,
	"paragraph": False,  # True：抓整段；False：抓一行
	"highlight": True,  # 在原文上框住大字顯示的那一行
	"highlightColor": "text",  # text＝跟大字的字色一樣；或 #RRGGBB
	"highlightWidth": "thick",  # thin、medium、thick、heavy
	"highlightFill": False,  # 框裡加半透明底色（像螢光筆）
	"moveMouse": True,  # 鍵盤往前後一行、一路念下去時，滑鼠游標移到那一行
	"voice": "",  # 語音名稱；空的＝自動選中文（台灣）的語音
	"rate": 0,  # 語速 -10～10
}
LIMITS = {
	"fontSize": (16, 800), "heightPercent": (20, 100), "opacity": (50, 100),
	"lineSpacing": (100, 300), "charSpacing": (0, 100), "dwellMs": (50, 3000), "hideMs": (0, 10000),
	"rate": (-10, 10),
}

# 介面文字跟 NVDA 附加元件共用翻譯檔（設定對話框的大字外觀那一段、狀態列的「第 1／2 頁」）
if getattr(sys, "frozen", False):
	MO_FILE = os.path.join(sys._MEIPASS, "locale", "zh_TW", "LC_MESSAGES", "nvda.mo")
else:
	MO_FILE = os.path.join(os.path.dirname(HERE), "locale", "zh_TW", "LC_MESSAGES", "nvda.mo")
try:
	with open(MO_FILE, "rb") as _f:
		TRANSLATION = gettext.GNUTranslations(_f)
except OSError:
	TRANSLATION = gettext.NullTranslations()

MOD_ALT, MOD_CONTROL, MOD_NOREPEAT = 0x1, 0x2, 0x4000
VK_PRIOR, VK_NEXT, VK_OEM_PLUS, VK_OEM_MINUS = 0x21, 0x22, 0xBB, 0xBD
# (代號, 虛擬鍵, 說明)；都是 Ctrl+Alt+鍵（避開 NVDA 的 Ctrl+Alt+方向鍵）
HOTKEYS = [
	("toggle", ord("Z"), "開關大字顯示"),
	("speak", ord("S"), "念出來／停止"),
	("next", VK_NEXT, "下一頁／下一行"),
	("previous", VK_PRIOR, "上一頁／上一行"),
	("bigger", VK_OEM_PLUS, "字放大"),
	("smaller", VK_OEM_MINUS, "字縮小"),
	("unit", ord("P"), "一行／整段"),
	("settings", ord("O"), "設定"),
]

log = logging.getLogger("largePrint.app")


def loadSettings():
	c = dict(DEFAULTS)
	try:
		with open(SETTINGS_FILE, encoding="utf-8-sig") as f:
			got = json.load(f)
		for k, v in got.items():
			if k in DEFAULTS and type(v) is type(DEFAULTS[k]):
				c[k] = v
	except FileNotFoundError:
		pass
	except Exception:
		log.warning("settings file unreadable, using defaults", exc_info=True)
	for k, (lo, hi) in LIMITS.items():
		c[k] = min(hi, max(lo, c[k]))
	return c


def saveSettings(c):
	try:
		os.makedirs(DATA_DIR, exist_ok=True)
		# 只存改過的：之後改預設值，沒自己改過的人也會跟著新的預設
		changed = {k: v for k, v in c.items() if DEFAULTS.get(k) != v}
		with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
			json.dump(changed, f, ensure_ascii=False, indent="\t")
	except Exception:
		log.warning("saving settings failed", exc_info=True)


def cursorPos():
	p = wt.POINT()
	ctypes.windll.user32.GetCursorPos(ctypes.byref(p))
	return p.x, p.y


class Controller(wx.Frame):
	"""看不見的主視窗：收快速鍵、跟著滑鼠、管大字視窗。也是 core.frame 的 host。"""

	def __init__(self):
		super().__init__(None, title=APP_NAME, style=wx.FRAME_NO_TASKBAR)
		self.settings = loadSettings()
		self._settingsMtime = self._mtime()
		self.history = []
		self.browseIndex = None
		self.pageIndex = 0
		self._jumpToCaret = False
		self._manualPage = False
		self.active = True
		self._lastPos = None
		self._movedAt = 0.0
		self._probed = None
		self._hideAt = None  # 停在沒有字的地方：到這個時間就收起大字
		self._reading = False  # Ctrl+Alt+S：從這一行一路念下去
		self._waitMove = False  # 念完一行，等下一行抓回來
		coreFrame.setHost(self)
		self.frame = coreFrame.BigTextFrame(self, APP_NAME)
		self.highlight = highlight.Highlight(self._highlightOptions)
		self.voice = voice.Voice(self.settings["voice"], self.settings["rate"])
		self._dialog = None
		self.grabber = grab.Grabber(lambda res: wx.CallAfter(self._result, res))
		self._registerHotkeys()
		self.tray = Tray(self)
		self.mouseTimer = wx.Timer(self)
		self.Bind(wx.EVT_TIMER, self._onMouseTimer, self.mouseTimer)
		self.mouseTimer.Start(40)
		self.speakTimer = wx.Timer(self)
		self.Bind(wx.EVT_TIMER, self._onSpeakTimer, self.speakTimer)
		self.settingsTimer = wx.Timer(self)
		self.Bind(wx.EVT_TIMER, self._onSettingsTimer, self.settingsTimer)
		self.settingsTimer.Start(2000)
		# 外框跟著捲動：每 0.3 秒量一次目前這一行在畫面上的位置
		self.highlightTimer = wx.Timer(self)
		self.Bind(wx.EVT_TIMER, self._onHighlightTimer, self.highlightTimer)
		self.highlightTimer.Start(300)
		if self.settings["zhuyin"]:
			zhuyin.preload()
		self._show(_("大字顯示已開啟。滑鼠指到字就會用大字顯示；Ctrl+Alt+PageDown 下一行，Ctrl+Alt+S 從這裡念下去，Ctrl+Alt+Z 開關。"))

	# ---- core.frame 要的 ----
	def conf(self):
		return self.settings

	def currentView(self):
		if not self.history:
			return "", "", "", None
		mode = "整段" if self.settings["paragraph"] else ""
		if self.browseIndex is None:
			return self.history[-1], mode, "", None
		text = self.history[self.browseIndex]
		label = _("item {index}/{count}").format(index=self.browseIndex + 1, count=len(self.history))
		return text, "　".join(s for s in (mode, label) if s), "", None

	def _recentMouse(self):
		return self._lastPos or cursorPos()

	def composing(self):
		return False

	def focusSpan(self):
		return None

	def focusPoint(self):
		return None

	def gettext(self, s):
		return TRANSLATION.gettext(s)

	def _highlightOptions(self):
		c = self.settings
		if c["highlightColor"].startswith("#"):
			colour = wx.Colour(*parseColour(c["highlightColor"], (255, 255, 0)))
		else:
			colour = coreFrame.colors()[1]
		return colour, c["highlightWidth"], c["highlightFill"]

	# ---- 顯示 ----
	def _refresh(self):
		if self.active:
			self.frame.update()

	def _show(self, text, force=False):
		"""顯示一句（抓到的字、自己的提示）。force：跟上一句一樣也重新顯示（鍵盤往下一行時）。"""
		if not force and self.history and self.history[-1] == text and self.browseIndex is None:
			return
		self.history.append(text)
		del self.history[:-200]
		self.browseIndex = None
		self.pageIndex = 0
		self._manualPage = False
		self._refresh()

	def _hideFrame(self):
		self.frame.Hide()
		self.highlight.hide()

	def _unit(self):
		return grab.UNIT_PARAGRAPH if self.settings["paragraph"] else grab.UNIT_LINE

	@staticmethod
	def _clean(text):
		if not text or text is grab.KEEP:
			return ""
		return cleanText(text).replace("\r\n", "\n").replace("\r", "\n").strip()

	# ---- 跟著滑鼠 ----
	def _onMouseTimer(self, evt):
		if not self.active:
			return
		pos = cursorPos()
		now = time.monotonic()
		if pos != self._lastPos:
			self._lastPos = pos
			self._movedAt = now
			self._hideAt = None
			if self._reading:
				self._stopReading()  # 自己動了滑鼠：不再一路念下去
			r = self.frame.GetRect() if self.frame.IsShown() else None
			if r and r.Contains(wx.Point(*pos)):
				self.frame.update()  # 滑鼠移進大字視窗：換到另一半，不擋住滑鼠指的地方
			return
		if self._hideAt is not None and now >= self._hideAt:
			self._hideAt = None
			if not self.voice.speaking():
				self._hideFrame()
		if now - self._movedAt < self.settings["dwellMs"] / 1000 or self._probed == pos:
			return
		self._probed = pos
		self.grabber.request(pos[0], pos[1], self._unit())

	def _result(self, res):
		if not self.active:
			return
		getattr(self, "_result_" + res.kind)(res)

	def _result_grab(self, res):
		if res.text is grab.KEEP:
			return  # 行和行之間、字的旁邊：大字維持原本的
		text = self._clean(res.text)
		if not text:
			# 沒有字的地方：滑鼠還停在這裡的話，停滿 hideMs 就收起大字
			hideMs = self.settings["hideMs"]
			if hideMs and (res.x, res.y) == self._lastPos:
				self._hideAt = self._movedAt + hideMs / 1000
			return
		self._hideAt = None
		same = self.history and self.browseIndex is None and self.history[-1] == text
		if same and self.frame.IsShown():
			self._showHighlight(res.rects)
			return
		if self.voice.speaking():
			self.voice.stop()
		if same:
			self._refresh()  # 收起來之後又指回同一行
		else:
			self._show(text)
		self._showHighlight(res.rects)

	def _result_move(self, res):
		"""鍵盤往前後一行、一路念下去的下一行。"""
		self._waitMove = False
		text = self._clean(res.text)
		if not text:
			return
		self._hideAt = None
		self._show(text, force=True)
		self._showHighlight(res.rects)
		if self.settings["moveMouse"] and res.rects:
			# 滑鼠游標移到這一行的開頭：看得到讀到哪裡，之後動滑鼠也從這裡接著讀
			left, top, w, h = res.rects[0]
			ctypes.windll.user32.SetCursorPos(left + min(w // 2, max(4, h // 2)), top + h // 2)
			self._lastPos = self._probed = cursorPos()
			self._movedAt = time.monotonic()
		if self._reading:
			self.voice.speak(self.currentView()[0], 0)

	def _result_end(self, res):
		self._waitMove = False
		if self._reading:
			self._stopReading()  # 念到最後了
		else:
			wx.Bell()

	def _result_rects(self, res):
		if res.origin == "stale":
			if res.text is not self.grabber.cur:
				return  # 說的是之前那一行，已經換新的了
			# 原本那一行捲走了：外框收起來；滑鼠下面現在是別的字，重新抓（一路念下去時不打斷）
			self.highlight.hide()
			self.grabber.cur = None
			if not self._reading:
				self._probed = None
			return
		if self.frame.IsShown():
			self._showHighlight(res.rects)
		else:
			self.highlight.hide()

	def _showHighlight(self, rects):
		if self.settings["highlight"] and self.frame.IsShown():
			self.highlight.show(rects)
		else:
			self.highlight.hide()

	def _onHighlightTimer(self, evt):
		if self.active and self.settings["highlight"] and self.frame.IsShown() and self.grabber.cur is not None:
			self.grabber.refresh()

	# ---- 快速鍵 ----
	def _registerHotkeys(self):
		self._hotkeyIds = {}
		failed = []
		for i, (name, vk, label) in enumerate(HOTKEYS):
			hid = 0xB000 + i
			if self.RegisterHotKey(hid, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, vk):
				self._hotkeyIds[hid] = name
			else:
				failed.append(label)
		self.Bind(wx.EVT_HOTKEY, self._onHotkey)
		if failed:
			log.warning("hotkeys already in use: %s", failed)

	def _onHotkey(self, evt):
		name = self._hotkeyIds.get(evt.GetId())
		fn = getattr(self, "cmd_" + name, None) if name else None
		if fn:
			fn()

	def cmd_toggle(self):
		self.active = not self.active
		if self.active:
			self._probed = None
			self._show(_("大字顯示已開啟"))
		else:
			self._stopReading()
			self._hideFrame()

	# ---- 念出來 ----
	def cmd_speak(self):
		"""從目前這一頁一路念下去（念完這一行接著念下一行）；正在念就停止。"""
		if not self.active or not self.history:
			return
		if self._reading or self.voice.speaking():
			self._stopReading()
			return
		if not self.voice.ok:
			self._show(_("這台電腦沒有可以用的語音"))
			return
		text = self.currentView()[0]
		off = self._pageStart(self.pageIndex)
		self._reading = True
		self._waitMove = False
		self._manualPage = False
		self.voice.speak(text[off:], off)
		self.speakTimer.Start(100)

	def _stopReading(self):
		self._reading = False
		self._waitMove = False
		self.voice.stop()
		self.speakTimer.Stop()

	def _onSpeakTimer(self, evt):
		if self.voice.done():
			if not self._reading:
				self.speakTimer.Stop()
			elif not self._waitMove:
				# 這一行念完了：接著念下一行（抓不到下一行就停）
				if self.browseIndex is None and self.grabber.canMove():
					self._waitMove = True
					self.grabber.move(1, self._unit(), origin="read")
				else:
					self._stopReading()
			return
		pos = self.voice.position()
		f = self.frame
		text = self.currentView()[0]
		if pos is None or self._manualPage or f.layoutText != text or f.pageCount < 2:
			return
		loc = locateCaret(text, f.lines, pos)
		if loc and loc[0] // f.perPage > self.pageIndex:
			self.pageIndex = loc[0] // f.perPage
			self._refresh()

	def _pageStart(self, page):
		"""第 page 頁第一個字在原文的位置。"""
		f = self.frame
		text = self.currentView()[0]
		if page <= 0 or f.layoutText != text or not f.lines:
			return 0
		target = page * f.perPage
		lo, hi = 0, len(text)
		while lo < hi:
			mid = (lo + hi) // 2
			loc = locateCaret(text, f.lines, mid)
			if loc and loc[0] >= target:
				hi = mid
			else:
				lo = mid + 1
		return lo

	# ---- 翻頁、往前後一行 ----
	def _turned(self):
		self._manualPage = True
		self._refresh()
		if self._reading or self.voice.speaking():
			# 正在念：從翻到的這一頁接著念
			text = self.currentView()[0]
			off = self._pageStart(self.pageIndex)
			self.voice.speak(text[off:], off)

	def cmd_next(self):
		"""下一頁；最後一頁再往後就是原文的下一行。"""
		if not self.active or not self.history:
			return
		if self.pageIndex < self.frame.pageCount - 1:
			self.pageIndex += 1
		elif self.browseIndex is not None:
			self.browseIndex += 1
			if self.browseIndex >= len(self.history) - 1:
				self.browseIndex = None
			self.pageIndex = 0
		elif self.grabber.canMove():
			self.grabber.move(1, self._unit())
			return
		else:
			wx.Bell()
			return
		self._turned()

	def cmd_previous(self):
		"""上一頁；第一頁再往前就是原文的上一行（指到的不是文件時，往前看念過的句子）。"""
		if not self.active or not self.history:
			return
		if self.pageIndex > 0:
			self.pageIndex -= 1
		elif self.browseIndex is None and self.grabber.canMove():
			self.grabber.move(-1, self._unit())
			return
		else:
			cur = len(self.history) - 1 if self.browseIndex is None else self.browseIndex
			if cur == 0:
				wx.Bell()
				return
			self.browseIndex = cur - 1
			self.pageIndex = -1
		self._turned()

	def _resize(self, factor):
		c = self.settings
		lo, hi = LIMITS["fontSize"]
		c["fontSize"] = min(hi, max(lo, round(c["fontSize"] * factor)))
		saveSettings(c)
		self._settingsMtime = self._mtime()
		self.pageIndex = 0
		self._refresh()

	def cmd_bigger(self):
		self._resize(1.1)

	def cmd_smaller(self):
		self._resize(1 / 1.1)

	def cmd_unit(self):
		c = self.settings
		c["paragraph"] = not c["paragraph"]
		saveSettings(c)
		self._settingsMtime = self._mtime()
		self._probed = None  # 同一個位置照新的單位重抓
		self._show(_("抓整段") if c["paragraph"] else _("抓一行"))

	# ---- 設定檔改了就重新讀 ----
	@staticmethod
	def _mtime():
		try:
			return os.path.getmtime(SETTINGS_FILE)
		except OSError:
			return None

	def _onSettingsTimer(self, evt):
		m = self._mtime()
		if m != self._settingsMtime:
			self._settingsMtime = m
			self.settings = loadSettings()
			self.voice.configure(self.settings["voice"], self.settings["rate"])
			if self.settings["zhuyin"]:
				zhuyin.preload()
			self._refresh()

	def cmd_settings(self):
		"""設定對話框（已經開著就叫到前面）。"""
		if self._dialog:
			self._dialog.Raise()
			return
		old = dict(self.settings)
		self._dialog = dlg = settingsdlg.SettingsDialog(self)
		try:
			dlg.Raise()
			ok = dlg.ShowModal() == wx.ID_OK
		finally:
			self._dialog = None
			dlg.Destroy()
		if not ok:
			self.settings = old
			return
		self._applySettings()

	def _applySettings(self):
		c = self.settings
		saveSettings(c)
		self._settingsMtime = self._mtime()
		self.voice.configure(c["voice"], c["rate"])
		if c["zhuyin"]:
			zhuyin.preload()
		self._probed = None  # 抓一行／一段可能改了：同一個位置重抓
		self.pageIndex = 0
		self._refresh()
		if c["highlight"]:
			self.highlight.hide()  # 顏色、粗細可能改了：重畫
			self.grabber.refresh()
		else:
			self.highlight.hide()

	def openSettingsFile(self):
		if not os.path.exists(SETTINGS_FILE):
			saveSettings(self.settings)
			self._settingsMtime = self._mtime()
		subprocess.Popen(["notepad.exe", SETTINGS_FILE])

	def quit(self):
		self.mouseTimer.Stop()
		self.speakTimer.Stop()
		self.settingsTimer.Stop()
		self.highlightTimer.Stop()
		self.voice.stop()
		self.grabber.stop()
		for hid in self._hotkeyIds:
			self.UnregisterHotKey(hid)
		self.tray.RemoveIcon()
		self.tray.Destroy()
		self.frame.Destroy()
		self.highlight.Destroy()
		zhuyin.unloadFont()
		self.Destroy()


def _(s):
	return s


def makeIcon():
	"""工作列通知區的圖示：黑底黃字「大」。"""
	bmp = wx.Bitmap(32, 32)
	dc = wx.MemoryDC(bmp)
	dc.SetBackground(wx.Brush(wx.Colour(0, 0, 0)))
	dc.Clear()
	dc.SetTextForeground(wx.Colour(255, 255, 0))
	dc.SetFont(wx.Font(wx.FontInfo(wx.Size(0, 30)).FaceName(coreFrame.DEFAULT_FACE).Bold()))
	w, h = dc.GetTextExtent("大")
	dc.DrawText("大", (32 - w) // 2, (32 - h) // 2)
	dc.SelectObject(wx.NullBitmap)
	icon = wx.Icon()
	icon.CopyFromBitmap(bmp)
	return icon


class Tray(wx.adv.TaskBarIcon):
	def __init__(self, ctl):
		super().__init__()
		self.ctl = ctl
		self.SetIcon(makeIcon(), APP_NAME)
		# 在圖示上點兩下：開設定
		self.Bind(wx.adv.EVT_TASKBAR_LEFT_DCLICK, lambda evt: wx.CallAfter(ctl.cmd_settings))

	def CreatePopupMenu(self):
		m = wx.Menu()
		items = [
			("關閉大字顯示\tCtrl+Alt+Z" if self.ctl.active else "開啟大字顯示\tCtrl+Alt+Z", self.ctl.cmd_toggle),
			("從這裡念下去／停止\tCtrl+Alt+S", self.ctl.cmd_speak),
			("下一行\tCtrl+Alt+PageDown", self.ctl.cmd_next),
			("上一行\tCtrl+Alt+PageUp", self.ctl.cmd_previous),
			("改成抓一行\tCtrl+Alt+P" if self.ctl.settings["paragraph"] else "改成抓整段\tCtrl+Alt+P", self.ctl.cmd_unit),
			("字放大\tCtrl+Alt+=", self.ctl.cmd_bigger),
			("字縮小\tCtrl+Alt+-", self.ctl.cmd_smaller),
			None,
			("設定…\tCtrl+Alt+O", self.ctl.cmd_settings),
			("設定檔（進階，用記事本開）", self.ctl.openSettingsFile),
			None,
			("結束", self.ctl.quit),
		]
		for it in items:
			if it is None:
				m.AppendSeparator()
				continue
			label, fn = it
			mi = m.Append(wx.ID_ANY, label)
			self.Bind(wx.EVT_MENU, lambda evt, f=fn: f(), mi)
		return m


def main():
	os.makedirs(DATA_DIR, exist_ok=True)
	logging.basicConfig(
		filename=LOG_FILE, filemode="w", encoding="utf-8", level=logging.INFO,
		format="%(asctime)s %(levelname)s %(name)s: %(message)s",
	)
	app = wx.App(False)
	checker = wx.SingleInstanceChecker("LargePrintApp-" + wx.GetUserId())
	if checker.IsAnotherRunning():
		wx.MessageBox("大字顯示已經在執行了（在工作列右下角的通知區）。", APP_NAME)
		return
	Controller()
	app.MainLoop()


if __name__ == "__main__":
	main()
