# 大字顯示（獨立版）：不用 NVDA，滑鼠指到哪一行，就用大字顯示那一行。給用滑鼠的低視力學生。
# 畫大字、排版、注音跟 NVDA 附加元件共用 globalPlugins/largePrint/core/。
# 預設不出聲；按 Ctrl+Alt+S 才用 Windows 內建語音念，念的時候大字跟著翻頁。設定可以打開邊打邊念（typeecho.py）。

import ctypes
import ctypes.wintypes as wt
import gettext
import json
import logging
import os
import webbrowser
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
from core import mathdraw  # noqa: E402
from core import zhuyin  # noqa: E402
from core.colours import parseColour  # noqa: E402
from core.text import cleanText  # noqa: E402

import autoread  # noqa: E402
import autostart  # noqa: E402
import captions  # noqa: E402
import diagnostics  # noqa: E402
import grab  # noqa: E402
import ime
import hotkeys  # noqa: E402
import highlight  # noqa: E402
import magnifier  # noqa: E402
from core.mathtext import MathLine, spansOf  # noqa: E402
import mathspeech  # noqa: E402
from mathspeech import MATH_DIR, MathText, withMath  # noqa: E402
import settingsdlg  # noqa: E402
import charread  # noqa: E402
import typeecho  # noqa: E402
import updater  # noqa: E402
import voice  # noqa: E402
from version import VERSION  # noqa: E402

APP_NAME = "大字顯示"
DATA_DIR = os.path.join(os.environ.get("APPDATA") or HERE, "LargePrintApp")
SETTINGS_FILE = os.path.join(DATA_DIR, "settings.json")
LOG_FILE = os.path.join(DATA_DIR, "app.log")
# NVDA 的大字顯示附加元件在執行時建立的記號（globalPlugins/largePrint/__init__.py 的 ADDON_MUTEX）
ADDON_MUTEX = r"Local\LargePrintNVDAAddon"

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
	"dimOutside": 0,  # 外框以外的地方調暗幾 %（閱讀尺）；0＝不調暗
	"moveMouse": True,  # 鍵盤往前後一行、一路念下去時，滑鼠游標移到那一行
	"stopCaret": True,  # 按 Ctrl 停止朗讀時，文字游標移到念到的地方
	"endCaret": True,  # 用快速鍵換行、翻頁，自然念完時，文字游標移到最後面
	"followCaret": True,  # 用鍵盤時大字跟著：打字時游標那一行、方向鍵／Tab 選到的項目
	"magnifyComposition": True,  # 記事本、LINE 這類讀不到組字的：把組字那一塊畫面放大
	"candVertical": True,  # 候選字直排（跟微軟注音的選字框一樣）；False＝橫排
	"checkUpdates": True,  # 一天查一次有沒有新版
	"magnifyScale": 0,  # 組字放大幾倍；0＝自動（放大後的字跟大字差不多大）
	"voice": "",  # 語音名稱；空的＝自動選中文（台灣）的語音
	"rate": 0,  # 語速 -10～10
	"autoRead": False,  # 自動朗讀：滑鼠指到、鍵盤移到的念出來
	"autoReadMs": 500,  # 滑鼠停多久才念（毫秒）
	"capSpeak": False,  # 滑鼠停在 YouTube、Netflix 字幕上時念出來
	"capsPitch": True,  # 大寫字母提高音調（數學式、單獨念一個字母時），跟 NVDA 預設一樣
	"mathCaps": "never",  # 數學式的大寫字母念「大寫」：auto 連續的和化學式不念、always 都念、never 都不念
	"caretChar": False,  # 按上下左右、Home、End 時念游標所在的字（上下鍵不念整行）
	"echoChars": False,  # 邊打邊念：打好的字、單字
	"echoSentences": False,  # 打完一句再念
	"voiceEnglish": "",  # 念英文的語音；空的＝自動選英文語音，same＝跟中文同一個
	"echoComposition": False,  # 念組字中的注音符號、倉頡字根（讀得到組字的程式：Word、Edge）
	"echoTone": True,  # 念注音時也念聲調（echoComposition 開著才有作用）
	"echoLetters": False,  # 逐字母念英文
	"echoIme": False,  # 切換輸入法、中文／英文時念出來
	"echoLast": "echoChars echoSentences",  # 用快速鍵關掉前開的是哪些，再按一次開回來
	"hotkeys": {},  # 改過的快速鍵 {指令: ["Ctrl+Alt+]", …]}；沒寫的照 hotkeys.py 的預設
	"askAboutAddon": True,  # NVDA 的大字顯示附加元件在執行時，問要不要關掉這個程式
	"profiles": {},  # 多組設定 {名稱: 跟預設不一樣的設定}（上課、考試、外接螢幕…），從通知區選單換
}
# 這台電腦自己的設定：換一組、匯入設定檔都不動
LOCAL_KEYS = ("profiles", "checkUpdates", "askAboutAddon")
EXPORT_FORMAT = "LargePrintApp-settings"
LIMITS = {
	"fontSize": (16, 800), "heightPercent": (20, 100), "opacity": (50, 100),
	"lineSpacing": (100, 300), "charSpacing": (0, 100), "dwellMs": (50, 3000), "hideMs": (0, 10000),
	"rate": (-10, 10), "autoReadMs": (100, 5000), "dimOutside": (0, 90),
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


log = logging.getLogger("largePrint.app")


def cleanSettings(got, base=None):
	"""設定檔讀進來的 dict → 完整的設定：看不懂、型別不對的鍵不要，數字限制在範圍內。"""
	c = dict(base or DEFAULTS)
	if isinstance(got, dict):
		if isinstance(got.get("echoSymbols"), bool):
			# 0.3.0-beta1 的「念組字」同時管注音、字根和英文字母，後來拆成兩個
			got = {"echoComposition": got["echoSymbols"], "echoLetters": got["echoSymbols"], **got}
		if isinstance(got.get("echoLast"), str):
			got = {**got, "echoLast": got["echoLast"].replace("echoSymbols", "echoComposition echoLetters")}
		for k, v in got.items():
			if k in DEFAULTS and type(v) is type(DEFAULTS[k]):
				c[k] = v
	for k, (lo, hi) in LIMITS.items():
		c[k] = min(hi, max(lo, c[k]))
	if c["mathCaps"] not in mathspeech.CAPITALS:
		c["mathCaps"] = DEFAULTS["mathCaps"]
	return c


def loadSettings():
	got = {}
	try:
		with open(SETTINGS_FILE, encoding="utf-8-sig") as f:
			got = json.load(f)
	except FileNotFoundError:
		pass
	except Exception:
		log.warning("settings file unreadable, using defaults", exc_info=True)
	return cleanSettings(got)


def addonRunning():
	"""NVDA 的大字顯示附加元件在執行嗎（看它建立的記號）。"""
	k = ctypes.windll.kernel32
	k.OpenMutexW.restype = ctypes.c_void_p
	h = k.OpenMutexW(0x00100000, False, ADDON_MUTEX)  # SYNCHRONIZE
	if not h:
		return False
	k.CloseHandle(ctypes.c_void_p(h))
	return True


def snapshot(c):
	"""一組設定要存的內容：跟預設不一樣的，不含這台電腦自己的設定。"""
	return {k: v for k, v in c.items() if k not in LOCAL_KEYS and DEFAULTS.get(k) != v}


def fromSnapshot(snap, current):
	"""換成這一組：從預設開始套上這一組，這台電腦自己的設定照舊。"""
	c = cleanSettings({k: v for k, v in (snap or {}).items() if k not in LOCAL_KEYS})
	for k in LOCAL_KEYS:
		c[k] = current[k]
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


def nvdaRunning():
	return bool(ctypes.windll.user32.FindWindowW("wxWindowClassNR", "NVDA"))


# 切換視窗時的畫面（Alt+Tab、工作檢視）、工作列：不是換到的視窗
SKIP_WINDOWS = grab.SWITCHERS + ("ForegroundStaging",
	"Shell_TrayWnd", "Progman", "WorkerW")


def foreground():
	"""前景視窗 (hwnd, 標題)；切換視窗的畫面、沒有標題的是 (hwnd, "")。"""
	u = ctypes.windll.user32
	hwnd = u.GetForegroundWindow()
	if not hwnd:
		return None, ""
	cls, title = ctypes.create_unicode_buffer(100), ctypes.create_unicode_buffer(300)
	u.GetClassNameW(hwnd, cls, 100)
	if cls.value in SKIP_WINDOWS:
		return hwnd, ""
	u.GetWindowTextW(hwnd, title, 300)
	return hwnd, title.value


def cursorPos():
	p = wt.POINT()
	ctypes.windll.user32.GetCursorPos(ctypes.byref(p))
	return p.x, p.y


class LASTINPUTINFO(ctypes.Structure):
	_fields_ = [("cbSize", wt.UINT), ("dwTime", wt.DWORD)]


def lastInputTick():
	"""最後一次按鍵盤、動滑鼠的時間（GetTickCount 的值）。不用鍵盤掛鉤，只知道「有輸入」。"""
	info = LASTINPUTINFO(ctypes.sizeof(LASTINPUTINFO), 0)
	ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info))
	return info.dwTime


# 按了鍵（或點了滑鼠、滾輪）之後多久內，游標那一行變了就跟過去（秒）
CARET_WINDOW = 1.5
CARET_POLL = 0.12
CAPTION_POLL = 0.2  # 滑鼠停在影片上時，多久看一次字幕
CAPTION_RETRY = 1  # 影片被別的視窗蓋住、播放器不見了：多久找一次
CAPTION_KEEP = 5  # 沒有字幕多久才收起上一句
ECHO_POLL = 0.06  # 邊打邊念開著時讀得勤一點，聲音才跟得上
# 邊打邊念要知道剛剛按了什麼（只看這幾個鍵有沒有按過，不攔截、不記錄打的字）
VK_ENTER, VK_CONTROL, VK_MENU = 0x0D, 0x11, 0x12
CTRL_KEYS = (0x11, 0xA2, 0xA3)
ERASE_KEYS = (0x08, 0x2E)
NAV_KEYS = (0x01, 0x02, 0x09, 0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28)  # 滑鼠、Tab、翻頁、Home／End、方向鍵
UNDO_KEYS = (0x56, 0x58, 0x59, 0x5A)  # Ctrl+V、X、Y、Z
VK_SPACE = 0x20
KEY_RECENT = 1.0
CAND_ENTER = 0.25
TONE_KEYS = {0x20: 1, 0x36: 2, 0x33: 3, 0x34: 4, 0x37: 5}  # 標準注音鍵盤的聲調：空白、6、3、4、7
VK_SHIFT, VK_CAPITAL = 0x10, 0x14
IME_POLL = 0.1  # 開著「切換輸入法時念出來」時，按鍵之後多久看一次
IME_SETTLE = 0.3  # 剛換輸入法時中英文模式還沒定下來，等一下再念
ECHO_KEYS = ("echoChars", "echoSentences", "echoComposition", "echoLetters")


class Controller(wx.Frame):
	"""看不見的主視窗：收快速鍵、跟著滑鼠、管大字視窗。也是 core.frame 的 host。"""

	def __init__(self):
		super().__init__(None, title=APP_NAME, style=wx.FRAME_NO_TASKBAR)
		self.settings = loadSettings()
		mathspeech.capitals = self.settings["mathCaps"]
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
		# Ctrl+Alt+L 鎖住：大字停在這一則，滑鼠、打字都不換（上一行、下一行、念出來照樣可以）
		self.locked = False
		self._waitMove = False  # 念完一行，等下一行抓回來
		# 打字時跟著游標：mode 是 "caret" 時大字顯示游標那一行、標出游標，視窗避開那一行（不是避開滑鼠）
		self._mode = "mouse"
		self._caretKey = None  # 上次看到的（哪個輸入框, 那一行的字, 游標位置）：變了才跟過去
		self._caretOff = None
		self._caretRects = []
		self._caretLine = []  # 抓一段時：游標那一行的位置
		self._dodge = False  # 打字時滑鼠移進大字視窗：大字改成避開滑鼠
		self._duckRect = None  # 滑鼠移進來、兩邊都不能放：先收起來，滑鼠離開這個範圍再顯示
		self._magDuck = None  # 組字放大也一樣：收起來時的 (組字的位置, 放大的範圍)
		self._inputTick = lastInputTick()
		self._inputAt = 0.0  # 最後一次不是移動滑鼠的輸入（按鍵、點一下、滾輪）
		self._caretPolledAt = 0.0
		# 選字：候選字出現前顯示的（字, 游標, 位置），收起來時換回去；_candText 是候選字那一則
		self._candSaved = None
		self._candText = None
		coreFrame.setHost(self)
		self.painter = mathdraw.Painter(self._mathDrawn, MATH_DIR)
		self.frame = coreFrame.BigTextFrame(self, APP_NAME)
		self.highlight = highlight.Highlight(self._highlightOptions, self._frameHwnd)
		self.magnifier = magnifier.Magnifier(self._overlayHwnds)
		self._magHidFrame = False  # 組字放大時把大字視窗收起來了，放大結束要再顯示
		# 沒有組字小視窗的程式：開始組字時的 (視窗, 游標那一行, 系統游標 x, y)、系統游標上次移動、上次讀到游標那一行的時間
		self._compBase = None
		self._sysCaretAt = (0, 0, 0.0)
		self._caretResAt = 0.0
		self._caretComp = None
		self.voice = voice.Voice(self.settings["voice"], self.settings["rate"], english=self.settings["voiceEnglish"])
		self._dialog = None
		self._quitting = False
		# 邊打邊念
		self.echo = typeecho.TypeEcho()
		self._echoing = False  # 現在念的是打的字（不是 Ctrl+Alt+S 念的）
		self._echoPending = ""  # 還在念時又打的字：接著一起念
		self._echoKind = None
		self._keyAt = {"enter": 0.0, "erase": 0.0, "nav": 0.0, "paste": 0.0}
		self._spaceAt = self._commitAt = 0.0  # 按空白、Enter（不是在選候選字）的時間：看組好的字什麼時候送出
		self._tone = (None, 0.0)  # 剛剛按的聲調鍵、什麼時候
		self._echoSymbol = ""  # 等著念的注音符號：只留最新的
		self._echoTone = None  # 正在念「三聲 我」：(聲調, 字)，聲調還沒念完就打下一個字時直接念字
		self._ime = self._imeMode = None  # 上次看到的輸入法、(焦點視窗, 是不是中文模式)
		self._imePolledAt = self._imeSwitchAt = self._modeKeyAt = 0.0
		self._compSeenAt = 0.0
		self._candSeenAt = 0.0  # 候選字最後一次開著的時間
		# 自動朗讀
		self.auto = autoread.AutoRead(self.settings["autoReadMs"] / 1000)
		self._autoOn = self._autoSpeaking = False  # _autoSpeaking：現在念的是自動朗讀的
		self._moveKeyAt = -9.0  # 上次按方向鍵、Tab、翻頁鍵的時間（不含滑鼠）
		# YouTube 字幕：滑鼠停在影片上（要一直看字幕）、上次看的時間、上次有字幕的時間、
		# 目前顯示的那一則、它的位置、是不是一個詞一個詞加上去的
		self._player = False
		self._capPolledAt = self._capAt = 0.0
		self.voice.pitch = self.settings["capsPitch"]
		self.capVoice = captions.Speaker()
		self._capSpeaking = False  # 現在念的是字幕
		self._capSaid = ""  # 念的是哪一句（大字可能已經換到下一句了）
		self._capCtrl = False  # 在字幕上按著 Ctrl：放開前按了別的鍵就是快速鍵，不算停
		self._capLost = None  # 看字幕看到一半影片不見了：那時滑鼠的位置，沒移開就一直找
		self._capText = None
		self._capRects = []
		self._capRolling = False
		self._mathWaiting = False
		self._mathRects = None  # 目前這個數學式的位置：畫好之後放外框
		self._ctrlDown = False
		self._ctrlStopped = False  # 這次按下 Ctrl 時停掉了 Ctrl+Alt+S 的朗讀
		self.chars = charread.CharRead()
		self._lineKeyAt = -9.0  # 上次按鍵移到別行、要念整行的時間：念游標所在的字開著時，方向鍵不算
		self._keySpeech = False  # 自動朗讀現在念的，是用快速鍵換行、翻頁的（不是滑鼠、方向鍵移到的）
		self._endText = ""  # 用快速鍵換行、翻頁，正在念的那一則：自然念完時文字游標移到最後面
		self._modAt = -9.0  # 上次看到按著 Ctrl、Alt 的時間（那是快速鍵自己的按鍵）
		self._quietCaret = False  # 下一個讀到的文字游標是程式移的：大字不換
		self._ended = ""  # 念完、文字游標移到最後面的那一則：Ctrl+Alt+S 從下一則念
		self._fromEnd = False  # 正在找 _ended 的下一則
		self._stopKind = ""  # 按下 Ctrl 時停掉的是哪一種（同 _paused），放開時才算數
		self._stopPlace = None  # 按下 Ctrl 停在哪裡：(grabber.cur, 那一則的字, 第幾個字)，放開時移文字游標
		self._resume = None  # 再念時從哪裡開始（停下來的那一小句、文字游標）：(那一則的字, 第幾個字)
		self._paused = ""  # 單獨按 Ctrl 停掉的是哪一種："read"（Ctrl+Alt+S）、"auto"（自動朗讀）；下一頁先接著念
		self._autoMovedAt = 0.0  # 上次交給自動朗讀時，滑鼠是什麼時候動的
		self._fg = None
		self.echoTimer = wx.Timer(self)
		self.Bind(wx.EVT_TIMER, self._onEchoTimer, self.echoTimer)
		self.grabber = grab.Grabber(lambda res: wx.CallAfter(self._result, res))
		self._hotkeyIds = {}
		self.hotkeyFailed = []  # 註冊不了的按鍵（別的程式已經在用）：設定視窗會列出來
		self.Bind(wx.EVT_HOTKEY, self._onHotkey)
		self._registerHotkeys()
		self.tray = Tray(self)
		# 自動更新：開啟後 15 秒查一次（一天最多一次），有新版就在通知區跳提示
		self.updateState = updater.State(os.path.join(DATA_DIR, "update.json"))
		self.newVersion = None
		self._download = None
		wx.CallLater(15000, self._autoCheckUpdate)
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
		# NVDA 的大字顯示附加元件也在執行：問一次要不要關掉這個程式（不管誰先開；兩個大字視窗會打架）
		self._addonAsked = False
		self.addonTimer = wx.Timer(self)
		self.Bind(wx.EVT_TIMER, self._onAddonTimer, self.addonTimer)
		self.addonTimer.Start(5000)
		wx.CallLater(1500, self._onAddonTimer, None)
		if self.settings["zhuyin"]:
			zhuyin.preload()
		autostart.sync()
		self.grabber.caret()  # 記下現在游標在哪，之後變了才跟過去
		k = lambda name: hotkeys.describe(self.settings, name)  # noqa: E731
		self._show(f"大字顯示已開啟。滑鼠指到字就會用大字顯示；{k('next')} 下一行，{k('speak')} 從這裡念下去，{k('toggle')} 開關。")

	# ---- core.frame 要的 ----
	def conf(self):
		return self.settings

	def currentView(self):
		if not self.history:
			return "", "", "", None
		mode = "　".join(s for s in ("已鎖定" if self.locked else "", "整段" if self.settings["paragraph"] else "") if s)
		if self.browseIndex is None:
			caret = self._caretOff if self._mode == "caret" else None
			return self.history[-1], mode, "", caret
		text = self.history[self.browseIndex]
		label = _("item {index}/{count}").format(index=self.browseIndex + 1, count=len(self.history))
		return text, "　".join(s for s in (mode, label) if s), "", None

	def mathPicture(self, text, px, colour, maxW, maxH):
		"""text 是數學式：畫好的圖；還在畫是 "wait"；不是數學式、畫不出來是 None（顯示文字）。"""
		if not isinstance(text, MathText):
			return None
		return self.painter.picture(text.mathml, px, colour, maxW, maxH, self.settings["bold"])

	def mathPictures(self, maths, px, colour, maxW, maxH):
		"""一行裡的好幾個數學式（core.frame 叫的）。"""
		return self.painter.pictures(maths, px, colour, maxW, maxH, self.settings["bold"])

	def _mathDrawn(self):
		if self.active and self.history and isinstance(self.currentView()[0], (MathText, MathLine)):
			if self.frame.IsShown() or self._mathWaiting:
				self._mathWaiting = False
				self._refresh()
				if self._mathRects is not None and self.frame.IsShown():
					self._showHighlight(self._mathRects)

	def mathWaiting(self):
		"""大字視窗還沒打開就在等數學式畫好：畫好再打開。"""
		self._mathWaiting = True

	def _textOf(self, res):
		"""抓到的字；是數學式就是 MathText。"""
		if res.math:
			self._mathRects = res.rects
			return MathText(getattr(res, "speech", None) or res.text, res.math)
		self._mathRects = res.rects if res.spans else None
		text = self._clean(res.text)
		if not res.spans:
			return text
		body = self._cleanCaret(res.text, 0)[0]
		lead = len(body) - len(body.lstrip())  # _clean 去掉開頭的空白（數學式後面的空白在結尾，不能算進來）
		return self._mathsIn(text, res, lead)

	def _mathsIn(self, text, res, lead=0):
		"""整理過的字裡，哪幾段是數學式。"""
		def at(i):
			return self._cleanCaret(res.text, i)[1] - lead
		return withMath(text, [(at(a), at(b), m) for a, b, m in res.spans])

	def _recentMouse(self):
		if self._mode == "caret" and self._caretRects and not self._dodge:
			return None  # 打字時：大字視窗避開游標那一行，不是滑鼠
		pos = self._lastPos or cursorPos()
		if self._onCaption() and self._capRects:
			# 看字幕：大字也不要擋到字幕（滑鼠可能在字幕上面一點）
			r = self.frame.GetRect()
			top, bottom = min(c[1] for c in self._capRects), max(c[1] + c[3] for c in self._capRects)
			if not r.y <= pos[1] < r.y + r.height and top < r.y + r.height and r.y < bottom:
				return pos[0], (top + bottom) // 2
		return pos

	def fixedLines(self):
		"""自動產生的字幕一個詞一個詞加上去：大字固定兩行高。"""
		return 2 if self._capRolling and self._onCaption() else 0

	def _onCaption(self):
		"""大字現在顯示的是字幕。"""
		return bool(self._capText and self.history and self.browseIndex is None and self.history[-1] == self._capText)

	def composing(self):
		return False

	def focusSpan(self):
		if self._mode != "caret" or not self._caretRects:
			return None
		rects = self._caretLine or self._caretRects
		return min(r[1] for r in rects), max(r[1] + r[3] for r in rects)

	def focusPoint(self):
		if self._mode != "caret" or not self._caretRects:
			return None
		left, top, w, h = self._caretRects[0]
		return left + w // 2, top + h // 2

	def gettext(self, s):
		return TRANSLATION.gettext(s)

	def _highlightOptions(self):
		c = self.settings
		if c["highlightColor"].startswith("#"):
			colour = wx.Colour(*parseColour(c["highlightColor"], (255, 255, 0)))
		else:
			colour = coreFrame.colors()[1]
		return colour, c["highlightWidth"], c["highlightFill"], c["dimOutside"]

	def _frameHwnd(self):
		return self.frame.GetHandle() if self.frame.IsShown() else None

	# ---- 顯示 ----
	def _refresh(self):
		self._duckRect = None  # 有新的字要顯示
		if self.active:
			if self.magnifier.shown():
				self._magHidFrame = True  # 組字放大中：放大結束再顯示
				return
			self.frame.update()

	def _overlayHwnds(self):
		"""組字放大時不要拍進去的視窗：大字視窗、外框。"""
		return [self.frame.GetHandle()] + self.highlight.hwnds()

	def _checkComposition(self):
		"""前景程式在組字、而且看得到組字小視窗（記事本、LINE 這類讀不到字的）：把那一塊放大顯示。"""
		rect = None
		if self.settings["magnifyComposition"] or self.echoOn():
			rect = magnifier.compositionRect() or self._caretComposition()
		self._caretComp = rect
		if rect:
			self._compSeenAt = time.monotonic()
		if not (self.settings["magnifyComposition"] and self.settings["followCaret"]):
			rect = None
		candShown = self._candText is not None and self.history and self.history[-1] == self._candText
		if not rect or candShown or not self.active:
			self._endMagnify()
			return
		left, top, w, h = rect
		geo = coreFrame.displayGeometry()
		scale = self.settings["magnifyScale"] or max(2.0, min(16.0, self.settings["fontSize"] / h))
		pad = max(2, h // 6)
		srcH = h + 2 * pad
		srcW = max(w + 2 * pad, int(geo.width / scale))
		# 前面留一點已經打好的字，組字的字整個放得下；太長就顯示最後面
		srcL = left - min(int(srcW * 0.3), max(pad, srcW - w - pad))
		destH = min(geo.height // 2, int(srcH * scale))
		pos = self.settings["position"]
		atTop = pos == "top" or (pos != "bottom" and top + h // 2 >= geo.y + geo.height // 2)
		destY = geo.y if atTop else geo.y + geo.height - destH
		if self.frame.IsShown():
			self.frame.Hide()
			self._magHidFrame = True
		if self._magDuck:
			if self._magDuck[0] == rect and self._magDuck[1].Contains(wx.Point(*cursorPos())):
				self.magnifier.hide()  # 滑鼠移進放大的範圍：先收起來，滑鼠離開或再打字才顯示
				return
			self._magDuck = None
		self._magShown = rect, wx.Rect(geo.x, destY, geo.width, destH)
		self.magnifier.show((srcL, top - pad, srcW, srcH), (geo.x, destY, geo.width, destH), scale)

	def _caretComposition(self):
		"""沒有組字小視窗的程式（LINE）：系統游標往後移了，UIA 讀到的游標那一行卻沒變，就是在組字。
		組字的範圍是從開始組字時的游標位置到現在的游標位置。"""
		c = magnifier.systemCaret()
		if not c or self._caretKey is None:
			self._compBase = None
			return None
		hwnd, x, y, cw, ch = c
		if grab.windowProcess(hwnd) in grab.COMPOSITION_READABLE:
			# Word、瀏覽器組字中的字讀得到，不用猜；捲動時系統游標也會動，猜了會弄錯
			self._compBase = None
			return None
		now = time.monotonic()
		if self._compBase is None or self._compBase[:2] != (hwnd, self._caretKey):
			# 游標那一行變了（選好字送出、方向鍵、打英文）：從這裡重新量
			self._compBase = (hwnd, self._caretKey, x, y)
			self._sysCaretAt = (x, y, now)
			return None
		if (x, y) != self._sysCaretAt[:2]:
			self._sysCaretAt = (x, y, now)
		bx, by = self._compBase[2:]
		if x == bx:
			if y != by:
				self._compBase = (hwnd, self._caretKey, x, y)  # 只有上下移動：畫面捲動了，不是組字
			return None
		if self._caretResAt < self._sysCaretAt[2] + 0.05:
			return self._caretComp  # UIA 還沒讀到游標動之後的那一行：先維持原狀
		if not magnifier.imeChinese(hwnd):
			return None
		h = self._textHeight(hwnd, y, ch)
		if y == by and x > bx:
			return (bx, y, x - bx, h)
		return (x - 4 * h, y, 4 * h, h)

	def _textHeight(self, hwnd, y, ch):
		"""組字那一行的字高：UIA 讀到的游標那一行的高度；量不到用系統游標的高度或一般字高。"""
		for left, top, w, h in self._caretRects:
			if top - 4 <= y <= top + h and 8 <= h <= 80:
				return h
		if ch >= 8:
			return ch
		return round(22 * magnifier.dpiScale(hwnd))

	def _endMagnify(self):
		self._magDuck = None
		if self.magnifier.shown():
			self.magnifier.hide()
		if self._magHidFrame:
			self._magHidFrame = False
			if self.history:
				self._refresh()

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

	def _mouseInFrame(self, pos):
		"""滑鼠移動了：移進大字視窗時換到另一邊；另一邊會擋住正在打的那一行，就先收起來，滑鼠離開再顯示。
		設定成固定在上方／下方的不動。"""
		p = wx.Point(*pos)
		if self.magnifier.shown() and self.settings["position"] == "auto" and self._magShown[1].Contains(p):
			self._magDuck = self._magShown
			self.magnifier.hide()
			return
		if self._duckRect is not None:
			if not self._duckRect.Contains(p):
				self._refresh()
			return
		r = self.frame.GetRect() if self.frame.IsShown() else None
		if not r or not r.Contains(p):
			return
		span = self.focusSpan()
		if span and self.settings["position"] == "auto":
			geo = coreFrame.displayGeometry()
			top = geo.y if r.y > geo.y else geo.y + geo.height - r.height
			if top < span[1] and span[0] < top + r.height or wx.Rect(r.x, top, r.width, r.height).Contains(p):
				self._duckRect = r
				self.frame.Hide()
				return
			self._dodge = True
		self.frame.update()

	def _hideFrame(self):
		self._duckRect = None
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
		tick = lastInputTick()
		if tick != self._inputTick:
			self._inputTick = tick
			if pos == self._lastPos:
				self._inputAt = now  # 滑鼠沒動卻有輸入：按鍵、點一下或滾輪
				if any(ctypes.windll.user32.GetAsyncKeyState(vk) & 0x8000 for vk in (VK_CONTROL, VK_MENU)):
					self._modAt = now
				elif now - self._modAt > 0.4:
					self._endText = ""  # 念到一半去打字、按方向鍵、點滑鼠：念完不移游標
		self._watchCtrl()
		echoOn = self.echoOn()
		autoOn = self._autoRead(now)
		charOn = self.settings["caretChar"] and self.voice.ok
		if echoOn or autoOn or charOn:
			self._watchKeys(now)
		if charOn:
			char = self.chars.due(now)
			if char and not nvdaRunning():
				self._sayEcho("caret", char)
		self.grabber.wantWord = charOn
		self.grabber.wantPara = echoOn
		self.grabber.wantRow = autoOn
		follow = self.settings["followCaret"] or echoOn or autoOn or charOn
		if (follow and now - self._inputAt < CARET_WINDOW
				and now - self._caretPolledAt >= (ECHO_POLL if echoOn or charOn else CARET_POLL)):
			self._caretPolledAt = now
			self.grabber.caret(self._unit())
		if self.settings["echoIme"]:
			self._watchIme(now)
		if follow and (now - self._inputAt < 3 or self.magnifier.shown() or self._magDuck):
			self._checkComposition()
		if pos != self._lastPos:
			self._lastPos = pos
			self._movedAt = now
			self._hideAt = None
			self.auto.mouseMoved()
			if self._reading:
				self._stopReading()  # 自己動了滑鼠：不再一路念下去
			self._mouseInFrame(pos)
			return
		if self.locked:
			return  # 鎖住：滑鼠指到哪都不換、不收起來
		self._speakCaption()
		if self._hideAt is not None and now >= self._hideAt:
			self._hideAt = None
			if not self.voice.speaking():
				self._hideFrame()
		if self._player and self._probed == pos and now - self._capPolledAt >= CAPTION_POLL:
			self._capPolledAt = now
			self.grabber.captions(*pos)
		elif not self._player and self._capLost == pos == self._probed and now - self._capPolledAt >= CAPTION_RETRY:
			self._capPolledAt = now
			self.grabber.captions(*pos)
		if now - self._movedAt < self.settings["dwellMs"] / 1000 or self._probed == pos:
			return
		self._probed = pos
		self.grabber.request(pos[0], pos[1], self._unit())

	def _result(self, res):
		if not self.active:
			return
		getattr(self, "_result_" + res.kind)(res)

	def _result_caption(self, res):
		"""滑鼠停在影片上不動：字幕換了就跟著換。"""
		if (res.x, res.y) != self._lastPos:
			return  # 滑鼠已經移走了
		if not res.player:
			if not self._player:
				return  # 還沒找到，等一下再找
			if self.capVoice.last or self._onCaption():
				self._capLost = self._lastPos
			self._player = False
			self._probed = None  # 影片不在滑鼠下面了（捲走、換網頁）：照平常重新抓
			self._leaveCaption()
			return
		self._player = True
		if self.locked:
			return
		if res.caption:
			self._showCaption(res)
			return
		self.capVoice.blank(time.monotonic())
		if self._onCaption() and self.frame.IsShown() and not self.voice.speaking():
			# 兩句中間沒有字幕：先留著上一句，太久沒有才收起來
			if time.monotonic() - self._capAt > CAPTION_KEEP:
				self._hideFrame()

	def _showCaption(self, res):
		"""字幕。影片自己有聲音，「念出字幕」打開才念。"""
		moved = res.kind == "grab"  # 滑鼠剛移過來；不然是停著時字幕換了
		self._capAt = time.monotonic()
		self._hideAt = None
		if not moved:
			if self.browseIndex is not None or self._candSaved is not None:
				return  # 正在看之前的句子、正在選字
			if self.voice.speaking() and not self._echoing and not self._autoSpeaking and not self._capSpeaking:
				return  # 按了念出來：念完再換
			if self._mode == "caret" and ctypes.windll.user32.GetForegroundWindow() != res.root:
				return  # 滑鼠停在影片上，正在別的視窗打字
		elif self.voice.speaking() and not self._echoing and not self._capSpeaking:
			self._stopReading()
		text = self._textOf(res)
		if not text:
			return
		self.capVoice.show(res.caption, text, time.monotonic())
		live = self._onCaption() and self._capRolling and res.caption.rolling
		self._mode = "mouse"
		self._capText, self._capRects, self._capRolling = text, res.rects, res.caption.rolling
		self.auto.blank()
		if self.history and self.browseIndex is None and self.history[-1] == text:
			if not self.frame.IsShown():
				self._refresh()
		elif live:
			# 自動字幕一個詞一個詞加上去：換掉同一則，不要每個詞都多一則
			self.history[-1] = text
			self.pageIndex = 0
			self._manualPage = False
			self._refresh()
		else:
			self._show(text)
		self._showHighlight(res.rects)

	def _speakCaption(self):
		"""每次計時器都叫：念出字幕。別的正在念就等。"""
		if self._capSpeaking and self.voice.done():
			self._capSpeaking = False
		if not self.settings["capSpeak"] or not self.voice.ok:
			self.capVoice.pending = ""
			self.capVoice.stream = captions.Stream()
			return
		text = self.capVoice.due(self._capCtrl or self._capSpeaking or self._reading or self._echoing or self._autoSpeaking,
			time.monotonic())
		if text and not nvdaRunning():
			self._capSpeaking, self._capSaid = True, text
			self._resume, self._paused, self._endText = None, "", ""
			self.speakTimer.Stop()
			self._manualPage = False
			self.voice.speak(text)
			if self.currentView()[0] == text:
				self.speakTimer.Start(100)  # 大字放不下一頁：跟著翻頁

	def _leaveCaption(self):
		"""滑鼠移開字幕：不念了。"""
		self.capVoice.gone()
		if self._capSpeaking:
			self._capSpeaking = False
			self.voice.stop()

	def _result_grab(self, res):
		self._player = res.player
		if self.locked:
			return  # 鎖住前送出去、鎖住後才回來的
		if res.text is grab.KEEP:
			return  # 行和行之間、字的旁邊：大字維持原本的
		if res.caption:
			self._showCaption(res)
			return
		self._leaveCaption()
		text = self._textOf(res)
		if not text:
			# 沒有字的地方：滑鼠還停在這裡的話，停滿 hideMs 就收起大字
			hideMs = self.settings["hideMs"]
			if hideMs and (res.x, res.y) == self._lastPos:
				self._hideAt = self._movedAt + hideMs / 1000
			self.auto.blank()
			return
		self._hideAt = None
		self._ended = ""
		# 滑鼠沒動、只是畫面變了重新抓的不念；動了滑鼠之後又按 Tab、方向鍵的，以鍵盤為準
		if self._autoOn and self._movedAt != self._autoMovedAt and self._movedAt > self._moveKeyAt:
			self._autoMovedAt = self._movedAt
			self.auto.mouse(text, tuple(res.rects[0][:2]) if res.rects else None, self._movedAt)
		wasCaret = self._mode == "caret"
		if wasCaret and not self._paused:
			self._resume = None  # 換成看滑鼠指的：不從文字游標念
		self._mode = "mouse"
		same = self.history and self.browseIndex is None and self.history[-1] == text
		if same and wasCaret:
			self._refresh()  # 同一行從跟著游標換回跟著滑鼠：拿掉游標
		if same and self.frame.IsShown():
			self._showHighlight(res.rects)
			return
		if self.voice.speaking() and not self._echoing:
			self.voice.stop()
		if same:
			self._refresh()  # 收起來之後又指回同一行
		else:
			self._show(text)
		self._showHighlight(res.rects)

	def _result_move(self, res):
		"""鍵盤往前後一行、一路念下去的下一行。"""
		self._waitMove = False
		text = self._textOf(res)
		if not text:
			return
		self._hideAt = None
		self._mode = "mouse"
		self._show(text, force=True)
		self._showHighlight(res.rects)
		if self.settings["moveMouse"] and res.rects:
			# 滑鼠游標移到這一行的開頭：看得到讀到哪裡，之後動滑鼠也從這裡接著讀
			left, top, w, h = res.rects[0]
			ctypes.windll.user32.SetCursorPos(left + min(w // 2, max(4, h // 2)), top + h // 2)
			self._lastPos = self._probed = cursorPos()
			self._movedAt = self._autoMovedAt = time.monotonic()  # 程式移的，不是使用者指的：自動朗讀不念
		if self._reading:
			self._fromEnd = False
			self.voice.speak(self.currentView()[0], 0)
		elif self._autoOn:
			self._sayAuto(text)  # 用快速鍵換行
			self._byKey()

	def _result_end(self, res):
		self._waitMove = False
		if self._reading:
			self._stopReading()  # 念到最後了
			if self._fromEnd:
				wx.Bell()  # 一按就已經在最後：沒有可以念的
		else:
			wx.Bell()

	def _result_rects(self, res):
		if res.origin == "stale":
			if res.text is not self.grabber.cur:
				return  # 說的是之前那一行，已經換新的了
			# 原本那一行捲走了：外框收起來；滑鼠下面現在是別的字，重新抓（一路念下去時不打斷）
			self.highlight.hide()
			if self._mode == "caret":
				return  # 跟著文字游標：那一行還在，只是被別的視窗蓋住、捲出畫面，還可以往前後換行
			self.grabber.cur = None
			if not self._reading:
				self._probed = None
			return
		if self.frame.IsShown():
			self._showHighlight(res.rects)
		else:
			self.highlight.hide()

	def _result_caret(self, res):
		"""用鍵盤時：游標那一行（或游標位置）、焦點換了，而且剛剛有按鍵，就換成顯示游標那一行或焦點的名稱。"""
		quiet, self._quietCaret = self._quietCaret, False
		if res.key is None:
			return  # 焦點不在輸入框（或是密碼欄）
		self._caretResAt = time.monotonic()
		if self.echoOn():
			self._typeEcho(res)
		if self._autoOn:
			self._autoCaret(res)
		if self.settings["caretChar"]:
			self._charCaret(res)
		changed = res.key != self._caretKey
		self._caretKey = res.key
		if quiet:
			return
		if not changed or not self.settings["followCaret"] or time.monotonic() - self._inputAt > CARET_WINDOW:
			return
		if self.locked:
			return  # 鎖住：在別的視窗打字，大字照樣顯示鎖住的那一則
		if res.caret is None:
			text, off = self._clean(res.text), None  # 按鈕、清單項目這類：只有名稱，沒有游標
			if not text:
				return
		elif res.math and not res.spans:
			text, off = self._textOf(res), None  # 游標在數學式裡：顯示整個數學式
		else:
			text, off = self._cleanCaret(res.text, res.caret)
			self._mathRects = res.rects if res.spans else None
			if res.spans:
				text = self._mathsIn(text, res)
		if self._reading:
			self._stopReading()
		elif self.voice.speaking() and not self._echoing and not self._autoSpeaking:
			self.voice.stop()
		self._candSaved = self._candText = None  # 選好字了：顯示送出後的那一行
		self._mode = "caret"
		self._caretOff = off
		self._resume = (text, off) if off is not None else None  # Ctrl+Alt+S 從游標念起
		self._caretRects = res.rects
		self._caretLine = res.caretRects
		if self._dodge:
			span, r = self.focusSpan(), self.frame.GetRect()
			if not self.frame.IsShown() or not span or r.y < span[1] and span[0] < r.y + r.height:
				self._dodge = False  # 打字那一行到了大字這邊：避開打字那一行比較重要
		self.grabber.cur = res.cur
		self._hideAt = None
		self._jumpToCaret = True  # 一行很長、分好幾頁時，翻到游標那一頁
		if self.history and self.browseIndex is None and self.history[-1] == text:
			self._refresh()  # 同一行，只有游標動了
		else:
			self._show(text)
		self._showHighlight(res.rects)

	def _result_cand(self, res):
		"""選字：上面一行是游標那一行，下面一行是這一頁的候選字（1家　2加…），選到的反白。"""
		if not self.settings["followCaret"]:
			return
		self._endMagnify()  # 候選字出來了：換顯示候選字
		viewing = self.history and self.browseIndex is None
		if self.locked:
			if self._candSaved is None or not (viewing and self.history[-1] == self._candText):
				# 收起來時換回鎖住的那一則（第 4 個是鎖住時的顯示方式）
				self._candSaved = ("", None, [], (self.history[-1] if viewing else None, self._mode, self._caretOff))
		elif self._candSaved is None or not (viewing and self.history[-1] == self._candText):
			if self._mode == "caret" and viewing:
				self._candSaved = (self.history[-1], self._caretOff, list(self._caretRects))
			else:
				self._candSaved = ("", None, [])
		if res.line is not None and not self.locked:
			# 剛讀到的游標那一行（含組字中的字）比之前記下的新
			body, caretAt = self._cleanCaret(res.line.text, res.line.caret)
			self._candSaved = (body, caretAt, list(res.line.rects))
			self.grabber.cur = res.line.cur
		first, off, rects = self._candSaved[:3]
		labels = [f"{i + 1}{s}" for i, s in enumerate(res.labels)]
		if first.strip() or off is not None:
			head = first + "\n"
			c = off if isinstance(off, int) else len(first)
		else:
			head, c = "", None
		text = head + "　".join(labels)
		if self._reading:
			self._stopReading()
		elif self.voice.speaking() and not self._echoing:
			self.voice.stop()
		self._mode = "caret"
		# 排版只取選到的字附近、放得下的幾個；直排一個一行，跟微軟注音的選字框一樣（core.frame）
		self._caretOff = (c, 0, 0, None, (labels, res.index, len(head), self.settings["candVertical"]))
		if res.line is not None and res.line.rects:
			self._caretLine = list(res.line.rects)
		self._caretLine = (self._caretLine or rects) + res.rects
		self._dodge = False
		self._caretRects = rects + res.rects  # 大字視窗避開游標那一行和候選字視窗
		self._hideAt = None
		self._jumpToCaret = False
		if viewing and self.history[-1] == self._candText:
			self.history[-1] = text
			self.pageIndex = 0
			self._refresh()
		else:
			self._show(text, force=True)
		self._candText = text
		if res.line is not None and not self.locked:
			self._showHighlight(rects)

	def _result_candEnd(self, res):
		"""候選字收起來（按 Esc、選好字）：換回原本游標那一行。選好字的話，接著的游標那一行會再更新。"""
		saved, self._candSaved = self._candSaved, None
		candText, self._candText = self._candText, None
		if saved is None or self._mode != "caret" or not self.history or self.browseIndex is not None:
			return
		if self.history[-1] != candText:
			return  # 已經換顯示別的了
		if len(saved) > 3:
			# 鎖住時叫出的候選字：換回鎖住的那一則
			lockedText, mode, caretOff = saved[3]
			if lockedText:
				self.history[-1] = lockedText
				self._mode, self._caretOff, self._caretRects = mode, caretOff, []
				self._refresh()
			else:
				self.history.pop()
				self._hideFrame()
			return
		first, off, rects = saved
		self._caretOff, self._caretRects, self._caretLine = off, rects, []
		if first:
			self.history[-1] = first
			self._refresh()
		else:
			self.history.pop()
			self._hideFrame()

	@staticmethod
	def _cleanCaret(text, off):
		"""整理字（同 _clean，但不去掉開頭的空白），游標位置跟著換算。"""
		def norm(s):
			return cleanText(s or "").replace("\r\n", "\n").replace("\r", "\n")
		body = norm(text).rstrip("\n\r\v\f  ")
		return body, min(len(norm((text or "")[:off])), len(body))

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
		"""照設定註冊快速鍵（先拿掉舊的）。設定改了、設定檔被改了都重來一次。"""
		self.unregisterHotkeys()
		failed = []
		hid = 0xB000
		for name, keys in hotkeys.allKeys(self.settings).items():
			for key in keys:
				p = hotkeys.parse(key)
				if p is None or not hotkeys.usable(p[0]):
					failed.append((name, key))
					continue
				if self.RegisterHotKey(hid, p[0] | hotkeys.MOD_NOREPEAT, p[1]):
					self._hotkeyIds[hid] = name
				else:
					failed.append((name, key))
				hid += 1
		self.hotkeyFailed = failed
		if failed:
			log.warning("hotkeys not registered: %s", failed)

	def unregisterHotkeys(self):
		"""設定視窗錄新按鍵時先放掉，不然按下去會直接執行。"""
		for hid in self._hotkeyIds:
			self.UnregisterHotKey(hid)
		self._hotkeyIds = {}

	def _onHotkey(self, evt):
		name = self._hotkeyIds.get(evt.GetId())
		fn = getattr(self, "cmd_" + name, None) if name else None
		# 朗讀時按 Ctrl+Alt+… ：按下 Ctrl 就先停了。Ctrl+Alt+S 本來就是要停；換行、調整大小的接著念
		stopped, self._ctrlStopped = self._ctrlStopped, False
		self._stopPlace, self._stopKind = None, ""  # 按 Ctrl 是為了按快速鍵，不是要停
		if stopped and name == "speak":
			return
		if stopped and name in ("next", "previous"):
			self._reading, self._resume = True, None
			self.speakTimer.Start(100)
		if fn:
			fn()
		if stopped and name in ("bigger", "smaller", "zhuyin"):
			self.cmd_speak()

	def cmd_lock(self):
		"""鎖住／解除：鎖住時大字停在這一則，滑鼠移開、在別的視窗打字都不換。"""
		if self.locked:
			self.locked = False
			self._probed = None  # 解除後照滑鼠現在的位置重抓
			self._refresh()
			return
		if not self.active or not self.history or not self.frame.IsShown():
			wx.Bell()  # 沒有大字可以鎖
			return
		self.locked = True
		self._hideAt = None
		self._refresh()

	def cmd_zhuyin(self):
		"""國字旁邊標注音：開／關（存進設定）。"""
		c = self.settings
		c["zhuyin"] = not c["zhuyin"]
		saveSettings(c)
		self._settingsMtime = self._mtime()
		if c["zhuyin"]:
			zhuyin.preload()
		self.pageIndex = 0
		self._refresh()

	def cmd_toggle(self):
		self.locked = False
		self.active = not self.active
		if self.active:
			self._probed = None
			self._show(_("大字顯示已開啟"))
		else:
			self._stopEcho()
			self._stopAuto()
			self._stopReading()
			self._hideFrame()

	# ---- 念出來 ----
	def cmd_speak(self):
		"""從目前這一頁一路念下去（念完這一行接著念下一行）；正在念就停止。停過、還是同一則就從停的地方接著念。"""
		if not self.active or not self.history:
			return
		self._stopEcho()
		if self._reading or self.voice.speaking():
			self._stopReading()
			return
		if not self.voice.ok:
			self._show(_("這台電腦沒有可以用的語音"))
			return
		text = self.currentView()[0]
		off = self._pageStart(self.pageIndex)
		if self._resume and self._resume[0] == text and any(c.isalnum() for c in text[self._resume[1]:]):
			off = self._resume[1]
		elif self._ended == text and self.browseIndex is None and self.grabber.canMove():
			off = None  # 這一則剛念完，文字游標在最後面：從下一則念
		self._resume, self._paused, self._ended, self._endText = None, "", "", ""
		self._reading = True
		self._autoSpeaking = self._capSpeaking = False
		self.auto.cancel()
		self._waitMove = self._fromEnd = off is None
		self._manualPage = False
		if off is None:
			self.grabber.move(1, self._unit(), origin="read")
		else:
			self.voice.speak(text[off:], off)
		self.speakTimer.Start(100)

	def _stopReading(self):
		self._endText = ""
		if self._reading and self.history:
			pos = self.voice.position()
			text = self.currentView()[0]
			self._resume = (text, autoread.stopAt(text, pos)) if pos is not None else None
		self._reading = False
		self._waitMove = False
		self.voice.stop()
		self.speakTimer.Stop()

	def _watchCtrl(self):
		"""按 Ctrl：朗讀、自動朗讀都停。"""
		ctrl = bool(ctypes.windll.user32.GetAsyncKeyState(VK_CONTROL) & 0x8000)
		if ctrl and not self._ctrlDown:
			self._ctrlStopped = self._reading
			self._quietCaret = False
			self._stopPlace, self._stopKind = self._placeOf(), ""
			self._capCtrl = self.settings["capSpeak"] and bool(self.capVoice.last) and not self.capVoice.muted
			if self._capSpeaking:
				self._capSpeaking = False
				self.voice.stop()
			if self._reading:
				self._stopKind = "read"
				self._stopReading()
			elif self._autoOn:
				if self._autoSpeaking and self.speakTimer.IsRunning():  # 念的是大字顯示的字
					pos, text = self.voice.position(), self.currentView()[0]
					if pos is not None:
						self._stopKind, self._resume = "auto", (text, autoread.stopAt(text, pos))
				self._stopAuto()
			self._endText = ""
			if self._stopKind or self._capCtrl:
				self._otherKeys()  # 之前按過的不算
		elif self._capCtrl or self._stopKind:
			if self._otherKeys():
				self._stopPlace, self._stopKind = None, ""  # Ctrl+C 這類組合鍵
				self._capCtrl = False
			elif not ctrl and self._capCtrl:
				self._capCtrl, self._stopKind = False, ""
				self.capVoice.mute()
			elif not ctrl:
				self._paused, self._stopKind = self._stopKind, ""
				place, self._stopPlace = self._stopPlace, None
				if place:
					self._keyAt["nav"] = time.monotonic()  # 游標是移過去的，不是打字：邊打邊念不念
					self.grabber.placeCaret(*place)
		self._ctrlDown = ctrl

	def _byKey(self):
		"""剛開始念用快速鍵換行、翻頁換到的字。"""
		self._keySpeech = True
		self._endText = self.currentView()[0]
		self._modAt = time.monotonic()

	def _spoken(self):
		"""用快速鍵換行、翻頁的字自然念完了：文字游標移到最後面，可以接著寫。"""
		text, self._endText = self._endText, ""
		if not (text and self.settings["endCaret"]) or isinstance(text, MathText):
			return
		if self.browseIndex is None and self.history and self.currentView()[0] == text and self.grabber.canMove():
			self._keyAt["nav"] = time.monotonic()
			self.grabber.placeCaret(self.grabber.cur, text, len(text), True)

	def _result_placed(self, res):
		if self.history and self.currentView()[0] == res.text:
			self._ended = res.text
		self._keyAt["nav"] = time.monotonic()
		self._quietCaret = True  # 一行的最後面也是下一行的最前面：大字留在剛念完的這一行
		self.grabber.caret(self._unit())

	def _placeOf(self):
		"""剛按下 Ctrl：Ctrl+Alt+S、Ctrl+Alt+[ ] 念到哪裡（那一小句的開頭）；不用移游標是 None。"""
		if not (self.settings["stopCaret"] and (self._reading or self._autoSpeaking and self._keySpeech)):
			return None
		if self.browseIndex is not None or not self.history or not self.grabber.canMove():
			return None
		view = self.currentView()[0]
		if isinstance(view, MathText):
			return None
		return self.grabber.cur, view, autoread.stopAt(view, self.voice.position())

	@staticmethod
	def _otherKeys():
		"""除了 Ctrl 還按著或剛按過別的鍵、滑鼠按鍵。"""
		get = ctypes.windll.user32.GetAsyncKeyState
		return any([get(vk) & 0x8001 for vk in range(1, 0xFF) if vk not in CTRL_KEYS])

	# ---- 自動朗讀 ----
	def _autoRead(self, now):
		"""每次計時器都叫：現在自動朗讀有沒有在作用；按 Ctrl 停、換視窗、時間到了就念。"""
		on = self.settings["autoRead"] and self.voice.ok
		if not on:
			if self._autoOn:
				self._stopAuto()
				self.auto.reset()
			self._autoOn = False
			return False
		if not self._autoOn:
			self.auto.reset()
			self._fg = foreground()[0]
			self._autoMovedAt = self._movedAt  # 剛打開：滑鼠動了才念
			self._autoOn = True
		self.auto.mouseDelay = self.settings["autoReadMs"] / 1000
		hwnd, title = foreground()
		if hwnd != self._fg and title:
			self._fg = hwnd
			if hwnd != self.frame.GetHandle():
				self.auto.window(autoread.shortTitle(title), now)
				self.grabber.caret(self._unit())
		got = self.auto.due(now, self._autoSpeaking and not self.voice.heard())
		if got and not self._reading and not nvdaRunning():
			self._sayAuto(got[1])
		if self._autoSpeaking and not self._echoing and self.voice.done():
			self._autoSpeaking = False
		return True

	def _autoCaret(self, res):
		"""焦點或游標那一行：交給 autoread 決定要不要念。"""
		now = time.monotonic()
		active = now - self._inputAt < CARET_WINDOW
		if res.caret is None:
			self.auto.focus(res.key, self._clean(res.text), now, active, self._moveKeyAt)
		elif res.row is not None and now - self._candSeenAt > KEY_RECENT:  # 選字的方向鍵不算
			before = self.auto.state()
			self.auto.row(res.key[0], self._clean(res.row[0]) or (res.speech if res.math else ""), res.row[1], now, self._lineKeyAt, res.name, active)
			if self._autoSpeaking and self.auto.typedSince(before):
				self._stopAuto()  # 開始打字：只有邊打邊念

	def _charCaret(self, res):
		"""按方向鍵移了游標：念游標所在的字。選字時不念。"""
		now = time.monotonic()
		math, said = (res.math, getattr(res, "speech", "")) if res.math or not res.script else res.script
		self.chars.caret(res.key, res.text or "", res.caret, now, res.word, math, said)
		if now - self._candSeenAt < KEY_RECENT:
			self.chars.cancel()

	def _result_switch(self, res):
		"""Alt+Tab 選到的視窗。"""
		if self._autoOn:
			self.auto.switcher(res.key, autoread.shortTitle(self._clean(res.text)), time.monotonic())

	def _sayAuto(self, text):
		self._stopEcho()
		self._keySpeech = False
		self._paused = self._endText = ""
		self._autoSpeaking = True
		self._capSpeaking = False
		view = self.currentView()[0]
		start = autoread.startIn(view, text, self.auto.rowText(), self._caretOff if self._mode == "caret" else None)
		if start is not None and isinstance(view, (MathText, MathLine)):  # 數學式的念法不換成英文語音
			if isinstance(view, MathText):
				text = MathText(text, view.mathml)
			else:
				text = withMath(text, [(a - start, b - start, m) for a, b, m in spansOf(view) if a >= start and b - start <= len(text)])
		self.voice.speak(text, start or 0)
		if start is None:
			self.speakTimer.Stop()  # 大字顯示的是別的字：不要照這次的念法翻頁
		else:
			self._manualPage = False
			self.speakTimer.Start(100)  # 好幾頁的字：大字跟著翻頁

	def _stopAuto(self):
		self._endText = ""
		self.auto.cancel()
		if self._autoSpeaking:
			self._autoSpeaking = False
			self.voice.stop()

	def cmd_autoRead(self):
		"""自動朗讀開／關（存進設定）。"""
		c = self.settings
		c["autoRead"] = not c["autoRead"]
		saveSettings(c)
		self._settingsMtime = self._mtime()
		text = "自動朗讀：開" if c["autoRead"] else "自動朗讀：關"
		if self.active and not self.locked:
			self._show(text)
		self._stopAuto()
		if not self.voice.ok:
			self._show("這台電腦沒有可以用的語音")
		elif c["autoRead"] and nvdaRunning():
			self._show("自動朗讀：開（NVDA 開著的時候不念）")
		else:
			self._sayEcho(typeecho.SENTENCE, text)

	# ---- 邊打邊念 ----
	def echoOn(self):
		return any(self.settings[k] for k in ECHO_KEYS)

	def _watchKeys(self, now):
		"""記下剛剛有沒有按過 Enter、刪除、方向鍵或滑鼠、貼上或復原。"""
		def pressed(vk):
			return bool(ctypes.windll.user32.GetAsyncKeyState(vk) & 0x8001)
		if self._candText is not None or self.grabber.candidatesOpen():
			self._candSeenAt = now
		if pressed(VK_ENTER):
			self._keyAt["enter"] = now
			if now - self._candSeenAt > CAND_ENTER:  # 看到 Enter 時候選字常常已經收起來了：那是選字，不是送出
				self._commitAt = now
		if pressed(VK_SPACE):
			self._spaceAt = now
			if self.settings["echoComposition"]:
				self._tone = (TONE_KEYS[VK_SPACE], now)
		if any([pressed(vk) for vk in ERASE_KEYS]):
			self._keyAt["erase"] = now
		nav = [vk for vk in NAV_KEYS if pressed(vk)]
		if nav:
			self._keyAt["nav"] = now
			if max(nav) > 2:  # 1、2 是滑鼠按鍵
				self._moveKeyAt = now
				keys = [vk for vk in nav if vk in charread.KEYS]
				if keys and self.settings["caretChar"]:
					down = ctypes.windll.user32.GetAsyncKeyState
					self.chars.pressed(now, keys, bool(down(VK_CONTROL) & 0x8000), bool(down(VK_SHIFT) & 0x8000))
				else:
					self._lineKeyAt = now
		if self.settings["echoComposition"]:
			for vk, tone in TONE_KEYS.items():
				if vk != VK_SPACE and pressed(vk):
					self._tone = (tone, now)
		undo = any([pressed(vk) for vk in UNDO_KEYS])
		if undo and ctypes.windll.user32.GetAsyncKeyState(VK_CONTROL) & 0x8000:
			self._keyAt["paste"] = now

	def _typeEcho(self, res):
		"""游標那一段變了：要念的念出來。"""
		if res.para is None:
			return
		now = time.monotonic()
		recent = {k: now - at < (0.4 if k == "nav" else KEY_RECENT) for k, at in self._keyAt.items()}
		# 組字中讀不到字：記事本看組字小視窗。LINE 靠系統游標猜，前面的字被丟出組字區時會有一下子猜不到，
		# 沒按 Enter 的話多等一會兒才當成送出
		composing = not res.composition and bool(magnifier.compositionRect() or self._caretComp)
		if not res.composition and not composing and not recent["enter"] and now - self._compSeenAt < 0.5:
			composing = True
		if now - self._inputAt > KEY_RECENT and now - self._compSeenAt > KEY_RECENT:
			recent["paste"] = True  # 最近沒有按鍵：是程式自己改的字，不念
		before = self.echo.state()
		said = self.echo.update(res.para, now, composing=composing, chars=self.settings["echoChars"],
			sentences=self.settings["echoSentences"], symbols=self.settings["echoComposition"], letters=self.settings["echoLetters"],
			tones=self.settings["echoTone"], tone=self._tone[0] if now - self._tone[1] < 0.5 else None,
			roots=ime.cangjie(), spaceAt=self._spaceAt, enterAt=self._commitAt, **recent)
		if self.echo.state() != before:
			# 這次的改變已經算進去了：之後打的字不受這次按鍵影響
			self._keyAt["nav"] = self._keyAt["paste"] = 0.0
		if len(said) > 1 and said[0][0] == typeecho.TONE:
			# 聲調和成的字當一句念，中間不停頓；前一個字還沒念完（打得快）就不念聲調
			tone, char = said.pop(0)[1], said[0][1]
			if not (self._echoing and self._echoKind == typeecho.CHAR and not self.voice.heard()):
				self._sayEcho(typeecho.CHAR, f"{tone} {char}")
				if not self._echoPending:
					self._echoTone = tone, char
				said.pop(0)
		for kind, text in said:
			self._sayEcho(kind, text)

	def _watchIme(self, now):
		"""切換了輸入法、中文／英文模式：念出來。"""
		def pressed(vk):
			return bool(ctypes.windll.user32.GetAsyncKeyState(vk) & 0x8001)
		if any([pressed(vk) for vk in (VK_SHIFT, VK_CONTROL, VK_CAPITAL)]):
			self._modeKeyAt = now
		if now - self._imePolledAt < IME_POLL or self._imeMode is not None and now - self._inputAt > CARET_WINDOW:
			return
		self._imePolledAt = now
		cur = ime.current()
		if cur is None:
			return
		if cur != self._ime:
			first, self._ime = self._ime is None, cur
			self._imeMode = None
			self._imeSwitchAt = 0.0 if first else now
			return
		if self._imeSwitchAt and now - self._imeSwitchAt < IME_SETTLE:
			return
		hwnd = magnifier.focusHwnd()
		mode = (hwnd, bool(hwnd) and magnifier.imeChinese(hwnd))
		old, self._imeMode = self._imeMode, mode
		word = ("中文" if mode[1] else "英文") if cur[1] else ""
		if self._imeSwitchAt:
			self._imeSwitchAt = 0.0
			self._sayEcho(typeecho.SENTENCE, " ".join(s for s in (ime.name(cur[0]), word) if s))
		elif old and old[0] == hwnd and old[1] != mode[1] and now - self._modeKeyAt < KEY_RECENT:
			# 換了視窗、移到不能打中文的欄位（密碼）不算切換
			self._sayEcho(typeecho.SENTENCE, word)

	def _sayEcho(self, kind, text):
		if self._reading:
			self._stopReading()
		busy = self._echoing and not self.voice.heard()
		small = (typeecho.SYMBOL, typeecho.TONE)
		if self._echoPending and not busy and kind in small + (typeecho.CHAR,):
			# 前一個字剛念完、排隊的字（標點）還沒輪到：先念它，不要被新打的蓋掉
			waiting, self._echoPending = self._echoPending, ""
			self._sayEcho(typeecho.CHAR, waiting)
			busy = True
		if busy and kind == typeecho.SYMBOL and self._echoTone:
			tone, char = self._echoTone
			if (self.voice.position() or 0) <= len(tone):
				# 聲調還沒念完就打下一個字了：直接念組好的字
				self.voice.speak(char)
				self._echoTone = None
		if busy and kind in small and self._echoKind not in (typeecho.SYMBOL, typeecho.SENTENCE):
			# 正在念字：不打斷。注音符號等念完再念（只留最新的），聲調就不念了
			if kind == typeecho.SYMBOL:
				self._echoSymbol = text
			return
		self._echoSymbol = ""  # 打了新的：舊的符號不用再念
		if busy and kind == typeecho.CHAR and self._echoKind not in (typeecho.SENTENCE, typeecho.SYMBOL):
			# 打得比念得快：接在後面一起念，不打斷念到一半的字
			self._echoPending += text if not text.isascii() else f" {text} "
			return
		self._echoPending = ""
		self._echoTone = None
		self._autoSpeaking = self._capSpeaking = False
		self._endText = ""
		self.auto.typed()
		self._echoing = True
		self._echoKind = kind
		self.voice.speak(text)
		self.echoTimer.Start(30)

	def _onEchoTimer(self, evt):
		if not self._echoing:
			self.echoTimer.Stop()
			return
		heard = self.voice.heard()  # 每次都要問：嘴形動過又停了才知道念完，等有字排隊才問就錯過了
		if (self._echoPending or self._echoSymbol) and heard or self.voice.done():
			self._echoTone = None
			if self._echoPending:
				text, self._echoPending = self._echoPending, ""
				self._echoKind = typeecho.CHAR
				self.voice.speak(text)
			elif self._echoSymbol:
				text, self._echoSymbol = self._echoSymbol, ""
				self._echoKind = typeecho.SYMBOL
				self.voice.speak(text)
			else:
				self._echoing = False
				self.echoTimer.Stop()

	def _stopEcho(self):
		if self._echoing:
			self._echoing = False
			self._echoPending = self._echoSymbol = ""
			self.echoTimer.Stop()
			self.voice.stop()

	def cmd_typeEcho(self):
		"""邊打邊念開／關（存進設定）：關掉時記住開的是哪些，再按一次開回來。"""
		c = self.settings
		if self.echoOn():
			c["echoLast"] = " ".join(k for k in ECHO_KEYS if c[k])
			for k in ECHO_KEYS:
				c[k] = False
			text = "邊打邊念：關"
		else:
			last = [k for k in ECHO_KEYS if k in c["echoLast"].split()] or DEFAULTS["echoLast"].split()
			for k in ECHO_KEYS:
				c[k] = k in last
			text = "邊打邊念：開"
		saveSettings(c)
		self._settingsMtime = self._mtime()
		self.echo.reset()
		if self.active and not self.locked:
			self._show(text)
		if not self.voice.ok:
			self._show("這台電腦沒有可以用的語音")
			return
		self._stopEcho()
		self._sayEcho(typeecho.SENTENCE, text)

	def cmd_echoSymbols(self):
		"""念／不念組字中的注音、字根（存進設定）。"""
		self._toggleEcho("echoComposition", "念組字", "不念組字")

	def cmd_echoLetters(self):
		"""念／不念英文字母（存進設定）。"""
		self._toggleEcho("echoLetters", "念英文字母", "不念英文字母")

	def cmd_capSpeak(self):
		"""念出字幕開／關（存進設定）。"""
		self._toggleEcho("capSpeak", "念出字幕：開", "念出字幕：關")

	def cmd_caretChar(self):
		"""上下左右鍵念游標所在的字：開／關（存進設定）。"""
		self.chars.reset()
		self._toggleEcho("caretChar", "方向鍵念字：開", "方向鍵念字：關")

	def cmd_mathCaps(self):
		"""數學式的大寫字母念不念「大寫」：自動 → 一律念 → 一律不念（存進設定）。"""
		c = self.settings
		i = (mathspeech.CAPITALS.index(c["mathCaps"]) + 1) % len(mathspeech.CAPITALS)
		c["mathCaps"] = mathspeech.capitals = mathspeech.CAPITALS[i]
		saveSettings(c)
		self._settingsMtime = self._mtime()
		self._probed = None  # 滑鼠指著的那一行重抓，念法才會換
		text = "數學式的大寫：" + ("自動", "一律念", "一律不念")[i]
		if self.active and not self.locked:
			self._show(text)
		self._stopEcho()
		if self.voice.ok:
			self._sayEcho(typeecho.SENTENCE, text)

	def _toggleEcho(self, key, on, off):
		c = self.settings
		c[key] = not c[key]
		saveSettings(c)
		self._settingsMtime = self._mtime()
		self.echo.reset()
		text = on if c[key] else off
		if self.active and not self.locked:
			self._show(text)
		self._stopEcho()
		if self.voice.ok:
			self._sayEcho(typeecho.SENTENCE, text)

	def _onSpeakTimer(self, evt):
		if self.voice.done():
			if not self._reading:
				self.speakTimer.Stop()
				self._spoken()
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
		if self._capSpeaking and text != self._capSaid:
			return
		if pos is None or pos < 0 or self._manualPage or f.layoutText != text or f.pageCount < 2:
			return
		loc = f.locate(pos)
		if loc and f.pageOf(loc[0]) > self.pageIndex:
			self.pageIndex = f.pageOf(loc[0])
			self._refresh()

	def _pageStart(self, page):
		"""第 page 頁第一個字在原文的位置。"""
		f = self.frame
		text = self.currentView()[0]
		if page <= 0 or f.layoutText != text or not f.lines:
			return 0
		target = f.pageStarts[min(page, len(f.pageStarts) - 1)]
		lo, hi = 0, len(text)
		while lo < hi:
			mid = (lo + hi) // 2
			loc = f.locate(mid)
			if loc and loc[0] >= target:
				hi = mid
			else:
				lo = mid + 1
		return lo

	# ---- 翻頁、往前後一行 ----
	def _turned(self):
		self._manualPage = True
		self._resume, self._paused, self._ended, self._endText = None, "", "", ""
		self._refresh()
		if self._reading or self._autoOn or (self.voice.speaking() and not self._echoing):
			# 正在念、自動朗讀開著（停下來之後再按也一樣）：從翻到的這一頁念，念到下一頁時照樣自動翻
			self._stopEcho()
			self.auto.cancel()
			self._autoSpeaking = self._autoOn and not self._reading
			self._capSpeaking = False
			text = self.currentView()[0]
			off = self._pageStart(self.pageIndex)
			self.voice.speak(text[off:], off)
			self._manualPage = False
			self._keySpeech = True
			if not self._reading:
				self._byKey()
			self.speakTimer.Start(100)

	def _continue(self):
		"""按 Ctrl 停下來之後按下一頁：先從停的地方（文字游標）接著念，還沒念的才不會跳過。"""
		kind, self._paused = self._paused, ""
		text = self.currentView()[0]
		if not kind or self.voice.speaking() or not self._resume or self._resume[0] != text:
			return False
		if kind == "read":
			self.cmd_speak()
			return True
		off, self._resume = self._resume[1], None
		if not self._autoOn or not any(c.isalnum() for c in text[off:]):
			return False
		self._stopEcho()
		self.auto.cancel()
		self._autoSpeaking = True
		self._byKey()
		self._manualPage = False
		self.voice.speak(text[off:], off)
		self.speakTimer.Start(100)
		return True

	def cmd_next(self):
		"""下一頁；最後一頁再往後就是原文的下一行。"""
		if not self.active or not self.history or self._continue():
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
		size = c["fontSize"]
		fit = getattr(self.frame.pic, "fit", 1) if self.frame.IsShown() else 1
		if fit < 1:
			# 數學式已經放到螢幕放得下的最大：再放大也不會變，字級不要一直加上去；
			# 縮小從看到的大小開始算，按一次就看得到變小
			if factor > 1:
				wx.Bell()
				return
			size *= fit
		c["fontSize"] = min(hi, max(lo, round(size * factor)))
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
			mathspeech.capitals = self.settings["mathCaps"]
			self.voice.pitch = self.settings["capsPitch"]
			self.voice.configure(self.settings["voice"], self.settings["rate"], english=self.settings["voiceEnglish"])
			self._registerHotkeys()
			if self.settings["zhuyin"]:
				zhuyin.preload()
			self._refresh()

	def cmd_settings(self, page=0):
		"""設定對話框（已經開著就叫到前面）。"""
		if self._dialog:
			self._dialog.Raise()
			return
		old = dict(self.settings)
		self._dialog = dlg = settingsdlg.SettingsDialog(self, page)
		try:
			dlg.Raise()
			ok = dlg.ShowModal() == wx.ID_OK
			applied = dlg.applied
			reopen = dlg.reopen
			page = dlg.book.GetSelection()
		finally:
			self._dialog = None
			dlg.Destroy()
		if reopen:
			wx.CallAfter(self.cmd_settings, page)
			return
		if not ok:
			if not applied:
				self.settings = old  # 按過「套用」的已經存了，取消不還原
			return
		self._applySettings()

	def _applySettings(self):
		c = self.settings
		mathspeech.capitals = c["mathCaps"]
		self.voice.pitch = c["capsPitch"]
		saveSettings(c)
		self._settingsMtime = self._mtime()
		self.voice.configure(c["voice"], c["rate"], english=c["voiceEnglish"])
		self._registerHotkeys()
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

	# ---- NVDA 的大字顯示附加元件也在執行 ----
	def _onAddonTimer(self, evt):
		if self._addonAsked or not self.settings["askAboutAddon"] or self._dialog or self._download:
			return
		if not addonRunning():
			return
		self._addonAsked = True  # 按「不要」：這次開著的期間不再問
		self.addonTimer.Stop()
		log.info("NVDA Large Print add-on is running")
		self._dialog = dlg = settingsdlg.AddonFoundDialog(autostart.enabled())
		try:
			dlg.Raise()
			close = dlg.ShowModal() == wx.ID_OK
			noAutostart = dlg.noAutostart.GetValue() if dlg.noAutostart else False
		finally:
			self._dialog = None
			dlg.Destroy()
		if close:
			if noAutostart:
				autostart.setEnabled(False)
			wx.CallAfter(self.quit)

	# ---- 多組設定、匯出匯入 ----
	def currentProfile(self):
		"""現在的設定跟哪一組一樣（換過以後又改了就不算）；都不一樣回傳 None。"""
		now = snapshot(self.settings)
		for name, snap in self.settings["profiles"].items():
			if snapshot(fromSnapshot(snap, self.settings)) == now:
				return name
		return None

	def useProfile(self, name, fromDialog=False):
		if self._dialog and not fromDialog:
			self._dialog.Raise()
			return
		snap = self.settings["profiles"].get(name)
		if snap is None:
			return
		self.settings = fromSnapshot(snap, self.settings)
		self._applySettings()
		self._show(f"換成「{name}」這一組設定")

	def cmd_profile(self):
		"""換下一組設定（快速鍵預設沒有，可以在設定裡加）。"""
		names = list(self.settings["profiles"])
		if not names:
			self._show("還沒有存好的設定。在設定的「多組設定」按「把現在的設定存成一組」。")
			return
		cur = self.currentProfile()
		i = names.index(cur) + 1 if cur in names else 0
		self.useProfile(names[i % len(names)])

	def saveProfile(self, name):
		profiles = dict(self.settings["profiles"])
		profiles[name] = snapshot(self.settings)
		self.settings["profiles"] = profiles
		saveSettings(self.settings)
		self._settingsMtime = self._mtime()

	def deleteProfile(self, name):
		profiles = dict(self.settings["profiles"])
		profiles.pop(name, None)
		self.settings["profiles"] = profiles
		saveSettings(self.settings)
		self._settingsMtime = self._mtime()

	def resetSettings(self):
		"""全部還原成預設值：這台電腦自己的設定（存好的組、自動檢查更新…）照舊。"""
		self.settings = fromSnapshot({}, self.settings)
		self._applySettings()
		log.info("settings reset to defaults")

	def exportSettings(self, path):
		"""現在的設定＋所有存好的組，存成一個檔（給另一台電腦匯入）。"""
		data = {
			"format": EXPORT_FORMAT, "version": VERSION,
			"settings": snapshot(self.settings), "profiles": self.settings["profiles"],
		}
		with open(path, "w", encoding="utf-8") as f:
			json.dump(data, f, ensure_ascii=False, indent="\t")

	@staticmethod
	def readExport(path):
		"""讀匯出的檔；不是大字顯示的設定檔就丟 ValueError。"""
		with open(path, encoding="utf-8-sig") as f:
			data = json.load(f)
		if not isinstance(data, dict) or data.get("format") != EXPORT_FORMAT:
			raise ValueError("這不是大字顯示匯出的設定檔")
		profiles = data.get("profiles")
		if not isinstance(profiles, dict):
			profiles = {}
		profiles = {str(n): snap for n, snap in profiles.items() if isinstance(snap, dict)}
		settings = data.get("settings") if isinstance(data.get("settings"), dict) else {}
		return settings, profiles

	def importSettings(self, settings, profiles):
		"""匯入：現在的設定換成檔案裡的，同名的組換成檔案裡的，其他組留著。"""
		c = fromSnapshot(settings, self.settings)
		merged = dict(self.settings["profiles"])
		merged.update(profiles)
		c["profiles"] = merged
		self.settings = c
		self._applySettings()

	# ---- 自動更新 ----
	def _autoCheckUpdate(self):
		if self.settings["checkUpdates"] and updater.due(self.updateState):
			updater.checkAsync(VERSION, lambda info, err: wx.CallAfter(self._onUpdateChecked, info, err, False))

	def cmd_about(self):
		"""通知區選單「關於」：版本、說明與回報問題的網址、記錄檔位置（回報問題時老師要知道是哪一版）。"""
		home = f"https://github.com/{updater.REPO}"
		dlg = wx.MessageDialog(None,
			f"{APP_NAME} {VERSION}\n\n"
			f"說明與下載：{home}\n"
			f"回報問題：{home}/issues\n"
			f"記錄檔：{LOG_FILE}\n\n"
			"回報問題時，可以按「診斷資訊」複製版本、Windows、螢幕、設定這些資料貼上。",
			f"關於{APP_NAME}", wx.YES_NO | wx.CANCEL | wx.CANCEL_DEFAULT | wx.ICON_INFORMATION | wx.STAY_ON_TOP)
		dlg.SetYesNoCancelLabels("開啟說明網頁(&W)", "診斷資訊(&D)…", "關閉")
		ans = dlg.ShowModal()
		dlg.Destroy()
		if ans == wx.ID_YES:
			webbrowser.open(home)
		elif ans == wx.ID_NO:
			self.cmd_diagnostics()

	def cmd_diagnostics(self):
		"""回報問題用的診斷資訊：先給老師看過內容，再複製。"""
		if self._dialog:
			self._dialog.Raise()
			return
		self._dialog = dlg = diagnostics.DiagnosticsDialog(
			diagnostics.collect(self, APP_NAME, LOG_FILE, snapshot(self.settings)), LOG_FILE)
		try:
			dlg.Raise()
			dlg.ShowModal()
		finally:
			self._dialog = None
			dlg.Destroy()

	def cmd_checkUpdate(self):
		"""通知區選單「檢查更新」：馬上查，查完一定告訴使用者結果。"""
		if self.newVersion:
			self.cmd_update()
			return
		updater.checkAsync(VERSION, lambda info, err: wx.CallAfter(self._onUpdateChecked, info, err, True))

	def _onUpdateChecked(self, info, err, manual):
		if err is None:
			self.updateState.set("checkedAt", time.time())
		if info:
			self.newVersion = info
			if manual:
				self.cmd_update()
			else:
				self.tray.ShowBalloon(f"{APP_NAME}有新版 {info['version']}",
					"點這裡更新。也可以在通知區的「大」圖示按右鍵，選「更新」。")
			return
		if manual:
			if err is not None:
				wx.MessageBox(f"查不到新版的資訊（網路沒有連上？）。\n\n{err}", APP_NAME, wx.ICON_WARNING)
			else:
				wx.MessageBox(f"已經是最新版（{VERSION}）。", APP_NAME)

	def cmd_update(self):
		"""下載新版、換掉舊檔案、重新開啟。"""
		info = self.newVersion
		if not info or self._download or self._dialog:
			return
		if not updater.canSelfUpdate():
			if wx.MessageBox(f"有新版 {info['version']}（現在是 {VERSION}）。\n\n"
					"這一份不能自己更新（資料夾不能寫入）。要打開下載網頁嗎？",
					APP_NAME, wx.YES_NO | wx.ICON_INFORMATION) == wx.YES:
				webbrowser.open(info["page"])
			return
		mb = max(1, round((info.get("size") or 0) / 1048576))
		if wx.MessageBox(f"要更新到 {info['version']} 嗎？（現在是 {VERSION}）\n\n"
				f"會下載大約 {mb} MB。下載好以後，大字顯示會先關掉，換好新版再自動打開；設定不會變。",
				APP_NAME, wx.YES_NO | wx.ICON_QUESTION) != wx.YES:
			return
		self._download = dl = updater.Download(info)
		total = dl.total or 1
		prog = wx.ProgressDialog(APP_NAME, "正在下載新版…", maximum=1000,
			style=wx.PD_APP_MODAL | wx.PD_CAN_ABORT | wx.PD_AUTO_HIDE | wx.PD_ELAPSED_TIME)
		try:
			while not dl.done:
				total = dl.total or total
				pct = min(999, dl.progress * 1000 // max(1, total))
				ok, _skip = prog.Update(pct, f"正在下載新版…（{dl.progress / 1048576:.1f} / {total / 1048576:.1f} MB）")
				if not ok:
					dl.cancelled = True
					break
				wx.MilliSleep(100)
				wx.Yield()
		finally:
			prog.Destroy()
		while not dl.done:
			wx.MilliSleep(50)
		self._download = None
		if dl.cancelled:
			return
		if dl.error or not dl.newDir:
			wx.MessageBox(f"更新失敗：{dl.error}\n\n可以到下載網頁自己下載新版。", APP_NAME, wx.ICON_WARNING)
			return
		updater.install(dl.newDir)
		self.quit()

	def cmd_quit(self):
		if not self._quitting:
			self._quitting = True
			wx.CallAfter(self._closeAndQuit)  # 等快速鍵的事件處理完再關

	def _closeAndQuit(self):
		"""設定視窗開著：先關掉（等於按取消，沒存的不存），裡面又開了別的視窗就從最上面的關起，全部關好再結束。"""
		if not self._dialog:
			self.quit()
			return
		opened = [w for w in wx.GetTopLevelWindows() if isinstance(w, wx.Dialog) and w.IsModal()]
		# 訊息視窗、選檔案、選顏色是 Windows 的視窗，不能替使用者回答
		if not opened or not opened[-1].IsEnabled():
			self._quitting = False
			self._show("還有一個視窗等你回答，先關掉它，再結束大字顯示")
			return
		opened[-1].EndModal(wx.ID_CANCEL)
		wx.CallLater(50, self._closeAndQuit)

	def quit(self):
		self.mouseTimer.Stop()
		self.speakTimer.Stop()
		self.echoTimer.Stop()
		self.settingsTimer.Stop()
		self.highlightTimer.Stop()
		self.addonTimer.Stop()
		self.voice.stop()
		self.grabber.stop()
		self.unregisterHotkeys()
		self.tray.RemoveIcon()
		self.tray.Destroy()
		self.frame.Destroy()
		self.highlight.Destroy()
		self.magnifier.destroy()
		self.painter.close()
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
		self.SetIcon(makeIcon(), f"{APP_NAME} {VERSION}")
		# 在圖示上點兩下：開設定
		self.Bind(wx.adv.EVT_TASKBAR_LEFT_DCLICK, lambda evt: wx.CallAfter(ctl.cmd_settings))
		# 點「有新版」的提示：更新
		self.Bind(wx.adv.EVT_TASKBAR_BALLOON_CLICK, lambda evt: wx.CallAfter(ctl.cmd_update))

	def CreatePopupMenu(self):
		m = wx.Menu()
		c = self.ctl.settings

		def k(name):
			key = hotkeys.menuKey(c, name)
			if not key:
				return ""
			# wx 看不懂的寫法（NumPad5）放在 \t 後面會跳警告：改寫在括號裡
			return "\t" + key if wx.AcceleratorEntry().FromString(key) else f"（{key}）"
		items = [
			(("關閉大字顯示" if self.ctl.active else "開啟大字顯示") + k("toggle"), self.ctl.cmd_toggle),
			(("解除鎖定" if self.ctl.locked else "鎖住大字") + k("lock"), self.ctl.cmd_lock),
			("從這裡念下去／停止" + k("speak"), self.ctl.cmd_speak),
			("下一行" + k("next"), self.ctl.cmd_next),
			("上一行" + k("previous"), self.ctl.cmd_previous),
			(("改成抓一行" if c["paragraph"] else "改成抓整段") + k("unit"), self.ctl.cmd_unit),
			(("關掉自動朗讀" if c["autoRead"] else "自動朗讀") + k("autoRead"), self.ctl.cmd_autoRead),
			(("關掉邊打邊念" if self.ctl.echoOn() else "邊打邊念") + k("typeEcho"), self.ctl.cmd_typeEcho),
			("字放大" + k("bigger"), self.ctl.cmd_bigger),
			("字縮小" + k("smaller"), self.ctl.cmd_smaller),
			(("關掉注音" if c["zhuyin"] else "國字旁邊標注音") + k("zhuyin"), self.ctl.cmd_zhuyin),
			None,
			("設定…" + k("settings"), self.ctl.cmd_settings),
			"profiles",
			(f"更新到 {self.ctl.newVersion['version']}…" if self.ctl.newVersion else "檢查更新…", self.ctl.cmd_checkUpdate),
			(f"關於{APP_NAME} {VERSION}…", self.ctl.cmd_about),
			("診斷資訊（回報問題用）…", self.ctl.cmd_diagnostics),
			None,
			("結束" + k("quit"), self.ctl.cmd_quit),
		]
		for it in items:
			if it is None:
				m.AppendSeparator()
				continue
			if it == "profiles":
				m.AppendSubMenu(self._profileMenu(), "換一組設定" + k("profile"))
				continue
			label, fn = it
			mi = m.Append(wx.ID_ANY, label)
			self.Bind(wx.EVT_MENU, lambda evt, f=fn: f(), mi)
		return m

	def _profileMenu(self):
		sub = wx.Menu()
		names = list(self.ctl.settings["profiles"])
		if not names:
			mi = sub.Append(wx.ID_ANY, "（還沒有。在設定的「多組設定」存）")
			mi.Enable(False)
			return sub
		cur = self.ctl.currentProfile()
		for name in names:
			mi = sub.AppendCheckItem(wx.ID_ANY, name.replace("&", "&&"))
			mi.Check(name == cur)
			self.Bind(wx.EVT_MENU, lambda evt, n=name: self.ctl.useProfile(n), mi)
		return sub


def useWxChinese():
	"""wx 自己畫的對話框（輸入文字、選一個、下載進度）的按鈕用中文。
	wxPython 開啟時把語系設回 C、也不載入自己的翻譯檔，這些按鈕原本是英文的 OK、Cancel。
	只載入 wx 的翻譯（wxstd.mo），不改 C 語系（數字、日期的寫法不變）。"""
	if getattr(sys, "frozen", False):
		prefix = os.path.join(sys._MEIPASS, "wx", "locale")
	else:
		prefix = os.path.join(os.path.dirname(wx.__file__), "locale")
	try:
		wx.FileTranslationsLoader.AddCatalogLookupPathPrefix(prefix)
		tr = wx.Translations()
		wx.Translations.Set(tr)
		tr.SetLanguage("zh_TW")
		if not tr.AddStdCatalog():
			log.warning("wx translations not found in %s", prefix)
	except Exception:
		log.warning("wx translations failed", exc_info=True)


def main():
	os.makedirs(DATA_DIR, exist_ok=True)
	logging.basicConfig(
		filename=LOG_FILE, filemode="w", encoding="utf-8", level=logging.INFO,
		format="%(asctime)s %(levelname)s %(name)s: %(message)s",
	)
	log.info("Large Print app %s", VERSION)
	app = wx.App(False)
	useWxChinese()
	checker = wx.SingleInstanceChecker("LargePrintApp-" + wx.GetUserId())
	if checker.IsAnotherRunning():
		wx.MessageBox("大字顯示已經在執行了（在工作列右下角的通知區）。", APP_NAME)
		return
	Controller()
	app.MainLoop()


if __name__ == "__main__":
	main()
