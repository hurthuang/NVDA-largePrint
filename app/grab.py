# 抓字：UI Automation 找到那個點的元件，用 TextPattern 從那個點撐成一行（或一段）。
# 沒有 TextPattern 的：傳統 Edit 控制項（舊記事本）用 EM_CHARFROMPOS＋EM_GETLINE，
# 按鈕、選單、清單項目這類用名稱。
# 記得目前讀到哪一行（cur），鍵盤可以往下一行、上一行移，畫面上的位置（rects）給外框和滑鼠游標用。
# 全部在背景執行緒跑（UIA 跨程序呼叫，卡住時不擋畫面）。

import ctypes
import ctypes.wintypes as wt
import logging
import os
import threading
import time

import comtypes
import comtypes.client

import autoread
import captions
import ia2
import magnifier
import mathspeech
import superscript
import wordmath
from typeecho import NAMES

log = logging.getLogger("largePrint.app")

user32 = ctypes.windll.user32
user32.SendMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
user32.SendMessageW.restype = ctypes.c_ssize_t
user32.ScreenToClient.argtypes = [wt.HWND, ctypes.POINTER(wt.POINT)]
user32.ClientToScreen.argtypes = [wt.HWND, ctypes.POINTER(wt.POINT)]
user32.GetClientRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
user32.PostMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
user32.WindowFromPoint.argtypes = [wt.POINT]
user32.WindowFromPoint.restype = wt.HWND
user32.GetAncestor.argtypes = [wt.HWND, wt.UINT]
user32.GetAncestor.restype = wt.HWND
user32.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]

TAIL = "\ufffc\r\n \u3000\xa0"  # 一段結尾的換行、空白、圖示（佔位字元）
UNIT_CHAR = 0
UNIT_WORD = 2
UNIT_LINE = 3
UNIT_PARAGRAPH = 4
TEXT_PATTERN = 10014
SCROLL_ITEM_PATTERN = 10017
SCROLL_PATTERN = 10004
SCROLL_SMALL_DECREMENT, SCROLL_NO_AMOUNT, SCROLL_SMALL_INCREMENT = 1, 2, 4
IS_TEXT_PATTERN_AVAILABLE = 30040
IS_SUBSCRIPT, IS_SUPERSCRIPT = 40016, 40017  # 文字的格式
VALUE_IS_READ_ONLY = 30046
IS_VALUE_PATTERN_AVAILABLE = 30043
ENDPOINT_START, ENDPOINT_END = 0, 1
EM_GETFIRSTVISIBLELINE = 0xCE
EM_GETLINECOUNT = 0xBA
EM_LINEINDEX, EM_GETLINE, EM_LINELENGTH, EM_LINESCROLL = 0xBB, 0xC4, 0xC1, 0xB6
EM_POSFROMCHAR, EM_CHARFROMPOS = 0xD6, 0xD7
EM_GETSEL, EM_LINEFROMCHAR = 0xB0, 0xC9
EM_SETSEL, EM_SCROLLCARET = 0xB1, 0xB7
WM_GETTEXT, WM_GETTEXTLENGTH = 0x0D, 0x0E
EDIT_CLASSES = ("edit", "tedit", "thunderrt6textbox")
LEGACY_PATTERN = 10018
IS_LEGACY_AVAILABLE = 30090
# 沒有 TextPattern 時試 IAccessible2 的元件：LibreOffice 的段落是 Custom，標題、表格裡的字可能是 Text，
# 文件本身要往下找游標或滑鼠所在的段落
IA2_TYPES = (50025, 50020, 50030)
IA2_WINDOWS = ("soffice.bin",)

# 沒有 TextPattern 時，這些控制項用名稱（按鈕、連結、選單、清單項目…）；
# 視窗、窗格、群組、文件的名稱多半是標題，指到空白處會一直跳出來，不用
# 切換視窗的畫面（Alt+Tab、工作檢視）
SWITCHERS = ("XamlExplorerHostIslandWindow", "MultitaskingViewFrame", "TaskSwitcherWnd")
NAME_TYPES = {
	50000,  # Button
	50002,  # CheckBox
	50003,  # ComboBox
	50005,  # Hyperlink
	50006,  # Image
	50007,  # ListItem
	50011,  # MenuItem
	50013,  # RadioButton
	50019,  # TabItem
	50020,  # Text
	50022,  # ToolTip
	50024,  # TreeItem
	50029,  # DataItem
	50031,  # SplitButton
	50035,  # HeaderItem
}

# 滑鼠指到時讀名稱、不讀文字範圍的：按鈕、勾選框、下拉式方塊、選項按鈕、分頁、分割按鈕
CONTROL_TYPES = {50000, 50002, 50003, 50013, 50019, 50031}

# 點在行和行之間、字的旁邊（離某一行不到一行高）：不算抓到，也不算沒有字，大字維持原本的
KEEP = object()

# Windows 11 新版輸入法（微軟注音）的候選字：TextInputHost 裡的清單，選字時焦點跟著選到的字
IME_HOSTS = ("textinputhost.exe",)
# 終端機的畫面一直在重畫（執行結果、轉圈圈），分不出哪些是打的字：不做邊打邊念
TERMINALS = ("windowsterminal.exe", "openconsole.exe", "conhost.exe", "wezterm-gui.exe", "alacritty.exe")
COMPOSITION_READABLE = {"winword.exe", "msedge.exe", "chrome.exe", "brave.exe"}  # 組字中的字也讀得到，不用猜有沒有在組字
MENU_OPENED = 20003
TREE_DESCENDANTS = 4
CAND_PANEL = "TEMPLATE_PART_CandidatePanel"
_procNames = {}


def processName(pid):
	"""程式的檔名（小寫）；記住，不用每次問。"""
	name = _procNames.get(pid)
	if name is None:
		name = ""
		kernel32 = ctypes.windll.kernel32
		h = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
		if h:
			buf = ctypes.create_unicode_buffer(260)
			n = wt.DWORD(260)
			if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)):
				name = os.path.basename(buf.value).lower()
			kernel32.CloseHandle(h)
		if len(_procNames) > 500:
			_procNames.clear()
		_procNames[pid] = name
	return name


def windowProcess(hwnd):
	"""視窗所屬程式的檔名（小寫）。"""
	pid = wt.DWORD()
	ctypes.windll.user32.GetWindowThreadProcessId(wt.HWND(hwnd), ctypes.byref(pid))
	return processName(pid.value)


def _hasText(text):
	"""除了內嵌物件的佔位字元（U+FFFC）、零寬字元、空白以外還有字。"""
	if not text:
		return False
	return any(not c.isspace() and c not in "\ufffc\u200b\u200c\u200d\u2060\ufeff" for c in text)


def _visible(text):
	"""看得到的字數（不算空白、佔位字元）。"""
	return sum(1 for c in text or "" if not c.isspace() and c != "\ufffc")


class Result:
	"""kind：grab（滑鼠抓字）、move（往前後一行）、end（已經是第一行／最後一行）、rects（只更新位置）、
	caption（滑鼠停在影片上時，現在的字幕）、caret（游標那一行）、placed（文字游標移好了）、cand（候選字：labels、index，rects 是候選字視窗）、candEnd（候選字收起來）。
	text：字；None＝那裡沒有字；KEEP＝在字的附近。rects：那一行在螢幕上的位置 [(左, 上, 寬, 高)]。"""

	def __init__(self, kind, text=None, rects=(), x=None, y=None, origin=None):
		self.kind, self.text, self.rects, self.x, self.y, self.origin = kind, text, list(rects), x, y, origin
		self.row = None  # 自動朗讀用：游標那一行 (字, 在畫面上的高度)
		self.name = ""  # 輸入框的名稱
		self.word = ""  # 游標所在的詞（wantWord）
		self.player = False  # 滑鼠指著 YouTube 影片：之後要一直看字幕有沒有換
		self.caption = None  # 是字幕：captions.Caption
		self.root = None  # 影片在哪個視窗
		self.spans = ()  # text 裡夾的數學式 [(從第幾個字, 到第幾個字, MathML)]
		self.script = None  # 游標在上標、下標裡：(比較用的, 那個字的念法)
		self.math = None  # 是一個數學式：MathML（text 是念法）
		self.caretRects = []  # 抓一段時：游標那一行的位置（大字視窗避開這一行就好，整段可能太高）


class Grabber:
	"""背景執行緒。request／move／refresh 放進工作清單，做完呼叫 onResult(Result)。
	滑鼠抓字只做最新的一個（還沒做的舊要求直接丟掉）；往前後一行照順序做。"""

	def __init__(self, onResult):
		self.onResult = onResult
		self._jobs = []
		self._cond = threading.Condition()
		self._stop = False
		self._pid = os.getpid()
		# ("uia", range, host, unit)、("edit", hwnd, 第幾行)、("ia2", 段落元件, IAccessibleText, 開頭, 結尾)（LibreOffice）
		# 或 ("el", 元件, 字)（按鈕之類，不能往下一行）
		self.cur = None
		self._origin = {}  # 同上 → 每個字是原本的第幾個字（上標、下標換成念法時才有）
		self._spans = {}  # _text 給的字 → 裡面的數學式 [(從第幾個字, 到第幾個字, MathML)]
		self._maths = []  # 最近的數學式 [(當時的 cur, wordmath.Found)]：外框照整個數學式的位置
		self._mathAt = (None, None)  # 游標那一行有沒有數學式：(Result.key, Found)，沒變就不重問 Word
		self._ia2Docs = {}  # LibreOffice 視窗 → 文件元件
		self._ia2Last = None  # 上次游標所在的段落
		self.wantRow = False  # 自動朗讀開著：多帶游標那一行（Result.row）和輸入框的名稱
		self.wantWord = False  # 念游標所在的字開著：多帶游標所在的詞（Result.word）
		self.wantPara = False  # 邊打邊念開著：游標那一行的結果多帶整段文字（Result.para）
		self._thread = threading.Thread(target=self._run, name="largePrint-grab", daemon=True)
		self._thread.start()

	def _add(self, job, replace=()):
		with self._cond:
			self._jobs = [j for j in self._jobs if j[0] not in replace]
			self._jobs.append(job)
			self._cond.notify()

	def request(self, x, y, unit=UNIT_LINE):
		self._add(("grab", x, y, unit), replace=("grab", "rects"))

	def move(self, delta, unit=UNIT_LINE, origin="key"):
		self._add(("move", delta, unit, origin), replace=("rects",))

	def refresh(self):
		with self._cond:
			if self._jobs:
				return  # 有別的工作在等，做完自然會有新位置
		self._add(("rects",))

	def caret(self, unit=UNIT_LINE):
		"""看焦點所在的輸入框，游標在哪一行（打字時跟著游標）。有別的工作在等就下次再看。"""
		with self._cond:
			if self._jobs:
				return
		self._add(("caret", unit))

	def captions(self, x, y):
		"""滑鼠還停在影片上：看字幕換了沒。有別的工作在等就下次再看。"""
		with self._cond:
			if self._jobs:
				return
		self._add(("captions", x, y))

	def placeCaret(self, cur, view, off, tell=False):
		"""把文字游標移到 cur 那一行（段）裡，大字的字 view 的第 off 個字前面。tell：移好了送出 Result "placed"。"""
		self._add(("place", cur, view, off, tell))

	def stop(self):
		with self._cond:
			self._stop = True
			self._cond.notify()

	def _run(self):
		try:
			comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
			comtypes.client.GetModule("UIAutomationCore.dll")
			from comtypes.gen import UIAutomationClient as UIA

			self.UIA = UIA
			self.uia = comtypes.client.CreateObject(UIA.CUIAutomation, interface=UIA.IUIAutomation)
			self.walker = self.uia.ControlViewWalker
			self._captions = captions.Reader(self.uia, UIA)
			log.info("UI Automation ready")
		except Exception:
			# 打包版看不到錯誤輸出：一定要寫進記錄檔
			log.exception("UI Automation not available")
			return
		try:
			self._watchCandidates()
		except Exception:
			log.exception("cannot watch IME candidates")
		while True:
			with self._cond:
				while not self._jobs and not self._stop:
					self._cond.wait()
				if self._stop:
					return
				job = self._jobs.pop(0)
			try:
				res = getattr(self, "_job_" + job[0])(*job[1:])
			except Exception as e:
				# COMError 是常有的（視窗關了、程式忙碌）；別的是程式寫錯，一定要看得到
				level = logging.DEBUG if isinstance(e, comtypes.COMError) else logging.ERROR
				log.log(level, "job %s failed", job[0], exc_info=True)
				res = Result("rects") if job[0] == "rects" else None
			if res is not None:
				if isinstance(res.text, str) and not res.math or res.kind == "caret":
					res.spans = self._spans.get(res.text) or ()
				self.onResult(res)

	# ---- 輸入法候選字 ----
	def _watchCandidates(self):
		"""聽焦點換了的通知：焦點跑到輸入法的候選字清單時，送出這一頁的候選字（Result "cand"），
		候選字收起來或焦點回到別的程式時送出 "candEnd"。通知在 UIA 自己的執行緒來。"""
		grabber = self
		self._candOpen = False

		class FocusHandler(comtypes.COMObject):
			_com_interfaces_ = [self.UIA.IUIAutomationFocusChangedEventHandler]

			def HandleFocusChangedEvent(self, sender):
				try:
					grabber._onFocus(sender)
				except Exception:
					log.debug("candidate focus failed", exc_info=True)
				return 0

		# 打字的那個輸入框：候選字出現時焦點在輸入法那邊，要從這裡讀游標那一行
		self._docFocus = None
		try:
			el = self.uia.GetFocusedElement()
			if el and processName(el.CurrentProcessId) not in IME_HOSTS:
				self._docFocus = el
		except comtypes.COMError:
			pass
		self._focusHandler = FocusHandler()
		self.uia.AddFocusChangedEventHandler(None, self._focusHandler)

		# 候選字視窗剛打開時沒有焦點通知（移到下一個字才有）：聽「選單打開」，直接讀選到的那個
		class MenuHandler(comtypes.COMObject):
			_com_interfaces_ = [self.UIA.IUIAutomationEventHandler]

			def HandleAutomationEvent(self, sender, eventId):
				try:
					grabber._onMenuOpened(sender)
				except Exception:
					log.debug("candidate menu failed", exc_info=True)
				return 0

		self._menuHandler = MenuHandler()
		self.uia.AddAutomationEventHandler(MENU_OPENED, self.uia.GetRootElement(), TREE_DESCENDANTS, None, self._menuHandler)

	def _onMenuOpened(self, menu):
		if not menu or processName(menu.CurrentProcessId) not in IME_HOSTS:
			return
		cond = self.uia.CreatePropertyCondition(30011, CAND_PANEL)  # AutomationId
		for _try in range(6):
			panel = menu.FindFirst(TREE_DESCENDANTS, cond)
			if panel:
				# 選到的那個（SelectionItem.IsSelected）；都沒有就是第一個
				first = sel = None
				c = self.walker.GetFirstChildElement(panel)
				while c:
					cr = c.CurrentBoundingRectangle
					if not c.CurrentIsOffscreen and cr.right > cr.left and cr.bottom > cr.top:
						if first is None:
							first = c
						if c.GetCurrentPropertyValue(30079) is True:
							sel = c
							break
					c = self.walker.GetNextSiblingElement(c)
				if sel or first:
					self._showCandidates(panel, sel or first)
					return
			time.sleep(0.05)  # 剛打開，清單可能還沒填好

	def candidatesOpen(self):
		"""輸入法的候選字開著（大字沒有跟著游標、不顯示候選字時也知道）。"""
		return self._candOpen

	def _candEnd(self):
		if self._candOpen:
			self._candOpen = False
			self.onResult(Result("candEnd"))

	def _onFocus(self, el):
		if not el or processName(el.CurrentProcessId) not in IME_HOSTS:
			if el:
				self._docFocus = el
				if self.wantRow and el.CurrentControlType == 50007 and windowClass(user32.GetForegroundWindow()) in SWITCHERS:
					# Alt+Tab 選到的視窗：只有焦點通知拿得到，GetFocusedElement 只給外框
					res = Result("switch", origin="caret")
					res.text = el.CurrentName or ""
					res.key = tuple(el.GetRuntimeId())
					self.onResult(res)
			self._candEnd()
			return
		panel = self.walker.GetParentElement(el)
		if not panel or panel.CurrentAutomationId != CAND_PANEL:
			return
		r = el.CurrentBoundingRectangle
		if r.right <= r.left or r.bottom <= r.top:
			self._candEnd()  # 選好字、按 Esc：候選字收起來
			return
		self._showCandidates(panel, el)

	def _showCandidates(self, panel, el):
		"""送出這一頁看得到的候選字、選到的是第幾個、游標那一行。"""
		labels, si = [], None
		c = self.walker.GetFirstChildElement(panel)
		while c and len(labels) < 60:
			cr = c.CurrentBoundingRectangle
			if not c.CurrentIsOffscreen and cr.right > cr.left and cr.bottom > cr.top:
				if si is None and self.uia.CompareElements(c, el):
					si = len(labels)
				labels.append(c.CurrentName or "")
			c = self.walker.GetNextSiblingElement(c)
		if si is None:
			return
		pr = panel.CurrentBoundingRectangle
		res = Result("cand", rects=[(pr.left, pr.top, pr.right - pr.left, pr.bottom - pr.top)], origin="ime")
		res.labels, res.index = labels, si
		# 游標那一行（Word、Edge 裡含組字中的字）；讀不到是 None
		res.line = None
		if self._docFocus is not None:
			try:
				line = self._caretOf(self._docFocus, UNIT_LINE)
				if line.key is not None and line.caret is not None:
					res.line = line
			except Exception:
				log.debug("caret line for candidates failed", exc_info=True)
		self._candOpen = True
		self.onResult(res)

	# ---- 打字時跟著游標 ----
	def _job_caret(self, unit):
		"""焦點所在的輸入框裡，游標那一行。
		Result.caret：游標在這一行的第幾個字；Result.key：比較有沒有變（哪個輸入框、這一行的字、游標位置）；
		Result.cur：要跟著這一行時放進 self.cur（往前後一行、外框用）。不是輸入框、密碼欄：text 是 None。"""
		res = self._caretOf(self.uia.GetFocusedElement(), unit)
		if res.caret is None or res.key is None:
			return res
		if res.key != self._mathAt[0]:
			found = wordmath.atCaret()
			self._mathAt = res.key, found
			if found is not None and found.rects:
				self._rememberMath(res.cur, found)
		found = self._mathAt[1]
		if found is not None:
			# text 照原本的（邊打邊念、比較有沒有變要用），念法另外放
			res.math, res.speech = found.mathml, mathspeech.speech(found.mathml, found.lang) or "數學式"
			if found.rects:
				res.rects, res.caretRects = found.rects, []
		return res

	def _caretOf(self, el, unit):
		res = Result("caret", origin="caret")
		res.caret = res.key = res.cur = res.para = None
		res.composition = False  # 這個程式組字中的字讀得到
		if not el:
			return res
		try:
			if el.CurrentIsPassword:
				# 密碼欄：只給欄位的名稱，打的內容不讀
				name = (el.CurrentName or "").strip()
				res.text = "密碼欄" if name in ("", "密碼", "密碼欄") else f"{name} 密碼欄"
				res.key = (tuple(el.GetRuntimeId()), res.text, None)
				res.rects = self._elRect(el)
				res.cur = ("el", el, res.text)
				return res
			pid = el.CurrentProcessId
			if processName(pid) in IME_HOSTS:
				return res  # 候選字由 _onFocus 處理
			ctype = el.CurrentControlType
			if ctype in IA2_TYPES and not el.GetCurrentPropertyValue(IS_TEXT_PATTERN_AVAILABLE):
				got = self._ia2Caret(res, el, unit)  # LibreOffice
				if got is not None:
					return got
			elif ctype == 50032 and processName(el.CurrentProcessId) in IA2_WINDOWS:
				# LibreOffice 的焦點只報到整個視窗
				doc = self._ia2Document(el)
				got = self._ia2Caret(res, doc, unit) if doc is not None else None
				if got is not None:
					return got
				self._ia2Docs.clear()  # 文件換了（關掉、另開）：下次重找
			if ctype in (50003, 50020) and el.GetCurrentPropertyValue(IS_TEXT_PATTERN_AVAILABLE):
				# 有焦點、有 TextPattern 的文字（Windows Terminal 的 TermControl）、
				# 可以打字的下拉式方塊（Google Keep 的記事內容是 combobox）：當輸入框，讀游標那一行
				ctype = 50004
			if ctype not in (50004, 50030):  # Edit、Document
				return self._focusName(res, el)
			if not el.GetCurrentPropertyValue(IS_TEXT_PATTERN_AVAILABLE):
				# 傳統 Edit 控制項（舊記事本、很多程式的輸入框）：沒有 TextPattern，用 EM_ 訊息
				hwnd = el.CurrentNativeWindowHandle
				if ctype == 50004 and hwnd and (el.CurrentClassName or "").lower() in EDIT_CLASSES:
					return self._editCaret(res, hwnd)
				return res
			if (ctype == 50030 and el.GetCurrentPropertyValue(IS_VALUE_PATTERN_AVAILABLE)
					and el.GetCurrentPropertyValue(VALUE_IS_READ_ONLY) is True):
				# 網頁這類唯讀的文件：沒有在打字。Word 沒有 Value，唯讀預設是 True，不算
				return res
			tp = el.GetCurrentPattern(TEXT_PATTERN).QueryInterface(self.UIA.IUIAutomationTextPattern)
			sel = tp.GetSelection()
			if not sel or sel.Length == 0:
				return res
			caret = sel.GetElement(0).Clone()
			caret.MoveEndpointByRange(ENDPOINT_END, caret, ENDPOINT_START)
			line = caret.Clone()
			line.ExpandToEnclosingUnit(unit)
			text = self._text(line) or ""
			before = line.Clone()
			before.MoveEndpointByRange(ENDPOINT_END, caret, ENDPOINT_START)
			raw = len(self._text(before, False) or "")
			off = self._offsetIn(text, raw)
			try:
				rid = tuple(el.GetRuntimeId())
			except Exception:
				rid = None
		except comtypes.COMError:
			return res
		res.text, res.caret = text, off
		res.key = (rid, text, off) if raw == off else (rid, text, off, raw)
		if self.wantPara and processName(pid) not in TERMINALS:
			res.para = self._paraOf(rid, caret)
			res.composition = processName(pid) in COMPOSITION_READABLE
		res.rects = self._rects(line)
		if not res.rects:
			# 空白行量不到範圍：用游標本身的位置（給外框、大字視窗避開）
			try:
				a = list(caret.GetBoundingRectangles() or [])
			except comtypes.COMError:
				a = []
			res.rects = [(int(a[i]), int(a[i + 1]), max(2, int(a[i + 2])), int(a[i + 3]))
				for i in range(0, len(a) - 3, 4) if a[i + 3] > 0]
		elif unit == UNIT_PARAGRAPH and len(res.rects) > 1:
			try:
				row = caret.Clone()
				row.ExpandToEnclosingUnit(UNIT_LINE)
				res.caretRects = self._rects(row)
			except comtypes.COMError:
				pass
		if self.wantWord:
			try:
				word = caret.Clone()
				word.ExpandToEnclosingUnit(UNIT_WORD)
				res.word = word.GetText(100) or ""
				if any(a <= off < b and isinstance(p, tuple) for a, b, p in self._spans.get(text, ())):
					res.script = self._scriptChar(line, caret)
			except comtypes.COMError:
				pass
		if self.wantRow:
			try:
				row = caret.Clone()
				row.ExpandToEnclosingUnit(UNIT_LINE)
				rects = res.caretRects or res.rects
				res.row = self._text(row) or "", rects[0][1] if rects else 0
				res.name = (el.CurrentName or "") if ctype == 50004 else ""
			except comtypes.COMError:
				pass
		res.cur = ("uia", line, self._document(el), unit)
		return res

	def _offsetIn(self, text, raw):
		"""原本的第 raw 個字，在 _text 給的 text 裡是第幾個字。"""
		where = self._origin.get(text)
		return superscript.offset(where, raw) if where else raw

	@staticmethod
	def _scriptChar(line, caret):
		"""游標在上標、下標、化學式裡：(第幾個字, 那一個字怎麼念)。"""
		c = caret.Clone()
		c.ExpandToEnclosingUnit(UNIT_CHAR)
		ch = c.GetText(1) or ""
		level = "上標 " if c.GetAttributeValue(IS_SUPERSCRIPT) is True else "下標 " if c.GetAttributeValue(IS_SUBSCRIPT) is True else ""
		return (c.CompareEndpoints(ENDPOINT_START, line, ENDPOINT_START), ch), level + NAMES.get(ch, ch)

	# ---- IAccessible2（LibreOffice）----
	def _ia2Of(self, el):
		"""el 的 IAccessibleText；沒有 IAccessible2 就 None。"""
		try:
			if not el.GetCurrentPropertyValue(IS_LEGACY_AVAILABLE):
				return None
			lp = el.GetCurrentPattern(LEGACY_PATTERN).QueryInterface(self.UIA.IUIAutomationLegacyIAccessiblePattern)
			return ia2.textOf(lp.GetIAccessible())
		except (comtypes.COMError, OSError, ValueError):
			return None

	def _ia2Children(self, el, limit=300):
		"""文件底下的段落（LibreOffice 只放畫面上看得到的那些）。"""
		out = []
		try:
			c = self.walker.GetFirstChildElement(el)
			while c and len(out) < limit:
				out.append(c)
				c = self.walker.GetNextSiblingElement(c)
		except comtypes.COMError:
			pass
		return out

	def _ia2Sibling(self, el, step):
		"""前後一個有文字的段落（表格、圖片這類跳過）：(元件, IAccessibleText)；沒有了是 (None, None)。"""
		start = el
		for _i in range(50):
			el = self.walker.GetNextSiblingElement(el) if step > 0 else self.walker.GetPreviousSiblingElement(el)
			if not el:
				break
			t = self._ia2Of(el)
			if t is not None:
				return el, t
		# 捲動之後新出現的段落，從原本拿著的那一段問「下一個」問不到：照位置在文件現在的段落裡找
		try:
			top = start.CurrentBoundingRectangle.top
			kids = self._ia2Children(self.walker.GetParentElement(start))
		except comtypes.COMError:
			return None, None
		for c in (kids if step > 0 else reversed(kids)):
			try:
				ct = c.CurrentBoundingRectangle.top
			except comtypes.COMError:
				continue
			if (ct > top) if step > 0 else (ct < top):
				t = self._ia2Of(c)
				if t is not None:
					return c, t
		return None, None

	def _ia2Wheel(self, el, t, start, end, step):
		"""捲一下（滑鼠滾輪，往下 step>0）。LibreOffice 沒有實作 IAccessible2 的捲動，捲動條改值畫面也不動，
		只有滾輪有用；滾輪訊息要送到畫面上那一點看得到的視窗，所以挑這一行或文件中間、確定是這個程式的視窗。"""
		try:
			pid = el.CurrentProcessId
			doc = self.walker.GetParentElement(el)
			r = doc.CurrentBoundingRectangle if doc else None
		except comtypes.COMError:
			return False
		if r is None or r.right <= r.left or r.bottom <= r.top:
			return False
		points = []
		for rc in ia2.rects(t, start, end)[:1]:
			# 只露出一半的那一行，中間可能已經在狀態列上：限制在文件裡
			x, y = self._center(rc)
			points.append((min(max(x, r.left + 4), r.right - 4), min(max(y, r.top + 4), r.bottom - 4)))
		points.append(((r.left + r.right) // 2, (r.top + r.bottom) // 2))
		for x, y in points:
			hwnd = user32.GetAncestor(user32.WindowFromPoint(wt.POINT(x, y)), 2)  # GA_ROOT
			if not hwnd:
				continue
			p = wt.DWORD()
			user32.GetWindowThreadProcessId(hwnd, ctypes.byref(p))
			if p.value != pid:
				continue  # 被別的視窗（大字視窗）蓋住
			delta = -120 if step > 0 else 120
			user32.PostMessageW(hwnd, 0x020A, (delta & 0xFFFF) << 16, (y & 0xFFFF) << 16 | (x & 0xFFFF))  # WM_MOUSEWHEEL
			time.sleep(0.2)
			return True
		return False

	def _ia2Document(self, win):
		"""LibreOffice 的焦點只報到整個視窗：往下找文件（記住，打字時一直要用）。"""
		try:
			rid = tuple(win.GetRuntimeId())
		except comtypes.COMError:
			return None
		cached = self._ia2Docs.get(rid)
		if cached is not None:
			return cached
		try:
			doc = win.FindFirst(TREE_DESCENDANTS, self.uia.CreatePropertyCondition(30003, 50030))
		except comtypes.COMError:
			return None
		if doc:
			if len(self._ia2Docs) > 20:
				self._ia2Docs.clear()
			self._ia2Docs[rid] = doc
		return doc or None

	def _ia2Caret(self, res, el, unit):
		"""游標那一行（IAccessible2）。el 是段落或整份文件；不是 IAccessible2 的回傳 None。"""
		try:
			t = self._ia2Of(el) if el.CurrentControlType != 50030 else None
			off = t.caretOffset if t is not None else -1
			if off < 0:
				# 焦點在整份文件、或是段落說游標不在它這裡：找游標所在的段落（先看上次那一段）
				found = None
				parent = el if el.CurrentControlType == 50030 else self.walker.GetParentElement(el)
				kids = self._ia2Children(parent)
				last = self._ia2Last
				if last is not None:
					try:
						if self.uia.CompareElements(self.walker.GetParentElement(last), parent):
							kids.insert(0, last)
					except comtypes.COMError:
						pass
				for c in kids:
					tc = self._ia2Of(c)
					if tc is not None and tc.caretOffset >= 0:
						found = (c, tc)
						break
				if found is None:
					return None
				el, t = found
				off = t.caretOffset
				self._ia2Last = el
			start, end, text = ia2.lineAt(t, off, unit == UNIT_PARAGRAPH)
			rid = tuple(el.GetRuntimeId())
		except (comtypes.COMError, OSError, ValueError):
			return None
		res.text, res.caret = text, max(0, min(off - start, len(text)))
		res.key = (rid, text, res.caret)
		if self.wantPara:
			_s, _e, para = ia2.lineAt(t, off, True)
			res.para = (("ia2",), para[:off], para[off:])
		res.rects = ia2.rects(t, start, end) or ia2.caretRect(t, off)
		if self.wantRow:
			at = ia2.caretRect(t, off) or res.rects
			res.row = ia2.lineAt(t, off, False)[2], at[0][1] if at else 0
		if unit == UNIT_PARAGRAPH and len(res.rects) > 1:
			res.caretRects = ia2.caretRect(t, off)
		res.cur = ("ia2", el, t, start, end)
		return res

	def _ia2Grab(self, el, x, y, unit, res):
		"""滑鼠指到的那一行（IAccessible2）。抓到了填好 res、回傳 True。"""
		try:
			cands = [el]
			if el.CurrentControlType == 50030:
				# 指到整份文件：找蓋住這一點的段落
				cands = []
				for c in self._ia2Children(el):
					r = c.CurrentBoundingRectangle
					if r.left <= x < r.right and r.top <= y < r.bottom:
						cands.append(c)
			for c in cands:
				t = self._ia2Of(c)
				if t is None:
					continue
				off = t.offsetAtPoint(x, y, ia2.COORD_SCREEN)
				if off < 0:
					# 行尾右邊、左邊邊界：照同一個高度找那一行（跟 TextPattern 一樣不用對準字）
					r = c.CurrentBoundingRectangle
					for xx in (r.left + 2, (r.left + r.right) // 2):
						off = t.offsetAtPoint(xx, y, ia2.COORD_SCREEN)
						if off >= 0:
							break
				if off < 0:
					continue
				start, end, text = ia2.lineAt(t, off, unit == UNIT_PARAGRAPH)
				if not _hasText(text):
					continue
				self.cur = ("ia2", c, t, start, end)
				res.text, res.rects = text, ia2.rects(t, start, end)
				return True
		except (comtypes.COMError, OSError, ValueError):
			pass
		return False

	def _ia2Move(self, delta, unit, origin):
		"""往前後一行（IAccessible2）：段落裡的下一行；段落的最後一行再往下是下一個段落。"""
		_kind, el, t, start, end = self.cur
		step = 1 if delta > 0 else -1
		para = unit == UNIT_PARAGRAPH
		scrolled = 0
		text = ""
		for _i in range(200):
			nxt = None
			if not para:
				# 同一段的下一行、上一行
				n = t.nCharacters
				if step > 0 and end < n:
					s, e, tx = t.textAtOffset(end, ia2.BOUNDARY_LINE)
					if e > end:
						nxt = (s, e, tx or "")
				elif step < 0 and start > 0:
					s, e, tx = t.textAtOffset(start - 1, ia2.BOUNDARY_LINE)
					if s < start:
						nxt = (s, e, tx or "")
			if nxt is None:
				# 換段落
				sib, ts = self._ia2Sibling(el, step)
				if sib is None:
					# LibreOffice 只放畫面上看得到的段落：到了最後一個，捲一下再找
					# （換頁的地方上下邊界很寬，要捲好幾下）
					scrolled += 1
					before = el.CurrentBoundingRectangle.top
					if scrolled > 6 or not self._ia2Wheel(el, t, start, end, step):
						return Result("end", origin=origin)
					after = el.CurrentBoundingRectangle.top
					log.debug("ia2 wheel %d: %d -> %d", scrolled, before, after)
					if after == before:
						return Result("end", origin=origin)  # 捲不動了：文件的頭尾
					continue
				el, t = sib, ts
				nxt = ia2.lineAt(t, 0 if step > 0 else max(0, t.nCharacters - 1), para)
			start, end, text = nxt
			if _hasText(text):
				break
		else:
			return Result("end", origin=origin)
		rects = ia2.rects(t, start, end)
		hostRect = self._hostRect(self.walker.GetParentElement(el))
		if not rects or (hostRect and (rects[0][1] < hostRect[1] or rects[-1][1] + rects[-1][3] > hostRect[3])):
			# 只露出一部分：捲一下
			if self._ia2Wheel(el, t, start, end, step):
				rects = ia2.rects(t, start, end)
		self.cur = ("ia2", el, t, start, end)
		return Result("move", text=text, rects=rects, origin=origin)

	@staticmethod
	def _paraOf(rid, caret):
		"""游標那一段：(哪個輸入框, 游標前面的字, 游標後面的字)；讀不到是 None。邊打邊念比較前後兩次用。
		用整段不用一行：自動折行時字會換到別行。"""
		try:
			para = caret.Clone()
			para.ExpandToEnclosingUnit(UNIT_PARAGRAPH)
			after = para.Clone()
			para.MoveEndpointByRange(ENDPOINT_END, caret, ENDPOINT_START)
			after.MoveEndpointByRange(ENDPOINT_START, caret, ENDPOINT_START)
			return rid, para.GetText(-1) or "", after.GetText(-1) or ""
		except comtypes.COMError:
			return None

	def _focusName(self, res, el):
		"""焦點不在輸入框：按鈕、清單項目、桌面圖示、選單這類，顯示名稱（沒有游標）。"""
		if el.CurrentControlType not in NAME_TYPES:
			return res
		text = self._elText(el)
		if not text:
			return res
		try:
			rid = tuple(el.GetRuntimeId())
		except Exception:
			rid = None
		res.text = text
		res.key = (rid, text, None)
		res.rects = self._elRect(el)
		res.cur = ("el", el, text)
		return res

	def _editCaret(self, res, hwnd):
		sel = user32.SendMessageW(hwnd, EM_GETSEL, 0, 0)
		pos = (sel >> 16) & 0xFFFF  # 選取的結尾（沒選取時就是游標）；超過 65535 個字會不準
		line = user32.SendMessageW(hwnd, EM_LINEFROMCHAR, pos, 0)
		start = user32.SendMessageW(hwnd, EM_LINEINDEX, line, 0)
		if line < 0 or start < 0:
			return res
		text = editLine(hwnd, line) or ""
		off = max(0, min(pos - start, len(text)))
		res.text, res.caret = text, off
		res.key = (("edit", hwnd), text, off)
		if self.wantPara:
			res.para = editPara(hwnd, pos)
		res.rects = editRects(hwnd, line)
		if not res.rects:
			p = _charPos(hwnd, start)
			if p is not None:
				pt = wt.POINT(*p)
				user32.ClientToScreen(hwnd, ctypes.byref(pt))
				res.rects = [(pt.x, pt.y, 2, 20)]
		res.row = text, res.rects[0][1] if res.rects else 0
		res.cur = ("edit", hwnd, line)
		return res

	def _editGrab(self, hwnd, x, y, unit, res):
		line = editLineAt(hwnd, x, y)
		if line is not None:
			text = editLine(hwnd, line, unit)
			if text:
				self.cur = ("edit", hwnd, line)
				res.text, res.rects = text, editRects(hwnd, line)
		return res

	# ---- 滑鼠抓字 ----
	def _useMath(self, res, found):
		"""res 換成這個數學式：念法、MathML、整個數學式的位置。"""
		res.math = found.mathml
		res.text = mathspeech.speech(found.mathml, found.lang) or "數學式"
		res.rects = found.rects
		return res

	def _rememberMath(self, cur, found):
		self._maths = self._maths[-7:] + [(cur, found)]

	def _job_grab(self, x, y, unit):
		player, cap, inArea = self._captions.at(x, y)
		if cap:
			res = self._captionResult("grab", x, y, cap)
		elif inArea:
			res = Result("grab", text=KEEP, x=x, y=y)  # 兩句中間，字幕剛好不見
		else:
			res = self._grabPoint(x, y, unit)
		res.player, res.root = player, self._captions.root
		return res

	def _captionResult(self, kind, x, y, cap):
		self.cur = ("cap", cap.rects)
		res = Result(kind, text=cap.text, rects=cap.rects, x=x, y=y, origin="mouse")
		res.caption = cap
		return res

	def _job_captions(self, x, y):
		player, cap = self._captions.poll(x, y)
		res = self._captionResult("caption", x, y, cap) if cap else Result("caption", x=x, y=y)
		res.player, res.root = player, self._captions.root
		return res

	def _grabPoint(self, x, y, unit):
		found = wordmath.atPoint(x, y)
		if found is None or not found.rects:
			return self._grabText(x, y, unit)
		# 數學式：照原本的方式抓它中間那一條，記下是文件的哪一行（往下一行、一路念下去用）
		left, top, w, h = found.rects[0]
		old, self.cur = self.cur, None
		res = self._grabText(x, top + h // 2, unit)
		if self.cur is None:
			self.cur = old
			res.math = None
		else:
			self._rememberMath(self.cur, found)
		res.x, res.y = x, y
		return self._useMath(res, found)

	def _grabText(self, x, y, unit):
		res = self._grab(x, y, unit)
		if res.text is None:
			# Chrome 剛被 UI Automation 問到時才開始準備無障礙資訊，第一次常抓不到：等一下再試一次
			time.sleep(0.15)
			with self._cond:
				newer = any(j[0] == "grab" for j in self._jobs)
			if not newer:
				res = self._grab(x, y, unit)
		return res

	def _grab(self, x, y, unit):
		UIA = self.UIA
		pt = UIA.tagPOINT(x, y)
		res = Result("grab", x=x, y=y, origin="mouse")
		hwnd = user32.WindowFromPoint(wt.POINT(x, y))
		if hwnd and windowClass(hwnd).lower() in EDIT_CLASSES:
			# 傳統 Edit 控制項（舊記事本）：直接問它。UI Automation 在舊記事本文字區左上角
			# 會拿到輸入法的「中／英」指示器（看不見但還擋著），抓不到字
			return self._editGrab(hwnd, x, y, unit, res)
		try:
			el = self.uia.ElementFromPoint(pt)
		except comtypes.COMError:
			return res  # 例如權限比較高的視窗（系統管理員執行的程式、NVDA）
		if not el:
			return res
		try:
			# 可以打字的下拉式方塊（Google Keep 的記事）有 TextPattern：照文字讀
			control = (el.CurrentControlType in CONTROL_TYPES and bool(el.CurrentName)
				and not (el.CurrentControlType == 50003 and el.GetCurrentPropertyValue(IS_TEXT_PATTERN_AVAILABLE)))
		except comtypes.COMError:
			control = False
		if control:
			# 按鈕、開關、勾選框這類：讀它的名稱。網頁裡的這類元件從文字範圍讀，
			# 只會拿到旁邊標籤的一個字（Chrome 設定頁的開關）或佔位字元
			res.text = self._elText(el) or None
			if res.text:
				self.cur = ("el", el, res.text)
				res.rects = self._elRect(el)
			return res
		host, tp = self._textPattern(el)
		if tp is not None:
			try:
				rng = tp.RangeFromPoint(pt)
				rng.ExpandToEnclosingUnit(unit)
				trimmed = unit == UNIT_PARAGRAPH and self._trimTail(rng)
				rects = self._rects(rng)
				where = self._where(rects, x, y, self._hostRect(self._document(host)))
				if trimmed and where != "hit":
					# 指到的是段落後面的圖示（網頁上一排圖示，下面各有名稱）：不是上一個的名稱，照一行找
					unit = UNIT_LINE
					rng = tp.RangeFromPoint(pt)
					rng.ExpandToEnclosingUnit(unit)
					rects = self._rects(rng)
					where = self._where(rects, x, y, self._hostRect(self._document(host)))
				if not rects and self._elsewhere(rng, y):
					where = "far"
				if where == "hit":
					text = self._text(rng)
					if self._betterName(rng, el, x, y, text, res, host, unit):
						return res
					if _hasText(text):
						self.cur = ("uia", rng, self._document(host), unit)
						res.text, res.rects = text, rects
						return res
					# 只有內嵌物件的佔位字元（Chrome 設定頁的按鈕、連結、開關）：改讀元件的名稱
				elif where == "near":
					res.text = KEEP
					return res
				# 離字很遠（文件外面）：再看看是不是按鈕之類有名稱的
			except comtypes.COMError:
				pass
		elif el.CurrentControlType in IA2_TYPES and self._ia2Grab(el, x, y, unit, res):
			return res  # LibreOffice
		cls = el.CurrentClassName or ""
		hwnd = el.CurrentNativeWindowHandle
		if hwnd and cls.lower() in EDIT_CLASSES:
			return self._editGrab(hwnd, x, y, unit, res)
		if el.CurrentControlType not in NAME_TYPES or not el.CurrentName:
			# 拿到沒有字的外框：LINE（Qt）的對話區上面蓋著一層透明的框，訊息在旁邊的清單裡
			inner = self._hitInside(el, x, y)
			if inner is not None:
				el = inner
		if tp is not None and self._isBlock(el):
			return self._blockLine(tp, el, x, y, host, unit, res)
		if el.CurrentControlType in NAME_TYPES:
			res.text = self._elText(el) or None
			if res.text:
				self.cur = ("el", el, res.text)  # 按鈕之類：不能往下一行，外框照樣跟著捲動
				res.rects = self._elRect(el)
		return res

	@staticmethod
	def _trimTail(rng):
		"""Chrome、Edge 的一段會連後面的圖示一起算進來（佔位字元 U+FFFC），
		結尾的換行位置也算在圖示上：都去掉，只留看得到的字。有去掉就回傳 True。"""
		try:
			text = rng.GetText(-1) or ""
			body = text.rstrip(TAIL)
			tail = text[len(body):]
			if not body or "\ufffc" not in tail and "\n" not in tail:
				return False  # Word 的一段用 \r 結尾，沒有這個問題
			r = rng.Clone()
			for _i in range(len(text) - len(body) + 2):
				if r.MoveEndpointByUnit(ENDPOINT_END, UNIT_CHAR, -1) == 0:
					return False
				now = r.GetText(-1) or ""
				if now.rstrip(TAIL) != body:
					return False  # 去過頭了：照原本的
				if now == body:
					rng.MoveEndpointByRange(ENDPOINT_END, r, ENDPOINT_END)
					return True
		except comtypes.COMError:
			pass
		return False

	@staticmethod
	def _isBlock(el):
		"""好幾行的一大塊文字（Chrome 裡的 PDF：整張表是一個文字元件）：不能當一行的名稱。"""
		return el.CurrentControlType == 50020 and "\n" in (el.CurrentName or "").strip()

	@staticmethod
	def _elsewhere(rng, y):
		"""量不到範圍的那一行，其實在別的高度：瀏覽器裡的 PDF 指到空白處時，
		拿到的是最近的字，可能早就捲到畫面外了。"""
		try:
			r = rng.GetEnclosingElement().CurrentBoundingRectangle
		except (comtypes.COMError, AttributeError, ValueError):
			return False
		return r.bottom > r.top and not r.top - 2 <= y < r.bottom + 2

	def _blockLine(self, tp, el, x, y, host, unit, res):
		"""一大塊文字（Chrome 裡的 PDF：整張表是一個元件）指到行和行之間：不念整塊，
		找滑鼠那個高度的那一行；真的在空白處就維持原本的。"""
		res.text = KEEP
		try:
			whole = tp.RangeFromChild(el)
			line = whole.Clone()
			line.MoveEndpointByRange(ENDPOINT_END, whole, ENDPOINT_START)
			line.ExpandToEnclosingUnit(UNIT_LINE)
			for _i in range(150):
				for left, top, w, h in self._rects(line):
					if top - 2 <= y < top + h + 2:
						line.ExpandToEnclosingUnit(unit)
						text = self._text(line)
						if _hasText(text):
							self.cur = ("uia", line, self._document(host), unit)
							res.text, res.rects = text, self._rects(line)
						return res
					if top > y:
						return res
				if line.Move(UNIT_LINE, 1) == 0 or line.CompareEndpoints(ENDPOINT_START, whole, ENDPOINT_END) >= 0:
					break
		except comtypes.COMError:
			pass
		return res

	def _betterName(self, rng, el, x, y, text, res, host, unit):
		"""這一行只讀到一兩個字或佔位字元（Chrome 設定頁：整份文件的 TextPattern 在元件裡切行切不好，
		開關前面的說明只給第一個字）。依序改用：包住這段文字的元件名稱（說明文字是開關的名稱）、
		滑鼠下有名稱的元件、整段文字。用了就填好 res、回傳 True。"""
		visible = _visible(text)
		if visible > 2:
			return False
		try:
			enc = rng.GetEnclosingElement()
			if enc is not None and self._isBlock(enc):
				return False
			if enc is not None and enc.CurrentControlType in NAME_TYPES:
				name = self._elText(enc) or ""
				if _visible(name) > visible:
					res.text, res.rects = name, self._elRect(enc)
					self.cur = ("el", enc, name)
					return True
		except comtypes.COMError:
			pass
		count = [0]
		inner = self._findAt(el, x, y, 0, count, 200) if el.CurrentControlType not in NAME_TYPES else None
		if inner is None:
			inner = self._hitInside(el, x, y, levels=2, budget=200)
		if inner is not None and self._isBlock(inner):
			return False
		if inner is not None:
			name = self._elText(inner) or ""
			if _visible(name) > visible:
				res.text, res.rects = name, self._elRect(inner)
				self.cur = ("el", inner, name)
				return True
		try:
			para = rng.Clone()
			para.ExpandToEnclosingUnit(UNIT_PARAGRAPH)
			ptext = self._text(para) or ""
			if visible == 0 and 0 < _visible(ptext) <= 400:  # 只有佔位字元；短短一行字（段落最後一行）不換成整段
				rects = self._rects(para)
				if self._where(rects, x, y, self._hostRect(self._document(host))) == "hit":
					res.text, res.rects = ptext, rects
					self.cur = ("uia", para, self._document(host), unit)
					return True
		except comtypes.COMError:
			pass
		if visible == 0:
			# Chrome／Brave 設定頁：ElementFromPoint 只給最外層的一大塊框，那一列藏在好幾層
			# 大小是 0 的框底下，一層一層找不到。改成在這塊框裡一次找所有蓋住這一點、有名稱的元件
			inner = self._namedAt(el, x, y)
			if inner is not None:
				name = self._elText(inner) or ""
				if _visible(name) > 0:
					res.text, res.rects = name, self._elRect(inner)
					self.cur = ("el", inner, name)
					return True
		return False

	def _namedAt(self, scope, x, y, limit=3000):
		"""scope 底下蓋住 (x, y)、有名稱、看得到的元件裡面積最小的（NAME_TYPES）。"""
		u = self.uia
		try:
			types = None
			for t in NAME_TYPES:
				c = u.CreatePropertyCondition(30003, t)
				types = c if types is None else u.CreateOrCondition(types, c)
			cond = u.CreateAndCondition(u.CreateNotCondition(u.CreatePropertyCondition(30005, "")), types)  # Name
			cr = u.CreateCacheRequest()
			for prop in (30001, 30003, 30005, 30022):  # BoundingRectangle、ControlType、Name、IsOffscreen
				cr.AddProperty(prop)
			found = scope.FindAllBuildCache(4, cond, cr)  # TreeScope_Descendants
			n = found.Length
		except (comtypes.COMError, AttributeError, TypeError):
			return None
		if n > limit:
			return None
		try:
			sr = scope.CurrentBoundingRectangle
			oneRow = 0 < sr.bottom - sr.top <= 200  # 一列的高度（放大 200% 時大約 120）
		except comtypes.COMError:
			oneRow = False
		best, area = None, None
		near, dist = None, None
		for i in range(n):
			try:
				e = found.GetElement(i)
				if e.CachedIsOffscreen or not e.CachedName:
					continue
				r = e.CachedBoundingRectangle
				if not (r.top <= y < r.bottom):
					continue
				if r.left <= x < r.right:
					a = (r.right - r.left) * (r.bottom - r.top)
					if area is None or a < area:
						best, area = e, a
				elif oneRow:
					# 同一列、不在滑鼠下：Chrome／Brave 設定頁「設定檔名稱和圖示」的字沒有名稱，
					# 名稱掛在同一列右邊的箭頭連結上
					dd = r.left - x if r.left > x else x - r.right
					if dist is None or dd < dist:
						near, dist = e, dd
			except comtypes.COMError:
				continue
		return best if best is not None else near

	def _hitInside(self, el, x, y, levels=4, budget=400):
		"""往上幾層，在底下找蓋住 (x, y)、有名稱的元件（按鈕、清單項目、文字…）。
		只往蓋住這一點的元件裡面找，看的元件數有上限。"""
		count = [0]
		a = el
		try:
			pid = el.CurrentProcessId
			root = self.uia.GetRootElement()
		except comtypes.COMError:
			return None
		for _i in range(levels):
			try:
				a = self.walker.GetParentElement(a)
				# 不出這個程式：到了桌面（最上層）再往下找，會找到別的程式的視窗
				# （縮到工作列的 LINE 還回報原本的位置）
				if not a or self.uia.CompareElements(a, root) or a.CurrentProcessId != pid:
					return None
			except comtypes.COMError:
				return None
			found = self._findAt(a, x, y, 0, count, budget)
			if found is not None:
				return found
			if count[0] >= budget:
				return None
		return None

	def _findAt(self, el, x, y, depth, count, budget):
		if depth > 12:  # Chrome 設定頁的連結（自訂設定檔、管理 Google 帳戶）在文件底下第 9 層
			return None
		try:
			c = self.walker.GetFirstChildElement(el)
		except comtypes.COMError:
			return None
		while c and count[0] < budget:
			count[0] += 1
			try:
				r = c.CurrentBoundingRectangle
				hit = r.left <= x < r.right and r.top <= y < r.bottom
				# 大小是 0 的框（網頁排版用、看不見的外層）：裡面的元件還是可能蓋住這一點
				empty = r.right <= r.left or r.bottom <= r.top
				if (hit or empty) and not c.CurrentIsOffscreen:
					if hit and c.CurrentControlType in NAME_TYPES and c.CurrentName:
						return c
					found = self._findAt(c, x, y, depth + 1, count, budget)
					if found is not None:
						return found
				c = self.walker.GetNextSiblingElement(c)
			except comtypes.COMError:
				return None
		return None

	@staticmethod
	def _elText(el):
		"""按鈕之類的名稱；下拉式選單的名稱是旁邊的標籤，選到的項目要另外讀值。"""
		name = el.CurrentName or ""
		ctype = el.CurrentControlType
		if ctype in (50000, 50002):  # Button、CheckBox：開關、勾選框加上開或關
			try:
				if el.GetCurrentPropertyValue(30041):  # IsTogglePatternAvailable
					state = el.GetCurrentPropertyValue(30086)  # ToggleState
					if state in (0, 1) and name:
						if ctype == 50002:
							return f"{name}（{'已勾選' if state == 1 else '沒勾選'}）"
						return f"{name}（{'開' if state == 1 else '關'}）"
			except comtypes.COMError:
				pass
			return name
		if ctype != 50003:  # ComboBox
			return name
		value = ""
		for prop in (30045, 30093):  # Value.Value、LegacyIAccessible.Value
			try:
				value = el.GetCurrentPropertyValue(prop) or ""
			except comtypes.COMError:
				value = ""
			if isinstance(value, str) and value:
				break
		if not isinstance(value, str) or not value or value == name:
			return name
		return f"{name} {value}" if name else value

	def _text(self, rng, whole=True):
		"""範圍裡的字。Word 用「插入符號」插進來的字（Symbol 字型的負號、等號）UIA 會漏掉或給錯，從 Word 補回來。"""
		text = rng.GetText(-1)
		self._spans.pop(text, None)
		try:
			el = rng.GetEnclosingElement()
			if not el or processName(el.CurrentProcessId) != "winword.exe":
				return text
			for _i in range(12):
				hwnd = el.CurrentNativeWindowHandle
				if hwnd:
					break
				el = self.uia.RawViewWalker.GetParentElement(el)
				if not el:
					return text
			tp = el.GetCurrentPattern(TEXT_PATTERN)
			if not hwnd or not tp:
				return text
			tp = tp.QueryInterface(self.UIA.IUIAutomationTextPattern)
			line = wordmath.lineText(hwnd, tp, rng, text or "", whole)
			if line is None:
				line = wordmath.fillSymbols(hwnd, tp, rng, text) or "", []
			got = wordmath.withScripts(hwnd, tp, rng, *line) if whole else None  # 量游標前面的字時不換，用 _offsetIn 對
			line = got[:2] if got else line
			if not line[1]:
				return line[0]
			if len(self._spans) > 60:
				self._spans.clear()
				self._origin.clear()
			self._spans[line[0]] = line[1]
			self._origin[line[0]] = got[2] if got else None
			return line[0]
		except Exception:  # Word 忙碌、受保護的檢視、註腳：照 UIA 給的
			log.debug("cannot look for symbols", exc_info=True)
			return text

	def _textPattern(self, el):
		"""el 或它往上第一個有 TextPattern 的（最多 15 層）。"""
		UIA = self.UIA
		for _i in range(15):
			if not el:
				return None, None
			try:
				if el.GetCurrentPropertyValue(IS_TEXT_PATTERN_AVAILABLE):
					p = el.GetCurrentPattern(TEXT_PATTERN).QueryInterface(UIA.IUIAutomationTextPattern)
					return el, p
			except comtypes.COMError:
				pass
			try:
				el = self.walker.GetParentElement(el)
			except comtypes.COMError:
				return None, None
		return None, None

	def _document(self, host):
		"""整份文件（看得到的範圍用它算）。Chrome 裡每個段落自己也有 TextPattern，
		用段落當範圍的話，下一段的字都算在範圍外、看不到。往上找文件（Document），
		沒有的話用最外層有 TextPattern 的。"""
		try:
			if host.CurrentControlType == 50030:
				return host
		except comtypes.COMError:
			pass
		outer = host
		el = host
		for _i in range(40):
			try:
				el = self.walker.GetParentElement(el)
			except comtypes.COMError:
				break
			if not el:
				break
			try:
				if el.CurrentControlType == 50030:  # Document
					return el
				if el.GetCurrentPropertyValue(IS_TEXT_PATTERN_AVAILABLE):
					outer = el
			except comtypes.COMError:
				break
		return outer

	@staticmethod
	def _rects(rng):
		try:
			a = rng.GetBoundingRectangles()
		except comtypes.COMError:
			return []
		a = list(a) if a else []
		out = [tuple(int(v) for v in a[i : i + 4]) for i in range(0, len(a) - 3, 4) if a[i + 2] > 0 and a[i + 3] > 0]
		# Chrome、Edge 的一段包含最後的換行，它的位置是下一行開頭、1 像素寬：算進去的話外框會框到下一行
		return [r for r in out if r[2] > 2] or out

	@staticmethod
	def _hostRect(host):
		try:
			r = host.CurrentBoundingRectangle
			return r.left, r.top, r.right, r.bottom
		except Exception:
			return None

	def _elRect(self, el):
		"""元件的位置，切掉超出上一層（清單捲動的範圍）的部分：LINE 的長訊息捲到一半時，外框不畫到對話區外面。"""
		try:
			r = el.CurrentBoundingRectangle
			left, top, right, bottom = r.left, r.top, r.right, r.bottom
			try:
				parent = self.walker.GetParentElement(el)
				p = parent.CurrentBoundingRectangle if parent else None
			except comtypes.COMError:
				p = None
			if p is not None and p.right > p.left and p.bottom > p.top:
				left, top = max(left, p.left), max(top, p.top)
				right, bottom = min(right, p.right), min(bottom, p.bottom)
			if right > left and bottom > top:
				return [(left, top, right - left, bottom - top)]
		except Exception:
			pass
		return []

	@staticmethod
	def _where(rects, x, y, host):
		"""點在這一行上："hit"；離這一行不到一行高（行距）："near"；更遠："far"。
		左右不用對準字：同一個高度、在文件裡面（短行右邊的空白、左邊邊界）都算指到這一行。"""
		if not rects:
			return "hit"  # 量不到範圍的就相信它
		inDoc = host is None or host[0] <= x < host[2]
		near = False
		for left, top, w, h in rects:
			# 上下多算一點點：中文字的行距、注音
			if top - 2 <= y < top + h + 2 and (inDoc or left - 4 <= x < left + w + 4):
				return "hit"
			if left - h <= x < left + w + h and top - h <= y < top + 2 * h:
				near = True
		return "near" if near else "far"

	# ---- 往前後一行 ----
	def _job_move(self, delta, unit, origin):
		cur = self.cur
		if cur is None or cur[0] in ("el", "cap"):
			return Result("end", origin=origin)
		if cur[0] == "edit":
			return self._editMove(delta, unit, origin)
		if cur[0] == "ia2":
			return self._ia2Move(delta, unit, origin)
		_kind, rng, host, _unit = cur
		step = 1 if delta > 0 else -1
		r = rng.Clone()
		# 收到這一行的開頭，再移；空白行跳過
		r.MoveEndpointByRange(ENDPOINT_END, r, ENDPOINT_START)
		text = ""
		for _i in range(200):
			if r.Move(unit, step) == 0:
				return Result("end", origin=origin)
			line = r.Clone()
			line.ExpandToEnclosingUnit(unit)
			# 到文件頭尾時有的程式 Move 照樣回報移動了，撐開卻還是同一行：沒有往前走就是到底了
			if line.CompareEndpoints(ENDPOINT_START, rng, ENDPOINT_START) * step <= 0:
				return Result("end", origin=origin)
			if unit == UNIT_PARAGRAPH:
				self._trimTail(line)
			text = self._text(line)
			if text.strip() and text.strip() != "￼":
				break
			r = line
			r.MoveEndpointByRange(ENDPOINT_END, r, ENDPOINT_START)
		else:
			return Result("end", origin=origin)
		rects = self._visible(line, host, whole=True)
		if not rects:
			# 不在畫面上（或只露出一部分）：捲過去（往下讀時貼齊下緣，往上讀時貼齊上緣），
			# 程式重新排版要一點時間，等位置出來（最多 0.5 秒）
			rects = []
			if not self._isChrome(host):
				# Chrome 不用：一行的範圍它不理，整段的範圍它會晚一點跳回頁首（Chrome 143）
				try:
					line.ScrollIntoView(step < 0)
				except comtypes.COMError:
					pass
				rects = self._waitVisible(line, host, 3)
			if not rects and self._scrollItem(line):
				# Chrome 不理文字範圍的 ScrollIntoView：改叫那一行所在的元件捲過來
				rects = self._waitVisible(line, host, 10)
			if not rects:
				# 只露出一條邊時 Chrome 當作已經看得到，不捲：叫文件一小格一小格捲
				rects = self._scrollSteps(line, host, step)
			if not rects:
				rects = self._visible(line, host)
		self.cur = ("uia", line, host, unit)
		res = Result("move", text=text, rects=rects, origin=origin)
		if rects:
			left, top, w, h = rects[0]
			found = wordmath.atPoint(left + w // 2, top + h // 2, whole=True)
			if found is not None and found.rects:
				self._rememberMath(self.cur, found)
				self._useMath(res, found)
		return res

	def _waitVisible(self, rng, host, tries):
		for _i in range(tries):
			time.sleep(0.05)
			rects = self._visible(rng, host, whole=True)
			if rects:
				return rects
		return []

	@staticmethod
	def _isChrome(host):
		try:
			return host is not None and host.CurrentFrameworkId == "Chrome"
		except comtypes.COMError:
			return False

	def _scrollItem(self, rng):
		"""rng 所在的元件（或往上幾層）用 ScrollItemPattern 捲到畫面上。
		找到文件本身就停：Chrome 整段的範圍所在的元件是整份文件，叫它捲過來會跳回頁首。"""
		UIA = self.UIA
		try:
			el = rng.GetEnclosingElement()
			if el and el.CurrentControlType == 50030:
				# 整段的範圍：改用這一段第一個字所在的元件
				first = rng.Clone()
				first.MoveEndpointByRange(ENDPOINT_END, first, ENDPOINT_START)
				first.ExpandToEnclosingUnit(0)  # Character
				el = first.GetEnclosingElement()
		except comtypes.COMError:
			return False
		for _i in range(5):
			if not el or el.CurrentControlType == 50030:
				return False
			try:
				p = el.GetCurrentPattern(SCROLL_ITEM_PATTERN)
				if p:
					p.QueryInterface(UIA.IUIAutomationScrollItemPattern).ScrollIntoView()
					return True
			except comtypes.COMError:
				pass
			try:
				el = self.walker.GetParentElement(el)
			except comtypes.COMError:
				return False
		return False

	def _scrollSteps(self, rng, host, step):
		"""文件（或它往上幾層）的 ScrollPattern 往下（step>0）或往上捲一小格，直到這一行整個露出來（最多 5 格）。"""
		UIA = self.UIA
		el = host
		pat = None
		for _i in range(5):
			if not el:
				return []
			try:
				p = el.GetCurrentPattern(SCROLL_PATTERN)
				if p:
					pat = p.QueryInterface(UIA.IUIAutomationScrollPattern)
					break
			except comtypes.COMError:
				pass
			try:
				el = self.walker.GetParentElement(el)
			except comtypes.COMError:
				return []
		if pat is None:
			return []
		for _i in range(5):
			try:
				pat.Scroll(SCROLL_NO_AMOUNT, SCROLL_SMALL_INCREMENT if step > 0 else SCROLL_SMALL_DECREMENT)
			except comtypes.COMError:
				return []
			rects = self._waitVisible(rng, host, 4)
			if rects:
				return rects
		return []

	def _visible(self, rng, host, whole=False):
		"""這一行在畫面上看得到的部分（在文件的範圍裡面）；看不到就是 []。
		whole：要上下整個都在畫面裡才算（只露出一條邊的要捲過去）。"""
		rects = self._rects(rng)
		h = self._hostRect(host)
		if h:
			if whole:
				# 程式回報的是切掉之後看得到的部分：貼著上緣或下緣的，就是被切到了
				rects = [r for r in rects if r[1] > h[1] + 1 and r[1] + r[3] < h[3] - 1 and r[0] + r[2] > h[0] and r[0] < h[2]]
			else:
				rects = [r for r in rects if r[1] + r[3] > h[1] and r[1] < h[3] and r[0] + r[2] > h[0] and r[0] < h[2]]
		return rects

	def _job_rects(self):
		"""捲動之後重新量目前這一行的位置（外框跟著動）。"""
		cur = self.cur
		if cur is None:
			return Result("rects")
		for c, found in self._maths:
			if c is cur:
				return Result("rects", rects=found.where())
		if cur[0] == "cap":
			return Result("rects", rects=cur[1])  # 看字幕換了沒的時候就更新了
		if cur[0] == "edit":
			return Result("rects", rects=editRects(cur[1], cur[2]))
		if cur[0] == "ia2":
			_kind, el, t, start, end = cur
			host = self._hostRect(self.walker.GetParentElement(el))
			rects = ia2.rects(t, start, end)
			if host:  # 捲出文件的範圍：外框收起來
				rects = [r for r in rects if r[1] + r[3] > host[1] and r[1] < host[3]]
			return Result("rects", rects=rects)
		if cur[0] == "el":
			rects = self._elRect(cur[1])
			if rects and not self._sameElementAt(cur[1], rects[0]):
				return Result("rects", text=cur, origin="stale")
			# 用鍵盤換了下拉式選單選的項目：大字跟著換
			try:
				text = self._elText(cur[1])
			except comtypes.COMError:
				text = cur[2]
			if text and text != cur[2]:
				self.cur = ("el", cur[1], text)
				return Result("grab", text=text, rects=rects, origin="mouse")
			return Result("rects", rects=rects)
		_kind, rng, host, unit = cur
		rects = self._visible(rng, host)
		if rects and not self._sameLineAt(rng, unit, rects[0]):
			# 捲動之後原本那一行已經不在那裡（Facebook 這類網頁會把捲走的內容換掉，
			# Chrome 對已經不在的那一行還回報舊位置）：外框收起來
			return Result("rects", text=cur, origin="stale")
		return Result("rects", rects=rects)

	@staticmethod
	def _center(rect):
		left, top, w, h = rect
		return left + min(w // 2, max(2, h // 2)), top + h // 2

	def _sameLineAt(self, rng, unit, rect):
		"""畫面上 rect 那裡現在實際抓到的，還是 rng 那一行嗎？"""
		x, y = self._center(rect)
		pt = self.UIA.tagPOINT(x, y)
		try:
			el = self.uia.ElementFromPoint(pt)
			_host, tp = self._textPattern(el)
			if tp is None:
				return False
			r2 = tp.RangeFromPoint(pt)
			r2.ExpandToEnclosingUnit(unit)
			# 結尾的換行、圖示不比：rng 可能已經去掉了（_trimTail）
			return (self._text(r2) or "").rstrip(TAIL) == (self._text(rng) or "").rstrip(TAIL)
		except comtypes.COMError:
			return False

	def _sameElementAt(self, el, rect):
		left, top, w, h = rect
		x, y = left + w // 2, top + h // 2  # 整個元件：看正中間（字的那一行才看行首）
		try:
			at = self.uia.ElementFromPoint(self.UIA.tagPOINT(x, y))
			if not at:
				return False
			if self.uia.CompareElements(at, el):
				return True
			# 蓋著透明外框的（LINE）：照抓字時的方法找到的才算
			inner = self._hitInside(at, x, y)
			return inner is not None and bool(self.uia.CompareElements(inner, el))
		except comtypes.COMError:
			return False

	# ---- 文字游標移到念到的地方 ----
	def _job_place(self, cur, view, off, tell):
		"""只在焦點就在那個輸入框或文件、而且沒有選取文字時移；做不到就不動。"""
		done = False
		if cur[0] == "edit":
			done = self._placeEdit(cur[1], cur[2], view, off)
		elif cur[0] == "ia2":
			done = self._placeIa2(cur, view, off)
		elif cur[0] == "uia":
			done = self._placeUia(cur[1], view, off)
		return Result("placed", view) if done and tell else None

	def _placeEdit(self, hwnd, line, view, off):
		sel = user32.SendMessageW(hwnd, EM_GETSEL, 0, 0)
		if magnifier.focusHwnd() != hwnd or sel & 0xFFFF != (sel >> 16) & 0xFFFF:
			return
		start = user32.SendMessageW(hwnd, EM_LINEINDEX, line, 0)
		i = autoread.rawIndex(editLine(hwnd, line) or "", view, off)
		if start < 0 or i is None:
			return
		user32.SendMessageW(hwnd, EM_SETSEL, start + i, start + i)
		user32.SendMessageW(hwnd, EM_SCROLLCARET, 0, 0)
		return True

	def _placeIa2(self, cur, view, off):
		_kind, el, t, start, end = cur
		pid = wt.DWORD()
		user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), ctypes.byref(pid))
		if el.CurrentProcessId != pid.value:
			return
		if self._ia2Last is not None and self._ia2Selected(self._ia2Last):
			return
		i = autoread.rawIndex(t.text(start, end) or "", view, off)
		if i is not None:
			t.setCaretOffset(start + i)
			return True

	def _ia2Selected(self, el):
		"""LibreOffice 游標所在的段落有沒有選取文字。"""
		try:
			t = self._ia2Of(el)
			return t is not None and t.nSelections > 0 and len(set(t.selection(0))) > 1
		except (comtypes.COMError, OSError, ValueError):
			return False

	def _placeUia(self, line, view, off):
		el = self.uia.GetFocusedElement()
		if not el or el.CurrentIsPassword or el.CurrentControlType not in (50003, 50004, 50020, 50030):
			return
		if processName(el.CurrentProcessId) in TERMINALS or not el.GetCurrentPropertyValue(IS_TEXT_PATTERN_AVAILABLE):
			return
		if (el.CurrentControlType == 50030 and el.GetCurrentPropertyValue(IS_VALUE_PATTERN_AVAILABLE)
				and el.GetCurrentPropertyValue(VALUE_IS_READ_ONLY) is True):
			return  # 網頁這類唯讀的文件（同 _caretOf）
		tp = el.GetCurrentPattern(TEXT_PATTERN).QueryInterface(self.UIA.IUIAutomationTextPattern)
		doc = tp.DocumentRange
		# 念的字要在有焦點的輸入框裡（別的文件的範圍會出錯，由 _run 接住）
		if (line.CompareEndpoints(ENDPOINT_START, doc, ENDPOINT_START) < 0
				or line.CompareEndpoints(ENDPOINT_START, doc, ENDPOINT_END) > 0):
			return
		sel = tp.GetSelection()
		if not sel or sel.Length != 1:
			return
		sel = sel.GetElement(0)
		if sel.CompareEndpoints(ENDPOINT_START, sel, ENDPOINT_END) != 0:
			return
		i = autoread.rawIndex(self._text(line) or "", view, off)
		if i is None:
			return
		want = len(autoread.seen(view[:off]))
		if self._spans.get(self._text(line) or ""):
			r = self._inMathLine(line, want)
			if r is None:
				return
			r.Select()
			return True
		r = line.Clone()
		r.MoveEndpointByRange(ENDPOINT_END, r, ENDPOINT_START)
		if i:
			r.Move(UNIT_CHAR, i)
		for _n in range(5):
			# Word 的欄位、數學式算字數的方法不一樣：量一下前面有幾個字，差多少再移多少
			before = line.Clone()
			before.MoveEndpointByRange(ENDPOINT_END, r, ENDPOINT_START)
			d = want - len(autoread.seen(self._text(before)))
			if d == 0:
				break
			if r.Move(UNIT_CHAR, d) == 0:
				return
		else:
			return
		r.MoveEndpointByRange(ENDPOINT_END, r, ENDPOINT_START)
		r.Select()
		return True

	def _inMathLine(self, line, want):
		"""這一行前面有 want 個看得到的字的位置。數學式念成好幾個字，在文件裡卻算一個或很多個：用對半找的。"""
		def at(n):
			r = line.Clone()
			r.MoveEndpointByRange(ENDPOINT_END, r, ENDPOINT_START)
			if n:
				r.Move(UNIT_CHAR, n)
				r.MoveEndpointByRange(ENDPOINT_END, r, ENDPOINT_START)
			before = line.Clone()
			before.MoveEndpointByRange(ENDPOINT_END, r, ENDPOINT_START)
			past = r.CompareEndpoints(ENDPOINT_START, line, ENDPOINT_END) > 0
			return r, 1 << 30 if past else len(autoread.seen(text[:self._offsetIn(text, len(self._text(before, False)))]))
		text = self._text(line)
		low, high = 0, 2048  # 不夠的話（很長的段落）下面會發現對不上，不移
		while low < high:
			mid = (low + high) // 2
			if at(mid)[1] >= want:
				high = mid
			else:
				low = mid + 1
		r, n = at(low)
		if n > want and low and not at(low - 1)[1]:
			return at(0)[0]  # 自動編號後面就是數學式：編號不在文件的字裡，移到最前面
		return r if n == want else None

	def canMove(self):
		"""目前這一行可以往前後移（文件裡的字；按鈕之類不行）。"""
		cur = self.cur
		return cur is not None and cur[0] not in ("el", "cap")

	def _editMove(self, delta, unit, origin):
		_kind, hwnd, line = self.cur
		count = user32.SendMessageW(hwnd, EM_GETLINECOUNT, 0, 0)
		step = 1 if delta > 0 else -1
		n = line
		text = None
		for _i in range(200):
			n += step
			if not 0 <= n < count:
				return Result("end", origin=origin)
			text = editLine(hwnd, n, unit)
			if text and text.strip():
				break
		else:
			return Result("end", origin=origin)
		# 不在畫面上就捲過去，只捲剛好讓這一行露出來的行數
		first = user32.SendMessageW(hwnd, EM_GETFIRSTVISIBLELINE, 0, 0)
		cr = wt.RECT()
		user32.GetClientRect(hwnd, ctypes.byref(cr))
		top = editRects(hwnd, first)
		lineH = top[0][3] if top else 20
		visible = max(1, cr.bottom // lineH)
		if n < first:
			user32.SendMessageW(hwnd, EM_LINESCROLL, 0, n - first)
		elif n > first + visible - 1:
			user32.SendMessageW(hwnd, EM_LINESCROLL, 0, n - (first + visible - 1))
		rects = editRects(hwnd, n)
		self.cur = ("edit", hwnd, n)
		return Result("move", text=text, rects=rects, origin=origin)


def windowClass(hwnd):
	buf = ctypes.create_unicode_buffer(64)
	user32.GetClassNameW(hwnd, buf, 64)
	return buf.value


def editLineAt(hwnd, x, y):
	"""傳統 Edit 控制項：螢幕上 (x, y) 是第幾行，不在文字框裡就 None。"""
	p = wt.POINT(x, y)
	user32.ScreenToClient(hwnd, ctypes.byref(p))
	if p.x < 0 or p.y < 0:
		return None
	r = user32.SendMessageW(hwnd, EM_CHARFROMPOS, 0, (p.y & 0xFFFF) << 16 | (p.x & 0xFFFF))
	if r == -1:
		return None
	return (r >> 16) & 0xFFFF


def editLine(hwnd, line, unit=UNIT_LINE):
	"""傳統 Edit 控制項第 line 行的字（舊記事本沒開自動換行時一行就是一段）。"""
	start = user32.SendMessageW(hwnd, EM_LINEINDEX, line, 0)
	if start < 0:
		return None
	n = user32.SendMessageW(hwnd, EM_LINELENGTH, start, 0)
	if n <= 0:
		return None
	buf = ctypes.create_unicode_buffer(n + 2)
	ctypes.cast(buf, ctypes.POINTER(ctypes.c_ushort))[0] = n + 1  # 第一個 WORD 是緩衝區大小
	got = user32.SendMessageW(hwnd, EM_GETLINE, line, ctypes.addressof(buf))
	return buf.value[:got] or None


def editPara(hwnd, pos):
	"""傳統 Edit 控制項第 pos 個字所在的一段（自動換行時一段有好幾行）：同 Grabber._paraOf。"""
	n = user32.SendMessageW(hwnd, WM_GETTEXTLENGTH, 0, 0)
	if n < 0 or n > 65535:
		return None  # EM_GETSEL 超過 65535 個字不準
	buf = ctypes.create_unicode_buffer(n + 1)
	user32.SendMessageW(hwnd, WM_GETTEXT, n + 1, ctypes.addressof(buf))
	text = buf.value
	pos = min(pos, len(text))
	start = max(text.rfind("\n", 0, pos), text.rfind("\r", 0, pos)) + 1
	ends = [i for i in (text.find("\r", pos), text.find("\n", pos)) if i >= 0]
	return ("edit", hwnd), text[start:pos], text[pos : min(ends) if ends else len(text)]


def _charPos(hwnd, ch):
	r = user32.SendMessageW(hwnd, EM_POSFROMCHAR, ch, 0)
	if r == -1:
		return None
	x, y = ctypes.c_short(r & 0xFFFF).value, ctypes.c_short((r >> 16) & 0xFFFF).value
	return x, y


def editRects(hwnd, line):
	"""傳統 Edit 控制項第 line 行在螢幕上的位置；捲出畫面就是 []。"""
	start = user32.SendMessageW(hwnd, EM_LINEINDEX, line, 0)
	if start < 0:
		return []
	n = user32.SendMessageW(hwnd, EM_LINELENGTH, start, 0)
	a = _charPos(hwnd, start)
	if a is None:
		return []
	nxt = user32.SendMessageW(hwnd, EM_LINEINDEX, line + 1, 0)
	b = _charPos(hwnd, nxt) if nxt > start else None
	h = (b[1] - a[1]) if b and b[1] > a[1] else 20
	e = _charPos(hwnd, start + n - 1) if n > 0 else None
	w = (e[0] - a[0] + h // 2) if e and e[1] == a[1] else h
	cr = wt.RECT()
	user32.GetClientRect(hwnd, ctypes.byref(cr))
	if a[1] + h <= 0 or a[1] >= cr.bottom:
		return []
	p = wt.POINT(a[0], a[1])
	user32.ClientToScreen(hwnd, ctypes.byref(p))
	return [(p.x, p.y, max(w, 8), h)]
