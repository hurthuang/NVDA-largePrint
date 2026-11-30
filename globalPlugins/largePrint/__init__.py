# 大字顯示 Large Print
# 把 NVDA 要報讀的句子用大字重新畫出來，放大很多倍也清楚。
# 取句子：包住 speech.extensions.filter_speechSequence.apply，在所有 filter 之前抄下原文
#   （WorldVoice 在 filter 裡就套語音字典，pre_speech 拿到的已經是 DictSwitcher 換過的字，例如記號→記浩），
#   再在 pre_speech（語音模式判斷之前，語音關掉也有）時收進來。
# 全螢幕放大鏡會把這個視窗一起放大（又糊），所以開大字時暫停 NVDA 放大鏡，關掉再恢復。
# 只顯示焦點與內容的文字：ui.message 的提示不收；角色、狀態、位置資訊（getPropertiesSpeech 一項一個字串）
#   從內容分出來，預設放在狀態列（設定可改成不顯示、跟內容一起）。
# 大字開著時，翻頁、字大小的按鍵不停語音（包住 KeyboardInputGesture.speechEffectWhenExecuted）。

import collections
import ctypes
import json
import os
import re
import tempfile
import threading
import time
import urllib.request
import builtins

import addonHandler
import config
import controlTypes
import globalPluginHandler
import gui
import inputCore
import keyboardHandler
import tones
import speech
import ui
import wx
from gui import guiHelper, nvdaControls
from gui.settingsDialogs import NVDASettingsDialog, SettingsPanel
from logHandler import log
from scriptHandler import script
from speech.commands import CallbackCommand
from speech.extensions import filter_speechSequence, pre_speech

from . import zhuyin

addonHandler.initTranslation()


def _nvda(s):
	"""NVDA 自己的翻譯（initTranslation 之後 _ 是附加元件的翻譯）。"""
	return builtins._(s)


# Translators: name of the add-on (settings category, input gestures category, window title)
CATEGORY = _("Large Print")

POSITIONS = [
	("auto", _("Automatic (above or below, away from the focus)")),
	("follow", _("Follow the focus (below it, or above if there is no room)")),
	("top", _("Always at the top")),
	("bottom", _("Always at the bottom")),
]
SCHEMES = [
	("yellowOnBlack", _("Yellow on black"), (0, 0, 0), (255, 255, 0)),
	("whiteOnBlack", _("White on black"), (0, 0, 0), (255, 255, 255)),
	("greenOnBlack", _("Green on black"), (0, 0, 0), (0, 255, 0)),
	("blackOnWhite", _("Black on white"), (255, 255, 255), (0, 0, 0)),
	("blackOnYellow", _("Black on yellow"), (255, 255, 0), (0, 0, 0)),
	("whiteOnBlue", _("White on blue"), (0, 0, 128), (255, 255, 255)),
]
# 自選顏色（字色、底色在 fgColor／bgColor）
CUSTOM_SCHEME = "custom"
# 對比低於這個值，存設定前先提醒（WCAG 大字的最低要求是 3:1）
MIN_CONTRAST = 3.0
DEFAULT_FACE = "Microsoft JhengHei"
# 滑鼠移動後幾秒內，大字視窗照滑鼠的位置避開（之後換焦點、移動游標就回到照焦點）
MOUSE_RECENT = 3.0
# 跟著語音自動翻頁：在這些標點後面切開回報念到哪裡（英文標點要後面接空白，3.14、1,000 不切）
PAGE_CUT_RE = re.compile(r"[，。、；：！？…]+[」』）〉》]*|[,;:!?.]+[\"')\]]*(?=\s)|\n")
# 輸入法選字時大字顯示什麼
CANDIDATES = [
	("list", _("Candidates and their numbers")),
	("words", _("Candidates and related words (as NVDA speaks them)")),
]
# 角色、狀態、位置資訊（標題、表格第幾列第幾欄、清單第幾項…）放哪裡
STRUCTURES = [
	("status", _("In the status line (small text at the top of the window)")),
	("hide", _("Hidden")),
	("inline", _("With the content")),
]

config.conf.spec["largePrint"] = {
	"fontSize": "integer(default=120, min=16, max=800)",
	"heightPercent": "integer(default=50, min=20, max=100)",
	"position": "string(default=auto)",
	"fontFace": f"string(default={DEFAULT_FACE})",
	"colors": "string(default=yellowOnBlack)",
	"speakOnPage": "boolean(default=True)",
	# 語音念到下一頁的字時，大字自動翻到那一頁（滑鼠指到一大段時手不用離開滑鼠）
	"autoPage": "boolean(default=True)",
	"showOnStartup": "boolean(default=False)",
	"pauseMagnifier": "boolean(default=True)",
	"bold": "boolean(default=False)",
	"opacity": "integer(default=80, min=50, max=100)",
	"structure": "string(default=status)",
	"candidateDisplay": "string(default=list)",
	"zhuyin": "boolean(default=False)",
	# 行距：一行高度是字高的百分之幾（以前固定 115）；字距：每個字後面多空字高的百分之幾
	"lineSpacing": "integer(default=115, min=100, max=300)",
	"charSpacing": "integer(default=0, min=0, max=100)",
	"fgColor": "string(default=#FFFF00)",
	"bgColor": "string(default=#000000)",
	# 顯示在哪個螢幕：primary 主螢幕、focus 焦點所在的螢幕、1、2…第幾個螢幕
	"display": "string(default=primary)",
}

# ---- 檢查更新（跟作者其他附加元件同一套做法）----
GITHUB_LATEST_API = "https://api.github.com/repos/hurthuang/NVDA-largePrint/releases/latest"
RELEASES_URL = "https://github.com/hurthuang/NVDA-largePrint/releases"
USER_AGENT = "largePrint-update-check"


def _parseVersion(v):
	nums = [int(p) for p in re.findall(r"\d+", v)]
	nums += [0] * (4 - len(nums))
	return tuple(nums[:4])


def _currentVersion():
	try:
		return addonHandler.getCodeAddon().manifest.get("version", "0")
	except Exception:
		return "0"


def _fromStore():
	"""從 NVDA 附加元件商店安裝的，NVDA 會在 addons 資料夾放「<名稱>.json」；這時更新交給商店，不自己查 GitHub。"""
	try:
		return os.path.isfile(addonHandler.getCodeAddon().path + ".json")
	except Exception:
		return False


def _checkUpdateWorker(silent=False):
	"""silent=True 是啟動時自動檢查：沒有新版、連不上網路都不出聲。"""
	if _fromStore():
		if not silent:
			wx.CallAfter(ui.message, _("This add-on was installed from the NVDA Add-on Store. Please update it there."))
		return
	current = _currentVersion()
	req = urllib.request.Request(
		GITHUB_LATEST_API,
		headers={"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"},
	)
	try:
		with urllib.request.urlopen(req, timeout=10) as resp:
			data = json.loads(resp.read().decode("utf-8"))
	except Exception as e:
		if not silent:
			wx.CallAfter(ui.message, _("Update check failed: {error}").format(error=e))
		return
	if not data.get("tag_name"):
		# 例如 GitHub 查詢次數超過上限，回的是錯誤訊息，不是版本
		if not silent:
			wx.CallAfter(ui.message, _("Update check failed: {error}").format(
				error=data.get("message", _("no version information"))
			))
		return
	latest = data["tag_name"].lstrip("vV")
	if _parseVersion(latest) <= _parseVersion(current):
		if not silent:
			wx.CallAfter(ui.message, _("You have the latest version (v{current}).").format(current=current))
		return
	assetUrl = None
	for asset in data.get("assets", []):
		if asset.get("name", "").endswith(".nvda-addon"):
			assetUrl = asset.get("browser_download_url")
			break
	wx.CallAfter(_promptUpdate, latest, current, assetUrl, data.get("html_url", RELEASES_URL))


def _promptUpdate(latest, current, assetUrl, releaseUrl):
	"""主執行緒問使用者；按是才下載，交給 NVDA 原本的安裝流程。"""
	if not assetUrl:
		ui.browseableMessage(
			_("A new version is available: v{latest} (you have v{current}).\n\nDownload page:\n{url}").format(
				latest=latest, current=current, url=releaseUrl
			),
			_("Large Print update"),
		)
		return
	result = gui.messageBox(
		_("Large Print v{latest} is available (you have v{current}).\n\nDownload and install it now?").format(
			latest=latest, current=current
		),
		_("Large Print update"),
		wx.YES_NO | wx.ICON_QUESTION,
	)
	if result == wx.YES:
		ui.message(_("Downloading the update…"))
		threading.Thread(target=_downloadAndInstallWorker, args=(assetUrl,), daemon=True).start()


def _downloadAndInstallWorker(assetUrl):
	req = urllib.request.Request(assetUrl, headers={"User-Agent": USER_AGENT})
	try:
		with urllib.request.urlopen(req, timeout=30) as resp:
			content = resp.read()
	except Exception as e:
		wx.CallAfter(ui.message, _("Downloading the update failed: {error}").format(error=e))
		return
	tmpPath = os.path.join(tempfile.gettempdir(), "largePrint-update.nvda-addon")
	try:
		with open(tmpPath, "wb") as f:
			f.write(content)
	except Exception as e:
		wx.CallAfter(ui.message, _("Saving the update failed: {error}").format(error=e))
		return
	# 交給系統開啟，跑 NVDA 原本的附加元件安裝確認
	wx.CallAfter(os.startfile, tmpPath)


def checkForUpdate(silent=False):
	threading.Thread(target=_checkUpdateWorker, kwargs={"silent": silent}, daemon=True).start()


# 不放在行首的標點（放不下時掛在上一行尾）
NO_LINE_START = set("，。、；：！？）」』〉》】,.;:!?)]}…")
TOKEN_RE = re.compile(r"[A-Za-z0-9À-ɏ'’\-]+|\s+|.", re.S)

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

_plugin = None


def conf():
	return config.conf["largePrint"]


def parseColour(s, default):
	"""「#RRGGBB」→ (r, g, b)，看不懂就用 default。"""
	s = (s or "").strip().lstrip("#")
	if len(s) == 6:
		try:
			return tuple(int(s[i : i + 2], 16) for i in (0, 2, 4))
		except ValueError:
			pass
	return default


def colourHex(rgb):
	return "#{:02X}{:02X}{:02X}".format(*rgb)


def contrastRatio(a, b):
	"""兩個顏色的對比（WCAG 2 的算法，1～21）。"""

	def lum(rgb):
		out = []
		for v in rgb:
			v /= 255
			out.append(v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4)
		return 0.2126 * out[0] + 0.7152 * out[1] + 0.0722 * out[2]

	hi, lo = sorted((lum(a), lum(b)), reverse=True)
	return (hi + 0.05) / (lo + 0.05)


def schemeColours():
	"""(底色, 字色)，都是 (r, g, b)。"""
	c = conf()
	key = c["colors"]
	if key == CUSTOM_SCHEME:
		return parseColour(c["bgColor"], SCHEMES[0][2]), parseColour(c["fgColor"], SCHEMES[0][3])
	for k, _label, bg, fg in SCHEMES:
		if k == key:
			return bg, fg
	return SCHEMES[0][2], SCHEMES[0][3]


def colors():
	bg, fg = schemeColours()
	dim = tuple((a + b) // 2 for a, b in zip(bg, fg))
	return wx.Colour(*bg), wx.Colour(*fg), wx.Colour(*dim)


def _primaryDisplay():
	for i in range(wx.Display.GetCount()):
		if wx.Display(i).IsPrimary():
			return i
	return 0


def focusPoint():
	"""游標（或焦點）在螢幕上的位置 (x, y)，拿不到就 None。"""
	import api
	import textInfos

	try:
		ti = api.getCaretObject().makeTextInfo(textInfos.POSITION_CARET)
		try:
			ti.expand(textInfos.UNIT_CHARACTER)
			rects = ti.boundingRects
			if rects:
				r = rects[0]
				return r.left + r.width // 2, r.top + r.height // 2
		except Exception:
			pass
		p = ti.pointAtStart
		return p.x, p.y
	except Exception:
		pass
	try:
		loc = api.getFocusObject().location
		if loc:
			return loc.left + loc.width // 2, loc.top + loc.height // 2
	except Exception:
		pass
	return None


def displayGeometry():
	"""大字要放在哪個螢幕（wx.Rect）。設定的螢幕不在了（拔掉外接螢幕）就用主螢幕。"""
	mode = conf()["display"]
	idx = -1
	try:
		if mode == "focus":
			pt = (_plugin._recentMouse() if _plugin else None) or focusPoint()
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


_PLACEHOLDER_RE = re.compile(r"\{\w*\}|%[sd]")


def _fmtRe(fmt, subs=None):
	"""把翻譯好的格式字串變成正規式：{名稱}、%s、%d 換成 subs 裡的式子，沒給的當數字。"""
	subs = subs or {}
	out, pos = [], 0
	for m in _PLACEHOLDER_RE.finditer(fmt):
		out.append(re.escape(fmt[pos : m.start()]))
		name = m.group(0).strip("{}%") if m.group(0).startswith("{") else m.group(0)
		out.append(subs.get(name, r"\d+"))
		pos = m.end()
	out.append(re.escape(fmt[pos:]))
	return "".join(out)


def _plurals(singular, plural):
	"""ngettext 的單數、複數兩種翻譯。"""
	return {builtins.ngettext(singular, plural, 1), builtins.ngettext(singular, plural, 2)}


def _buildNoise():
	"""角色、狀態、位置資訊的念法（NVDA 目前語言），整個字串相同（或符合句型）才算。
	句型照 NVDA speech.py 的 getControlFieldSpeech、getPropertiesSpeech、getTableInfoSpeech 等。"""
	words = set()
	roleTexts = set()
	for role in controlTypes.Role:
		try:
			words.add(role.displayString)
			roleTexts.add(role.displayString)
		except Exception:
			pass
	try:
		import aria

		landmark = controlTypes.Role.LANDMARK.displayString
		for name in aria.landmarkRoles.values():
			words.add(f"{name} {landmark}")
			roleTexts.add(f"{name} {landmark}")
	except Exception:
		pass
	try:
		for cur in controlTypes.IsCurrent:
			if cur != controlTypes.IsCurrent.NO:
				words.add(cur.displayString)
	except Exception:
		pass
	for s in (_nvda("out of table"), _nvda("has details")):
		words.add(s)
	for state in controlTypes.State:
		# 沒有翻譯的狀態會在 nvda.log 記錯誤，先查有沒有標籤
		try:
			if state not in state._displayStringLabels:
				continue
		except Exception:
			continue
		for attr in ("displayString", "negativeDisplayString"):
			try:
				words.add(getattr(state, attr))
			except Exception:
				pass
	words.discard("")
	roleTexts.discard("")
	roles = "(?:" + "|".join(re.escape(r) for r in sorted(roleTexts, key=len, reverse=True)) + ")"
	rowCount = "(?:" + "|".join(_fmtRe(f) for f in _plurals("{rowCount} row", "{rowCount} rows")) + ")"
	colCount = "(?:" + "|".join(_fmtRe(f) for f in _plurals("{columnCount} column", "{columnCount} columns")) + ")"
	pats = [
		_fmtRe(_nvda("{number} of {total}")),
		_fmtRe(_nvda("level %s")),
		_fmtRe(_nvda("heading level %d")),
		_fmtRe(_nvda("row %s")),
		_fmtRe(_nvda("column %s")),
		_fmtRe(_nvda("through {endRow}")),
		_fmtRe(_nvda("through {endCol}")),
		_fmtRe(_nvda("through row {row} column {column}")),
		_fmtRe(_nvda("column {0} of {1}")),
		_fmtRe(_nvda("with {rowCountTranslation} and {colCountTranslation}"),
			{"rowCountTranslation": rowCount, "colCountTranslation": colCount}),
		_fmtRe(_nvda("table with {columnCountText} and {rowCountText}"),
			{"columnCountText": colCount, "rowCountText": rowCount}),
		# 離開清單、離開 導覽 地標（roleText 用空格接起來）
		_fmtRe(_nvda("out of %s"), {"%s": f"{roles}(?: {roles})*"}),
		_fmtRe(_nvda("has %s"), {"%s": roles}),
	]
	for singular, plural in (
		("with %s column", "with %s columns"),
		("with %s row", "with %s rows"),
		("with %s item", "with %s items"),
		("%s column", "%s columns"),
	):
		pats.extend(_fmtRe(f) for f in _plurals(singular, plural))
	return words, re.compile("^(?:" + "|".join(f"(?:{p})" for p in pats) + ")$")


def locateCaret(text, lines, offset):
	"""原文第 offset 個字在斷好的行裡是第幾行第幾個字 (li, ci)。
	wrapText 會把空白縮成一格、拿掉行首空白，所以逐字對回原文。游標在最後面時 ci＝那一行的長度。"""
	p = 0
	for li, line in enumerate(lines):
		for ci, ch in enumerate(line):
			if ch == " ":
				while p < len(text) and not text[p].isspace():
					p += 1
				idx = p
				p += 1
				# 斷行時縮成一格的空白：後面不是空白就把整串吃掉
				if not (ci + 1 < len(line) and line[ci + 1] == " "):
					while p < len(text) and text[p].isspace() and text[p] != "\n":
						p += 1
			else:
				idx = text.find(ch, p)
				if idx < 0:
					return None
				p = idx + 1
			if idx >= offset or (ch == " " and p > offset):
				return li, ci
		# 游標在這一行最後面（後面還有別行）：畫在行尾
		if li + 1 < len(lines):
			j = p
			while j < len(text) and text[j].isspace():
				j += 1
			if offset < j:
				return li, len(line)
	if not lines:
		return None
	return len(lines) - 1, len(lines[-1])


def wrapText(dc, text, maxWidth, keepSpaces=False):
	"""中文逐字、英文以字為單位斷行。keepSpaces：編輯區照原文保留每一個空白（游標才對得上）。"""
	lines = []
	for para in text.split("\n"):
		line, lineW = "", 0
		first = True
		for tok in TOKEN_RE.findall(para):
			if tok.isspace():
				if keepSpaces:
					if not line and not first:
						continue  # 斷行處的空白不放到下一行開頭
					tok = tok.replace("\t", " ")  # Tab 換成空白；全形空白照留（候選字之間）
				else:
					if not line:
						continue
					tok = " "
			first = False
			w = dc.GetTextExtent(tok)[0]
			if lineW + w <= maxWidth or not line:
				if w > maxWidth and len(tok) > 1:
					# 單一個很長的英文字：逐字拆
					for ch in tok:
						cw = dc.GetTextExtent(ch)[0]
						if lineW + cw > maxWidth and line:
							lines.append(line)
							line, lineW = "", 0
						line += ch
						lineW += cw
					continue
				line += tok
				lineW += w
			elif tok in NO_LINE_START:
				line += tok
				lines.append(line)
				line, lineW = "", 0
			else:
				lines.append(line.rstrip())
				if tok.isspace():
					line, lineW = "", 0
				else:
					line, lineW = tok, w
		lines.append(line if keepSpaces else line.rstrip())
	if keepSpaces:
		# 編輯區的空白行也要顯示（游標畫在那一行）
		return lines or [""]
	while lines and not lines[-1].strip():
		lines.pop()
	return lines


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


def _isCandidate(obj):
	try:
		from NVDAObjects.behaviors import CandidateItem

		return isinstance(obj, CandidateItem)
	except Exception:
		return False


def _composing():
	"""輸入法正在組字或選字（焦點是 InputComposition 或候選字）。"""
	try:
		import api
		from NVDAObjects.inputComposition import InputComposition

		focus = api.getFocusObject()
		return isinstance(focus, InputComposition) or _isCandidate(focus)
	except Exception:
		return False


def focusSpan():
	"""游標（或焦點）在螢幕上的上下範圍 (top, bottom)，拿不到就 None。"""
	import api
	import textInfos

	try:
		ti = api.getCaretObject().makeTextInfo(textInfos.POSITION_CARET)
		try:
			ti.expand(textInfos.UNIT_CHARACTER)
			rects = ti.boundingRects
			if rects:
				return min(r.top for r in rects), max(r.bottom for r in rects)
		except Exception:
			pass
		p = ti.pointAtStart
		return p.y, p.y + 24
	except Exception:
		pass
	try:
		loc = api.getFocusObject().location
		if loc:
			return loc.top, loc.top + loc.height
	except Exception:
		pass
	return None


class BigTextFrame(wx.Frame):
	def __init__(self, plugin):
		super().__init__(
			None,
			title=CATEGORY,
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
		if _composing() and self._lastY is not None:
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
		span = focusSpan()
		if span and conf()["display"] != "focus":
			# 大字放在別的螢幕：焦點不在這個螢幕上就不用避開它
			pt = focusPoint()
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

	@staticmethod
	def _marks(text, lines, span, perPage, page):
		marks = []
		if not span or span[1] <= span[0]:
			return marks
		a = locateCaret(text, lines, span[0])
		b = locateCaret(text, lines, span[1])
		if not (a and b):
			return marks
		for li in range(a[0], b[0] + 1):
			if li // perPage != page:
				continue
			c0 = a[1] if li == a[0] else 0
			c1 = b[1] if li == b[0] else len(lines[li])
			if c1 > c0:
				marks.append((li - page * perPage, c0, c1))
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
				labels, si, offset = cands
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
				text = text[:offset] + sep.join(labels[start:end])
				s0 = offset + len(sep.join(labels[start:si])) + (1 if si > start else 0)
				selSpan = (s0, s0 + len(labels[si]))
		lines = wrapText(dc, text, geo.width - 2 * margin, keepSpaces=caret is not None)
		self.statusPx = max(16, size // 3)
		dc.SetFont(makeFont(self.statusPx))
		setCharSpacing(dc, 0)  # 狀態列不加字距
		statusLineH = dc.GetTextExtent("國")[1]
		maxH = geo.height * conf()["heightPercent"] // 100
		perPage = max(1, (maxH - 2 * margin - statusLineH) // self.lineH)
		pages = [lines[i : i + perPage] for i in range(0, len(lines), perPage)] or [[]]
		self.pageCount = len(pages)
		# 跟著語音自動翻頁時，用這次的斷行找念到的字在第幾頁
		self.layoutText, self.lines, self.perPage = text, lines, perPage
		page = self.plugin.pageIndex
		loc = locateCaret(text, lines, caret) if caret is not None else None
		if loc and self.plugin._jumpToCaret:
			# 編輯區那一行很長時，翻到游標所在的那一頁
			page = loc[0] // perPage
		self.plugin._jumpToCaret = False
		if page < 0 or page >= len(pages):
			page = len(pages) - 1 if page < 0 else 0
		self.plugin.pageIndex = page
		self.pageLines = pages[page]
		self.pageGlyphs = self._glyphs(lines, page * perPage, len(self.pageLines)) if zhuyinOn() else None
		self.caretPos = None
		if loc and loc[0] // perPage == page:
			self.caretPos = (loc[0] - page * perPage, loc[1])
		# 組字中的字畫底線、選到的候選字反白：[(這一頁第幾行, 從第幾個字, 到第幾個字)]
		self.compMarks = self._marks(text, lines, compSpan, perPage, page)
		self.selMarks = self._marks(text, lines, selSpan, perPage, page)
		parts = [s for s in (sentStatus, _("page {page}/{count}").format(page=page + 1, count=len(pages)) if len(pages) > 1 else "") if s]
		self.status = "　".join(parts)
		# 狀態列一直留著：組字的注音、角色資訊一下有一下沒有時，視窗高度才不會跟著變
		self.statusH = statusLineH
		# 同一句各頁高度一樣，翻頁時視窗不跳
		h = min(len(lines), perPage) * self.lineH + 2 * margin + self.statusH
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
		g = self.pageGlyphs[li] if self.pageGlyphs and li < len(self.pageGlyphs) else None
		pts = sorted(p for p in g if c0 <= p < c1) if g else []
		if not pts:
			dc.DrawText(line[c0:c1], m + dc.GetTextExtent(line[:c0])[0], y)
			return
		colour = dc.GetTextForeground()
		start = c0
		for p in pts:
			if p > start:
				dc.DrawText(line[start:p], m + dc.GetTextExtent(line[:start])[0], y)
			x = m + dc.GetTextExtent(line[:p])[0]
			if not zhuyin.drawGlyph(dc, g[p], x, y, colour):
				dc.DrawText(line[p], x, y)
			start = p + 1
		if start < c1:
			dc.DrawText(line[start:c1], m + dc.GetTextExtent(line[:start])[0], y)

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
		dc.SetFont(makeFont(round(self.fontPx * scale), main=True))
		setCharSpacing(dc, self.charPx)
		dc.SetTextForeground(fg)
		# 字本身的高度（行距加大時，底線、行尾游標貼著字，不是貼著整行）
		textBottom = min(self.lineH, self.textH * 115 // 100)
		y = m + self.statusH
		for i, line in enumerate(self.pageLines):
			self._drawRun(dc, line, i, 0, len(line), m, y)
			for li, c0, c1 in self.selMarks:
				if li == i:
					# 選到的候選字：反白
					x0 = m + dc.GetTextExtent(line[:c0])[0]
					seg = line[c0:c1]
					sw, sh = dc.GetTextExtent(seg)
					dc.SetPen(wx.TRANSPARENT_PEN)
					dc.SetBrush(wx.Brush(fg))
					dc.DrawRectangle(x0, y, sw, sh)
					dc.SetTextForeground(bg)
					self._drawRun(dc, line, i, c0, c1, m, y)
					dc.SetTextForeground(fg)
			for li, c0, c1 in self.compMarks:
				if li == i:
					# 組字中（還沒送出）的字畫底線
					x0 = m + dc.GetTextExtent(line[:c0])[0]
					x1 = m + dc.GetTextExtent(line[:c1])[0]
					th = max(2, self.fontPx // 16)
					dc.SetPen(wx.TRANSPARENT_PEN)
					dc.SetBrush(wx.Brush(fg))
					dc.DrawRectangle(x0, y + textBottom - th, x1 - x0, th)
			if self.caretPos and self.caretPos[0] == i:
				# 游標的字：反白（底色、字色對調）；游標在行尾就畫一條直線
				ci = self.caretPos[1]
				x = m + dc.GetTextExtent(line[:ci])[0]
				if ci < len(line):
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
			y += self.lineH


class BigTextSettingsPanel(SettingsPanel):
	title = CATEGORY

	def makeSettings(self, settingsSizer):
		h = guiHelper.BoxSizerHelper(self, sizer=settingsSizer)
		c = conf()
		self.position = h.addLabeledControl(_("&Position:"), wx.Choice, choices=[label for _k, label in POSITIONS])
		keys = [k for k, _label in POSITIONS]
		self.position.SetSelection(keys.index(c["position"]) if c["position"] in keys else 0)
		# 螢幕：主螢幕、焦點所在的螢幕，再列出現在接著的每個螢幕
		self.displayKeys = ["primary", "focus"]
		# Translators: choices of the Display setting
		labels = [_("Primary display"), _("The display with the focus")]
		for i in range(wx.Display.GetCount()):
			d = wx.Display(i)
			g = d.GetGeometry()
			# Translators: one display in the Display setting, for example "Display 2 (1920 × 1080)"
			label = _("Display {n} ({w} × {h})").format(n=i + 1, w=g.width, h=g.height)
			if d.IsPrimary():
				# Translators: added after the primary display in the Display setting
				label += _(", primary")
			self.displayKeys.append(str(i + 1))
			labels.append(label)
		if c["display"] not in self.displayKeys:
			# 設定的螢幕現在沒接著：保留在清單裡，不然一存設定就被改掉
			self.displayKeys.append(c["display"])
			# Translators: a display in the Display setting that is not connected now
			labels.append(_("Display {n} (not connected)").format(n=c["display"]))
		self.display = h.addLabeledControl(_("&Display:"), wx.Choice, choices=labels)
		self.display.SetSelection(self.displayKeys.index(c["display"]))
		self.height = h.addLabeledControl(
			_("Maximum &height (percent of the screen):"), nvdaControls.SelectOnFocusSpinCtrl,
			min=20, max=100, initial=c["heightPercent"],
		)
		self.size = h.addLabeledControl(
			_("Text &size (pixels):"), nvdaControls.SelectOnFocusSpinCtrl,
			min=16, max=800, initial=c["fontSize"],
		)
		# Translators: setting; height of a line as a percentage of the text height (115 was the fixed value before)
		self.lineSpacing = h.addLabeledControl(
			_("&Line spacing (percent of the text height):"), nvdaControls.SelectOnFocusSpinCtrl,
			min=100, max=300, initial=c["lineSpacing"],
		)
		# Translators: setting; extra space after each character as a percentage of the text size
		self.charSpacing = h.addLabeledControl(
			_("Ch&aracter spacing (percent of the text size):"), nvdaControls.SelectOnFocusSpinCtrl,
			min=0, max=100, initial=c["charSpacing"],
		)
		faces = sorted({f for f in wx.FontEnumerator.GetFacenames() if not f.startswith("@")}, key=str.lower)
		if c["fontFace"] not in faces:
			faces.insert(0, c["fontFace"])
		self.faces = faces
		self.face = h.addLabeledControl(_("&Font:"), wx.Choice, choices=faces)
		self.face.SetSelection(faces.index(c["fontFace"]))
		self.bold = h.addItem(wx.CheckBox(self, label=_("&Bold")))
		self.bold.SetValue(c["bold"])
		# Translators: setting; when on, Chinese characters are drawn with Zhuyin (Bopomofo) beside them using the bundled font
		self.zhuyin = h.addItem(wx.CheckBox(self, label=_("Show &Zhuyin (Bopomofo) beside Chinese characters")))
		self.zhuyin.SetValue(c["zhuyin"])
		# Translators: the last choice of the Colors setting; the text and background colors below are used
		self.scheme = h.addLabeledControl(_("&Colors:"), wx.Choice, choices=[s[1] for s in SCHEMES] + [_("Custom")])
		skeys = [s[0] for s in SCHEMES] + [CUSTOM_SCHEME]
		self.scheme.SetSelection(skeys.index(c["colors"]) if c["colors"] in skeys else 0)
		self.scheme.Bind(wx.EVT_CHOICE, lambda evt: self._updateCustomColours())
		# 一般按鈕，按鈕上寫「自選字色：#FFFF00」，螢幕報讀念得出現在的顏色；按下去開 Windows 的色彩對話框
		# （guiHelper.addLabeledControl 不支援 wx.ColourPickerCtrl，設定頁會開不起來）
		self._colours = {
			"fg": parseColour(c["fgColor"], SCHEMES[0][3]),
			"bg": parseColour(c["bgColor"], SCHEMES[0][2]),
		}
		self.fgColour = h.addItem(wx.Button(self))
		self.fgColour.Bind(wx.EVT_BUTTON, lambda evt: self._pickColour("fg"))
		self.bgColour = h.addItem(wx.Button(self))
		self.bgColour.Bind(wx.EVT_BUTTON, lambda evt: self._pickColour("bg"))
		self._labelColourButtons()
		self._updateCustomColours()
		self.opacity = h.addLabeledControl(
			_("Opaci&ty (percent, 100 = opaque):"), nvdaControls.SelectOnFocusSpinCtrl,
			min=50, max=100, initial=c["opacity"],
		)
		self.structure = h.addLabeledControl(
			_("Heading levels, table rows and columns and other position &information:"), wx.Choice, choices=[label for _k, label in STRUCTURES],
		)
		tkeys = [k for k, _label in STRUCTURES]
		self.structure.SetSelection(tkeys.index(c["structure"]) if c["structure"] in tkeys else 0)
		self.candidate = h.addLabeledControl(
			_("While choosing IME candidates, sho&w:"), wx.Choice, choices=[label for _k, label in CANDIDATES],
		)
		ckeys = [k for k, _label in CANDIDATES]
		self.candidate.SetSelection(ckeys.index(c["candidateDisplay"]) if c["candidateDisplay"] in ckeys else 0)
		self.speakOnPage = h.addItem(wx.CheckBox(self, label=_("&Read the page aloud when turning pages")))
		self.speakOnPage.SetValue(c["speakOnPage"])
		# Translators: setting; when on, Large Print turns to the next page by itself when speech reaches the text on it
		self.autoPage = h.addItem(wx.CheckBox(self, label=_("Turn pa&ges automatically as speech reaches them")))
		self.autoPage.SetValue(c["autoPage"])
		self.showOnStartup = h.addItem(wx.CheckBox(self, label=_("Sh&ow Large Print when NVDA starts")))
		self.showOnStartup.SetValue(c["showOnStartup"])
		# Translators: setting; when on, NVDA's magnifier is paused while Large Print is shown (otherwise it would magnify and blur the large print)
		self.pauseMagnifier = h.addItem(wx.CheckBox(self, label=_("Pause NVDA's &magnifier while Large Print is shown")))
		self.pauseMagnifier.SetValue(c["pauseMagnifier"])
		updateButton = h.addItem(wx.Button(self, label=_("Check for &updates")))
		updateButton.Bind(wx.EVT_BUTTON, lambda evt: checkForUpdate(silent=False))

	def _isCustom(self):
		return self.scheme.GetSelection() == len(SCHEMES)

	def _updateCustomColours(self):
		on = self._isCustom()
		self.fgColour.Enable(on)
		self.bgColour.Enable(on)

	def _labelColourButtons(self):
		# Translators: button; {colour} is the current custom text color, like #FFFF00
		self.fgColour.SetLabel(_("Custom te&xt color: {colour}").format(colour=colourHex(self._colours["fg"])))
		# Translators: button; {colour} is the current custom background color, like #000000
		self.bgColour.SetLabel(_("Custom backgrou&nd color: {colour}").format(colour=colourHex(self._colours["bg"])))

	def _pickColour(self, which):
		data = wx.ColourData()
		data.SetChooseFull(True)
		data.SetColour(wx.Colour(*self._colours[which]))
		with wx.ColourDialog(self, data) as dlg:
			if dlg.ShowModal() != wx.ID_OK:
				return
			# 一定要在對話框還在的時候抄成數字：GetColour() 傳回的是對話框裡的物件，
			# 離開 with 對話框刪掉後再讀會讀到已經釋放的記憶體，NVDA 直接當掉
			col = dlg.GetColourData().GetColour()
			rgb = (col.Red(), col.Green(), col.Blue())
		self._colours[which] = rgb
		self._labelColourButtons()
		self.Layout()

	def _pickedColours(self):
		return self._colours["fg"], self._colours["bg"]

	def isValid(self):
		if not self._isCustom():
			return True
		fg, bg = self._pickedColours()
		ratio = contrastRatio(fg, bg)
		if ratio >= MIN_CONTRAST:
			return True
		answer = gui.messageBox(
			# Translators: asked when saving custom colors whose contrast is low; {ratio} is like 2.1
			_(
				"The custom text and background colors have low contrast ({ratio}:1; at least 3:1 is recommended), "
				"so the large print may be hard to read. Save them anyway?"
			).format(ratio=f"{ratio:.1f}"),
			CATEGORY,
			wx.YES_NO | wx.NO_DEFAULT | wx.ICON_WARNING,
			self,
		)
		return answer == wx.YES

	def onSave(self):
		c = conf()
		c["position"] = POSITIONS[self.position.GetSelection()][0]
		c["display"] = self.displayKeys[self.display.GetSelection()]
		c["lineSpacing"] = self.lineSpacing.GetValue()
		c["charSpacing"] = self.charSpacing.GetValue()
		fg, bg = self._pickedColours()
		c["fgColor"] = colourHex(fg)
		c["bgColor"] = colourHex(bg)
		c["heightPercent"] = self.height.GetValue()
		c["fontSize"] = self.size.GetValue()
		c["fontFace"] = self.faces[self.face.GetSelection()]
		c["colors"] = CUSTOM_SCHEME if self._isCustom() else SCHEMES[self.scheme.GetSelection()][0]
		c["bold"] = self.bold.GetValue()
		c["zhuyin"] = self.zhuyin.GetValue()
		if c["zhuyin"]:
			zhuyin.preload()
		c["opacity"] = self.opacity.GetValue()
		c["structure"] = STRUCTURES[self.structure.GetSelection()][0]
		c["candidateDisplay"] = CANDIDATES[self.candidate.GetSelection()][0]
		c["speakOnPage"] = self.speakOnPage.GetValue()
		c["autoPage"] = self.autoPage.GetValue()
		c["showOnStartup"] = self.showOnStartup.GetValue()
		c["pauseMagnifier"] = self.pauseMagnifier.GetValue()
		if _plugin:
			wx.CallAfter(_plugin._refresh)
			wx.CallAfter(_plugin._applyMagnifierSetting)


class GlobalPlugin(globalPluginHandler.GlobalPlugin):
	scriptCategory = CATEGORY

	# 只有大字開著時才有的熱鍵（字大小沿用放大鏡的放大縮小鍵，放大鏡此時暫停）
	_shownGestures = {
		"kb:NVDA+shift+=": "fontBigger",
		"kb:NVDA+shift+-": "fontSmaller",
		"kb:NVDA+shift+pageUp": "previous",
		"kb:NVDA+shift+pageDown": "next",
	}

	def __init__(self):
		global _plugin
		super().__init__()
		_plugin = self
		self.history = collections.deque(maxlen=200)
		self.browseIndex = None  # None＝跟著最新的句子
		self.pageIndex = 0  # -1＝最後一頁
		self.frame = None
		self.shown = False
		self._suppress = 0
		self._magWasOn = False
		self._magWarned = False
		self._raw = None
		self._lineTimer = None
		self._pendingInfo = ""
		self._pendingFallback = ""
		self._lastLine = None  # 上一次顯示的編輯區那一行（TextInfo），判斷是不是同一行
		self._jumpToCaret = False  # 下次排版時翻到游標那一頁
		self._editLine = None  # 最近一次顯示的編輯區那一行 (文字, 游標)，選字時放在上面
		self._candEntry = False  # 最新一句是選字的顯示
		self._focusAt = 0.0
		self._mouseX = self._mouseY = None  # 跟隨滑鼠朗讀：最近一次滑鼠的位置
		self._mouseAt = 0.0
		self._inMouse = False  # 正在處理滑鼠移動（這時念的字是滑鼠指到的）
		self._rawMouse = False
		self._manualPage = False  # 這一句使用者自己翻過頁：不再跟著語音自動翻
		self._roleWords = set()
		for role in controlTypes.Role:
			try:
				self._roleWords.add(role.displayString)
			except Exception:
				pass
		self._roleWords.discard("")
		if conf()["zhuyin"]:
			zhuyin.preload()
		self._quietIds = {inputCore.normalizeGestureIdentifier(g) for g in self._shownGestures}
		try:
			self._noiseWords, self._noiseRe = _buildNoise()
		except Exception:
			log.debugWarning("largePrint: 角色狀態清單建立失敗", exc_info=True)
			self._noiseWords, self._noiseRe = set(), re.compile(r"(?!)")

		# 下面替換了 NVDA 的三個地方。關掉時只有「現在掛著的還是自己的」才換回去；
		# 別的附加元件在後面又包了一層的話不動它，自己那層改成直接轉交（_active=False）。
		self._active = True

		# NVDA 的提示訊息不收進大字
		self._origUiMessage = ui.message

		def message(*args, **kwargs):
			if not self._active:
				return self._origUiMessage(*args, **kwargs)
			self._suppress += 1
			try:
				return self._origUiMessage(*args, **kwargs)
			finally:
				self._suppress -= 1

		self._uiMessageWrapper = message
		ui.message = message

		# 在所有 filter（含 WorldVoice 套語音字典）之前抄下原文
		# _prevApply：替換前物件上自己的 apply（別的附加元件先換過的話是它的；沒有是 None）
		self._prevApply = filter_speechSequence.__dict__.get("apply")
		self._origApply = filter_speechSequence.apply

		def apply(value, **kwargs):
			if not self._active:
				return self._origApply(value, **kwargs)
			if not isinstance(value, list):
				value = list(value)
			if not self._suppress:
				try:
					value = self._markSegments(value)
				except Exception:
					log.debugWarning("largePrint: 分段失敗", exc_info=True)
			return self._origApply(value, **kwargs)

		self._applyWrapper = apply
		try:
			filter_speechSequence.apply = apply
		except Exception:
			log.debugWarning("largePrint: 無法在 filter 之前取原文", exc_info=True)

		# 大字開著時，翻頁、字大小的按鍵不停語音
		cls = keyboardHandler.KeyboardInputGesture
		self._origSpeechEffect = cls.__dict__.get("speechEffectWhenExecuted")
		origProp = cls.speechEffectWhenExecuted

		def speechEffect(gesture):
			try:
				if self._active and self.shown:
					if self._quietIds.intersection(gesture.normalizedIdentifiers):
						return None
					# NVDA+Shift+翻頁：按下 NVDA 鍵、Shift 時先不停語音，等後面的鍵決定
					# （不是翻頁鍵的話，那個鍵照樣會停語音；單按 Ctrl 仍然可以停語音）
					if gesture.isNVDAModifierKey or gesture.vkCode in (0x10, 0xA0, 0xA1):
						return None
			except Exception:
				pass
			return origProp.fget(gesture)

		self._speechEffectProp = property(speechEffect)
		try:
			cls.speechEffectWhenExecuted = self._speechEffectProp
		except Exception:
			log.debugWarning("largePrint: 無法讓翻頁鍵不停語音", exc_info=True)

		pre_speech.register(self.onPreSpeech)
		NVDASettingsDialog.categoryClasses.append(BigTextSettingsPanel)
		# 啟動後背景檢查一次更新（延遲幾秒，不搶 NVDA 啟動）；有新版才問，沒有就不出聲
		wx.CallLater(5000, checkForUpdate, True)
		# 啟動時開啟：等 NVDA 啟動完成（放大鏡已經啟動）才開，才能暫停放大鏡
		if conf()["showOnStartup"]:
			try:
				import core

				core.postNvdaStartup.register(self._showOnStartup)
			except Exception:
				wx.CallLater(3000, self._showOnStartup)

	def _showOnStartup(self):
		try:
			import core

			core.postNvdaStartup.unregister(self._showOnStartup)
		except Exception:
			pass
		if not self.shown:
			self._show()

	def terminate(self):
		global _plugin
		pre_speech.unregister(self.onPreSpeech)
		# 大字開著時重新載入外掛或停用附加元件：把暫停的放大鏡開回來
		self._resumeMagnifier()
		if self._lineTimer:
			self._lineTimer.Stop()
			self._lineTimer = None
		# 自己那層之後都直接轉交；還是最外層的才換回替換前的樣子
		self._active = False
		if ui.message is self._uiMessageWrapper:
			ui.message = self._origUiMessage
		if filter_speechSequence.__dict__.get("apply") is self._applyWrapper:
			if self._prevApply is not None:
				filter_speechSequence.apply = self._prevApply
			else:
				try:
					del filter_speechSequence.apply
				except AttributeError:
					pass
		cls = keyboardHandler.KeyboardInputGesture
		if cls.__dict__.get("speechEffectWhenExecuted") is self._speechEffectProp:
			if self._origSpeechEffect is not None:
				cls.speechEffectWhenExecuted = self._origSpeechEffect
			else:
				try:
					del cls.speechEffectWhenExecuted
				except AttributeError:
					pass
		try:
			NVDASettingsDialog.categoryClasses.remove(BigTextSettingsPanel)
		except ValueError:
			pass
		if self.frame:
			self.frame.Destroy()
			self.frame = None
		zhuyin.unloadFont()
		_plugin = None
		super().terminate()

	# ---- 取句子 ----
	def _markSegments(self, seq):
		"""用原文（還沒經過任何 filter）切段：遇到 CallbackCommand（讀出全部每一塊開頭的 lineReached）就分段。
		每段前面插一個自己的 CallbackCommand，語音念到那裡才換大字，讀出全部時才會跟著跑。"""
		mode = conf()["structure"]
		segments = []  # (插入位置, 內容, 角色狀態位置資訊)
		parts, infos = [], []
		start = 0
		# 內容的字串：(序列第幾項, 屬於第幾段, 在這段內容裡從第幾個字開始, 前面去掉幾個空白)
		contentItems = []

		def flush():
			if parts or (infos and mode == "status"):
				segments.append((start, " ".join(parts), " ".join(infos)))

		for i, item in enumerate(seq):
			if isinstance(item, CallbackCommand):
				flush()
				parts, infos = [], []
				start = i + 1
			elif isinstance(item, str):
				s = item.strip()
				if not s:
					continue
				if mode != "inline" and (s in self._noiseWords or self._noiseRe.match(s)):
					infos.append(s)
				else:
					off = sum(len(p) for p in parts) + len(parts)  # 段內容是 " ".join(parts)
					contentItems.append((i, len(segments), off, len(item) - len(item.lstrip())))
					parts.append(s)
		flush()
		self._raw = [(t, info) for _i, t, info in segments]
		mouse = self._rawMouse = self._inMouse
		if not segments:
			return seq
		starts = {pos: (text, info) for pos, text, info in segments}
		# 跟著語音自動翻頁：一段很長時，在標點後面切開、插 CallbackCommand 回報念到第幾個字。
		# 只在標點切，語音字典（WorldVoice 在 filter 裡套）的前後文才不會被切斷
		pieces = {}
		if conf()["autoPage"]:
			for i, seg, off, lead in contentItems:
				text = segments[seg][1]
				cuts = [m.end() for m in PAGE_CUT_RE.finditer(seq[i]) if m.end() < len(seq[i])]
				if not cuts:
					continue
				out = []
				prev = 0
				for c in cuts + [len(seq[i])]:
					at = off + max(0, prev - lead)
					if at > 0:
						out.append(CallbackCommand(lambda t=text, o=at: self._spokenAt(t, o), name="largePrint:at"))
					out.append(seq[i][prev:c])
					prev = c
				pieces[i] = out
		out = []
		for i, item in enumerate(seq):
			if i in starts:
				text, info = starts[i]
				out.append(CallbackCommand(lambda t=text, f=info: self._spoken(t, f, mouse), name="largePrint:segment"))
			if i in pieces:
				out.extend(pieces[i])
			else:
				out.append(item)
		return out

	def _spokenAt(self, text, offset):
		"""語音念到這段內容第 offset 個字：那個字在後面的頁就翻過去（不念，語音本來就在念）。"""
		if self._suppress or self._manualPage or self.browseIndex is not None or not self.history:
			return
		cur, _info, caret = self.history[-1]
		frame = self.frame
		if cur != text or caret is not None or not (self.shown and frame and frame.IsShown()):
			return
		if frame.pageCount < 2 or frame.layoutText != text:
			return
		loc = locateCaret(text, frame.lines, offset)
		if not loc:
			return
		page = loc[0] // frame.perPage
		if page > self.pageIndex:
			self.pageIndex = page
			self._refresh()

	def _speechIsAudible(self):
		"""語音真的會念出來、而且語音引擎會回報念到哪裡。"""
		try:
			if speech.getState().speechMode != speech.SpeechMode.talk:
				return False
			import synthDriverHandler

			synth = synthDriverHandler.getSynth()
			return synthDriverHandler.synthIndexReached in synth.supportedNotifications
		except Exception:
			return False

	def onPreSpeech(self, speechSequence=None, **kwargs):
		segments, self._raw = self._raw, None
		if self._suppress or not segments:
			return
		if self._speechIsAudible():
			return  # 念到每一段時由 CallbackCommand 換大字
		# 語音關掉、隨選模式、語音引擎不回報進度：直接顯示
		if not self._rawMouse and self._editLineMode() and not self._isFocusSpeech(segments[-1][1]):
			text, info = segments[-1]
			self._scheduleCaretLine(info, text)
			return
		for text, info in segments:
			self._addText(text, info)
		if self.shown:
			wx.CallAfter(self._refresh)

	def _spoken(self, text, info="", mouse=False):
		if self._suppress:
			return
		# 滑鼠指到的（跟隨滑鼠朗讀）照念的顯示，焦點在編輯區也一樣
		if not mouse and self._editLineMode() and not self._isFocusSpeech(info):
			# 編輯區（打字、輸入法送字、方向鍵）：不顯示念的那一個字，改顯示游標那一行
			self._scheduleCaretLine(info, text)
			return
		self._addText(text, info)
		if self.shown:
			self._refresh()

	def _addText(self, text, info="", caret=None):
		"""history 每一項是 (內容, 角色狀態位置資訊, 游標位置或 None)。"""
		if not text:
			# 只有資訊（例如按空白鍵後的「未勾選」）：是在講目前這一項，更新最新一句的狀態列
			if self.history:
				t, _info, c = self.history[-1]
				self.history[-1] = (t, info, c)
				self.browseIndex = None
			return
		self._lastLine = None
		self._candEntry = False
		if self.history and self.history[-1][0] == text and self.browseIndex is None:
			self.history[-1] = (text, info or self.history[-1][1], caret)
		else:
			self.history.append((text, info, caret))
		self.browseIndex = None
		self.pageIndex = 0
		self._manualPage = False

	# ---- 編輯區：顯示游標那一行 ----
	def _editFocus(self):
		"""目前在編輯區（不是瀏覽模式、不是密碼欄、不在讀出全部）就傳回編輯區物件，不然 None。
		輸入法組字時焦點是 InputComposition，用它的 parent（文件本身）。"""
		try:
			import api

			if api.isTypingProtected():
				return None
			try:
				from speech.sayAll import SayAllHandler

				if SayAllHandler.isRunning():
					return None  # 讀出全部照原本逐段跟著
			except Exception:
				pass
			focus = api.getFocusObject()
			try:
				from NVDAObjects.inputComposition import InputComposition

				if isinstance(focus, InputComposition):
					focus = focus.parent
			except Exception:
				pass
			ti = focus.treeInterceptor
			if ti is not None and not getattr(ti, "passThrough", True):
				return None
			# Word 文件的角色是「文件」、沒有「可編輯」狀態，所以也看 NVDA 的 EditableText 類別
			try:
				from editableText import EditableText

				if isinstance(focus, EditableText):
					return focus
			except Exception:
				pass
			if controlTypes.State.EDITABLE in focus.states or focus.role == controlTypes.Role.EDITABLETEXT:
				return focus
		except Exception:
			pass
		return None

	def _editLineMode(self):
		return self._editFocus() is not None

	def _isFocusSpeech(self, info):
		"""有角色（「編輯區」「按鈕」…）的是換焦點時念的，照原本顯示（看得到欄位名稱）。"""
		return bool(info) and any(w in self._roleWords for w in info.split())

	def event_gainFocus(self, obj, nextHandler):
		self._mouseAt = 0
		if _isCandidate(obj):
			# 選字：NVDA 念的字詞解釋不收，改顯示文件那一行＋這一頁的候選字
			self._suppress += 1
			try:
				nextHandler()
			finally:
				self._suppress -= 1
			try:
				self._showCandidates(obj)
			except Exception:
				log.debugWarning("largePrint: 顯示候選字失敗", exc_info=True)
			return
		wasCandidate = self._candEntry
		self._focusAt = time.time()
		if not wasCandidate:
			self._lastLine = None
			nextHandler()
		else:
			# 選好字回到文件時 NVDA 可能再念一次文件名稱，不收
			self._suppress += 1
			try:
				nextHandler()
			finally:
				self._suppress -= 1
		if wasCandidate and self._editLineMode():
			# 選好字回到文件：顯示送出後的那一行
			self._scheduleCaretLine()

	def event_foreground(self, obj, nextHandler):
		# 選字框出現時 NVDA 會念輸入法視窗的名稱（「Windows 輸入體驗」），不收
		if _isCandidate(obj):
			self._suppress += 1
			try:
				nextHandler()
			finally:
				self._suppress -= 1
			return
		nextHandler()

	def _showCandidates(self, obj):
		mode = conf()["candidateDisplay"]
		info = ""
		sel = None
		cands = None
		if mode == "words":
			second = obj.name or ""
			if obj.description:
				second += ", " + obj.description
			sel = None
		else:
			# 這一頁看得到的候選字：1家　2加　3佳…（照 NVDA 的 visibleCandidateItemsText 走法）
			before, after = [], []
			o = obj.previous
			while _isCandidate(o) and isinstance(o.candidateNumber, int) and controlTypes.State.INVISIBLE not in o.states:
				before.append(o)
				o = o.previous
			o = obj.next
			while _isCandidate(o) and isinstance(o.candidateNumber, int) and controlTypes.State.INVISIBLE not in o.states:
				after.append(o)
				o = o.next
			items = list(reversed(before)) + [obj] + after
			parts = []
			pos = 0
			for i, it in enumerate(items):
				label = f"{it.candidateNumber}{it.basicText}" if isinstance(it.candidateNumber, int) else it.basicText
				if it is obj:
					sel = (pos, pos + len(label))
					selIndex = i
				parts.append(label)
				pos += len(label) + 1
			second = "\u3000".join(parts)
			cands = (parts, selIndex)
			# 選到的字的第一個相關詞（例如「加油的加」）放狀態列，分辨同音字
			info = self._firstDescription(obj.basicText)
		# 上面一行：文件那一行（組字畫底線）；下面一行：候選字
		first, caretValue = self._editLine if self._editLine else ("", None)
		if first.strip() or caretValue is not None:
			text = first + "\n" + second
			offset = len(first) + 1
		else:
			text, offset = second, 0
			caretValue = None
		if isinstance(caretValue, tuple):
			c, cs, ce = caretValue[:3]
		elif caretValue is not None:
			c, cs, ce = caretValue, 0, 0
		else:
			c, cs, ce = len(text), 0, 0
		selSpan = (sel[0] + offset, sel[1] + offset) if sel else None
		# 候選字一行放不下時，由排版只取選到的字附近放得下的那幾個（跟著捲動，文件那一行一直留著）
		value = (c, cs, ce, selSpan, (cands[0], cands[1], offset) if cands else None)
		if self._candEntry or (self._lastLine is not None and self.history and self.browseIndex is None):
			self.history[-1] = (text, info, value)
		elif self.history and self.browseIndex is None and self._editLine and self.history[-1][0] == first:
			self.history[-1] = (text, info, value)
		else:
			self.history.append((text, info, value))
		self._candEntry = True
		self.browseIndex = None
		self.pageIndex = 0
		self._jumpToCaret = False
		self._refresh()

	@staticmethod
	def _firstDescription(candidate):
		if not candidate or len(candidate) != 1:
			return ""
		try:
			import characterProcessing

			descs = characterProcessing.getCharacterDescription(speech.getCurrentLanguage(), candidate) or []
		except Exception:
			return ""
		if not descs:
			return ""
		d = descs[0]
		if d.startswith("(") and d.endswith(")"):
			d = d[1:-1]
		return d

	def _scheduleCaretLine(self, info="", fallback=""):
		"""等程式把字放進去、游標移好再讀那一行；連續的只讀最後一次。"""
		if info:
			self._pendingInfo = info
		if fallback:
			self._pendingFallback = fallback
		try:
			if self._lineTimer:
				self._lineTimer.Stop()
			self._lineTimer = wx.CallLater(80, self._showCaretLine)
		except Exception:
			log.debugWarning("largePrint: 排游標行失敗", exc_info=True)

	def event_mouseMove(self, obj, nextHandler, x, y):
		# 跟隨滑鼠朗讀開著才有這個事件；這時念的是滑鼠指到的東西
		self._inMouse = True
		try:
			nextHandler()
		finally:
			self._inMouse = False
		self._mouseX, self._mouseY = x, y
		self._mouseAt = time.time()
		# 滑鼠移進大字視窗：馬上換邊，不要擋住滑鼠指的地方
		frame = self.frame
		if not (self.shown and frame and frame.IsShown()) or conf()["position"] not in ("auto", "follow"):
			return
		r = frame.GetRect()
		if not r.Contains(wx.Point(x, y)):
			return
		geo = frame.geo or displayGeometry()
		if frame.atTop == (y > geo.y + geo.height // 2) and frame._lastY in (geo.y, geo.y + geo.height - r.height):
			return  # 已經在另一半了（視窗很高時兩邊都會擋到），不用每動一下就重排
		frame.update()

	def _recentMouse(self):
		"""最近在用滑鼠（剛移動過、之後沒有換焦點或移動游標）就傳回滑鼠的 (x, y)，不然 None。"""
		if self._mouseY is not None and time.time() - self._mouseAt < MOUSE_RECENT:
			return self._mouseX, self._mouseY
		return None

	def event_typedCharacter(self, obj, nextHandler, ch):
		self._mouseAt = 0
		nextHandler()
		if self._editLineMode():
			self._scheduleCaretLine()

	def event_caret(self, obj, nextHandler):
		# 打字、輸入法送字、方向鍵都會移動游標（打字回音、游標朗讀關掉時也跟著）
		self._mouseAt = 0
		nextHandler()
		# 剛換焦點時的游標事件不算，保留 NVDA 念的欄位名稱
		if time.time() - self._focusAt > 0.5 and self._editLineMode():
			self._scheduleCaretLine()

	def _showCaretLine(self):
		self._lineTimer = None
		info, fallback = self._pendingInfo, self._pendingFallback
		self._pendingInfo = self._pendingFallback = ""
		obj = self._editFocus()
		if obj is None:
			if fallback:
				self._addText(fallback, info)
				self._refresh()
			return
		try:
			import textInfos

			caret = obj.makeTextInfo(textInfos.POSITION_CARET)
			line = caret.copy()
			line.expand(textInfos.UNIT_LINE)
			text = line.text.rstrip("\r\n")
			before = line.copy()
			before.setEndPoint(caret, "endToStart")
			offset = len(before.text)
		except Exception:
			log.debugWarning("largePrint: 讀游標那一行失敗", exc_info=True)
			if fallback:
				self._addText(fallback, info)
				self._refresh()
			return
		# 輸入法組字中的注音、字（跟點字一樣）放進大字：
		# Word 這類會把組字放進文件裡的，標出那一段；組字在另外小視窗的，插在游標的位置
		caretValue = offset
		try:
			import api
			from NVDAObjects.inputComposition import InputComposition

			comp = api.getFocusObject()
			if isinstance(comp, InputComposition):
				s = comp.readingString if comp.isReading else comp.compositionString
				s = s.strip("\u3000")
				if s:
					lo = max(0, offset - len(s))
					k = text.find(s, lo, offset + len(s))
					if k >= 0:
						start = k
					else:
						text = text[:offset] + s + text[offset:]
						start = offset
					sel = comp.readingSelectionOffsets if comp.isReading else comp.compositionSelectionOffsets
					pos = sel[0] if 0 < sel[0] <= len(s) else len(s)
					caretValue = (start + pos, start, start + len(s))
		except Exception:
			log.debugWarning("largePrint: 讀組字失敗", exc_info=True)
		self._editLine = (text, caretValue)
		if not text.strip():
			# 空白行（例如剛按 Enter）：大字顯示空的一行和游標，NVDA 念的「空白」放狀態列
			info = f"{info} {fallback}".strip() if fallback else (info or _("blank line"))
		# 同一行（打字、左右移動）只更新最新一句，不灌滿回顧；換行才算新的一句
		sameLine = False
		if self._lastLine is not None and self.history and self.browseIndex is None:
			try:
				sameLine = line.compareEndPoints(self._lastLine, "startToStart") == 0
			except Exception:
				sameLine = False
		if sameLine or (self._candEntry and self.history and self.browseIndex is None):
			self.history[-1] = (text, info, caretValue)
		else:
			self.history.append((text, info, caretValue))
		self._lastLine = line
		self._candEntry = False
		self.browseIndex = None
		self.pageIndex = 0
		self._jumpToCaret = True
		self._refresh()

	def currentView(self):
		"""(內容, 句數, 角色狀態位置資訊, 游標位置)"""
		if not self.history:
			return "", "", "", None
		if self.browseIndex is None:
			text, info, caret = self.history[-1]
			return text, "", info, caret
		text, info, caret = self.history[self.browseIndex]
		return text, _("item {index}/{count}").format(index=self.browseIndex + 1, count=len(self.history)), info, caret

	def _refresh(self):
		if self.frame and self.shown:
			self.frame.update()

	def _message(self, text):
		"""自己的提示（ui.message 已經不收進大字）。"""
		ui.message(text)

	# ---- NVDA 放大鏡 ----
	# NVDA 2026.3 的放大鏡只有內部模組 _magnifier（改了不另行通知）。
	# 以後若有公開的 magnifier 就先用它；用之前確認 isActive／stop／start 都在。
	@staticmethod
	def _magnifierModule():
		for name in ("magnifier", "_magnifier"):
			try:
				mod = __import__(name)
			except ImportError:
				continue
			if all(callable(getattr(mod, f, None)) for f in ("isActive", "stop", "start")):
				return mod
		return None

	def _magnifierUnsupported(self):
		"""這個 NVDA 版本沒辦法自動暫停放大鏡：每次啟動 NVDA 只提示一次。"""
		log.debugWarning("largePrint: 找不到可以暫停的 NVDA 放大鏡介面")
		if self._magWarned:
			return
		self._magWarned = True
		# Translators: spoken once when this NVDA version's magnifier cannot be paused automatically
		self._message(_(
			"Large Print cannot pause NVDA's magnifier in this NVDA version. "
			"Turn the magnifier off yourself, or turn off this option in the Large Print settings."
		))

	def _pauseMagnifier(self):
		if self._magWasOn or not conf()["pauseMagnifier"]:
			return
		mod = self._magnifierModule()
		if mod is None:
			self._magnifierUnsupported()
			return
		try:
			if mod.isActive():
				# persist=False：只是暫停，不改 NVDA 設定（NVDA 當掉也不會讓放大鏡從此關著）
				mod.stop(persist=False)
				self._magWasOn = True
		except TypeError:
			# 沒有 persist 參數就不用 stop()，免得改到使用者的設定
			self._magnifierUnsupported()
		except Exception:
			log.debugWarning("largePrint: 暫停放大鏡失敗", exc_info=True)

	def _resumeMagnifier(self):
		if not self._magWasOn:
			return
		self._magWasOn = False
		mod = self._magnifierModule()
		if mod is None:
			return
		try:
			mod.start()
		except Exception:
			log.debugWarning("largePrint: 恢復放大鏡失敗", exc_info=True)

	def _applyMagnifierSetting(self):
		"""設定裡改了「暫停放大鏡」，大字開著時立刻照新設定。"""
		if not self.shown:
			return
		if conf()["pauseMagnifier"]:
			self._pauseMagnifier()
		else:
			self._resumeMagnifier()

	# ---- 開關 ----
	def _show(self):
		self._pauseMagnifier()
		if not self.frame:
			self.frame = BigTextFrame(self)
		self.browseIndex = None
		self.pageIndex = 0
		self.shown = True
		self.frame.update()
		for g, s in self._shownGestures.items():
			self.bindGesture(g, s)

	def _hide(self):
		self.shown = False
		if self.frame:
			self.frame.Hide()
		for g in self._shownGestures:
			try:
				self.removeGestureBinding(g)
			except LookupError:
				pass
		self._resumeMagnifier()

	# Translators: input gesture description
	@script(description=_("Shows or hides Large Print"), gesture="kb:NVDA+shift+z")
	def script_toggle(self, gesture):
		if self.shown:
			self._hide()
			self._message(_("Large Print off"))
		else:
			self._show()
			self._message(_("Large Print on"))

	@script(description=_("Checks for Large Print updates"))
	def script_checkUpdate(self, gesture):
		checkForUpdate(silent=False)

	@script(description=_("Makes the large print text bigger"))
	def script_fontBigger(self, gesture):
		self._resize(1.15)

	@script(description=_("Makes the large print text smaller"))
	def script_fontSmaller(self, gesture):
		self._resize(1 / 1.15)

	def _resize(self, factor):
		size = int(round(conf()["fontSize"] * factor))
		size = min(800, max(16, size))
		conf()["fontSize"] = size
		self.pageIndex = 0
		self._refresh()

	@script(description=_("Large Print: previous page, or the previous item on the first page"))
	def script_previous(self, gesture):
		if not self.history:
			return
		if self.pageIndex > 0:
			self.pageIndex -= 1
			self._turned()
			return
		cur = len(self.history) - 1 if self.browseIndex is None else self.browseIndex
		if cur == 0:
			tones.beep(220, 60)
			return
		self.browseIndex = cur - 1
		self.pageIndex = -1
		self._turned()

	@script(description=_("Large Print: next page, or the next item on the last page"))
	def script_next(self, gesture):
		if not self.history:
			return
		pageCount = self.frame.pageCount if self.frame else 1
		if self.pageIndex < pageCount - 1:
			self.pageIndex += 1
			self._turned()
			return
		if self.browseIndex is None:
			# 已經是最新一句：語音跟著大字時，讓 NVDA 往下讀文件的下一行
			if not (conf()["speakOnPage"] and self._readNextLine()):
				tones.beep(220, 60)
			return
		self.browseIndex += 1
		if self.browseIndex >= len(self.history) - 1:
			self.browseIndex = None
		self.pageIndex = 0
		self._turned()

	def _readNextLine(self):
		"""在文件裡（瀏覽模式、編輯區）把游標移到下一行並念出來，大字跟著更新。
		不模擬下方向鍵：使用者還按著 Shift，編輯區會變成選取文字。"""
		try:
			import api
			import cursorManager
			import textInfos

			focus = api.getFocusObject()
			ti = focus.treeInterceptor
			inDoc = (
				(ti is not None and not getattr(ti, "passThrough", True))
				or controlTypes.State.EDITABLE in focus.states
				or focus.role in (controlTypes.Role.DOCUMENT, controlTypes.Role.EDITABLETEXT)
			)
			if not inDoc:
				return False
			obj = api.getCaretObject()
			info = obj.makeTextInfo(textInfos.POSITION_CARET)
			info.collapse()
			if not info.move(textInfos.UNIT_LINE, 1):
				tones.beep(220, 60)  # 已經是最後一行
				return True
			# UIA（Word、新版記事本）的 move 會把範圍撐成一整行，要收合，不然 updateCaret 會選取整行
			info.collapse()
			if isinstance(obj, cursorManager.CursorManager):
				obj.selection = info
			else:
				info.updateCaret()
			line = info.copy()
			line.expand(textInfos.UNIT_LINE)
			speech.cancelSpeech()
			speech.speakTextInfo(line, unit=textInfos.UNIT_LINE, reason=controlTypes.OutputReason.CARET)
			return True
		except Exception:
			log.debugWarning("largePrint: 往下讀失敗", exc_info=True)
			return False

	def _turned(self):
		"""翻頁或換句之後：重畫；設定開著時語音改念這一頁。"""
		self._manualPage = True
		self._refresh()
		if not conf()["speakOnPage"] or not self.frame:
			return
		text = ""
		for line in self.frame.pageLines:
			# 英文在行尾斷開的地方補回空格
			if text and text[-1].isascii() and text[-1].isalnum() and line[:1].isascii() and line[:1].isalnum():
				text += " "
			text += line
		if not text:
			return
		self._suppress += 1
		try:
			speech.cancelSpeech()
			speech.speakText(text)
		finally:
			self._suppress -= 1
