# 大字顯示 Large Print
# 把 NVDA 要報讀的句子用大字重新畫出來，放大很多倍也清楚。
# 取句子：包住 speech.extensions.filter_speechSequence.apply，在所有 filter 之前抄下原文
#   （WorldVoice 在 filter 裡就套語音字典，pre_speech 拿到的已經是 DictSwitcher 換過的字，例如記號→記浩），
#   再在 pre_speech（語音模式判斷之前，語音關掉也有）時收進來。
# 全螢幕放大鏡會把這個視窗一起放大（又糊），所以開大字時暫停 NVDA 放大鏡，關掉再恢復。
# 只顯示焦點與內容的文字：ui.message 的提示不收；角色、狀態、位置資訊（getPropertiesSpeech 一項一個字串）
#   從內容分出來，預設放在狀態列（設定可改成不顯示、跟內容一起）。
# 大字開著時，翻頁、字大小的按鍵不停語音（包住 KeyboardInputGesture.speechEffectWhenExecuted）。

import bisect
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

from .core import frame as coreFrame
from .core import zhuyin
from . import mathpic
from .core.frame import DEFAULT_FACE, BigTextFrame, displayGeometry
from .core.settingsui import DisplaySettings
from .core.mathtext import MathLine, MathText, insert as insertText, make as makeMath, spansOf
from .core.text import PAGE_CUT_RE

# 附加元件在執行的記號：大字顯示獨立版（app）看到它，會問要不要把自己關掉（不要兩個大字視窗）。
# 名稱要跟 app/largeprint_app.py 的 ADDON_MUTEX 一樣
ADDON_MUTEX = r"Local\LargePrintNVDAAddon"

addonHandler.initTranslation()


def _nvda(s):
	"""NVDA 自己的翻譯（initTranslation 之後 _ 是附加元件的翻譯）。"""
	return builtins._(s)


# Translators: name of the add-on (settings category, input gestures category, window title)
CATEGORY = _("Large Print")

# 滑鼠移動後幾秒內，大字視窗照滑鼠的位置避開（之後換焦點、移動游標就回到照焦點）
MOUSE_RECENT = 3.0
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


_plugin = None


def conf():
	return config.conf["largePrint"]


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


class Content(str):
	"""文件裡的字。跟 NVDA 自己的提示（「數學」「頁」「表格」）長得一樣時，大字才知道要留著。"""


class _ContentMarker:
	"""包住 speech.getTextInfoSpeech：它從 getTextWithFields 拿到的字都換成 Content。"""

	def __init__(self):
		from speech import speech as inner

		self._modules = [m for m in (inner, speech) if hasattr(m, "getTextInfoSpeech")]
		orig = self._orig = inner.getTextInfoSpeech
		self.active = True

		def getTextInfoSpeech(info, *args, **kwargs):
			if self.active:
				try:
					get = info.getTextWithFields

					def marked(*a, **k):
						return [Content(x) if type(x) is str else x for x in get(*a, **k)]

					info.getTextWithFields = marked
				except Exception:
					log.debugWarning("largePrint: cannot mark document text", exc_info=True)
			try:
				yield from orig(info, *args, **kwargs)
			finally:
				info.__dict__.pop("getTextWithFields", None)

		self._wrapper = getTextInfoSpeech
		for m in self._modules:
			m.getTextInfoSpeech = getTextInfoSpeech

	def close(self):
		self.active = False
		for m in self._modules:
			if m.getTextInfoSpeech is self._wrapper:
				m.getTextInfoSpeech = self._orig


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


class BigTextSettingsPanel(SettingsPanel):
	title = CATEGORY

	def makeSettings(self, settingsSizer):
		h = guiHelper.BoxSizerHelper(self, sizer=settingsSizer)
		c = conf()
		# 大字外觀（位置～不透明度）跟獨立 app 共用
		self.disp = DisplaySettings(self, h, c, _, nvdaControls.SelectOnFocusSpinCtrl)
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

	def isValid(self):
		return self.disp.isValid(
			lambda msg: gui.messageBox(msg, CATEGORY, wx.YES_NO | wx.NO_DEFAULT | wx.ICON_WARNING, self) == wx.YES
		)

	def onSave(self):
		c = conf()
		self.disp.save(c)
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
		# 筆電的 PageUp／PageDown 要按 Fn：多一組 [ ]（NVDA+Shift+[ ] 是 NVDA 筆電配置的物件瀏覽，不能用）
		"kb:NVDA+alt+[": "previous",
		"kb:NVDA+alt+]": "next",
	}

	def __init__(self):
		global _plugin
		super().__init__()
		_plugin = self
		# 大字視窗（core）從這裡拿設定、焦點位置、翻譯，記錄寫進 nvda.log
		coreFrame.setHost(self)
		coreFrame.log = log
		try:
			ctypes.windll.kernel32.CreateMutexW.restype = ctypes.c_void_p
			self._mutex = ctypes.windll.kernel32.CreateMutexW(None, False, ADDON_MUTEX)
		except Exception:
			self._mutex = None
		self.history = collections.deque(maxlen=200)
		self.browseIndex = None  # None＝跟著最新的句子
		self.pageIndex = 0  # -1＝最後一頁
		self.frame = None
		self.shown = False
		self.locked = False  # NVDA+Shift+L：大字停在這一則，之後念的、打的字都不換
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

		self.maths = mathpic.MathPictures(self._mathDrawn)
		try:
			self._marker = _ContentMarker()
		except Exception:
			self._marker = None
			log.debugWarning("largePrint: cannot mark document text", exc_info=True)
		# 在所有 filter（含 WorldVoice 套語音字典）之前抄下原文
		# _prevApply：替換前物件上自己的 apply（別的附加元件先換過的話是它的；沒有是 None）
		self._prevApply = filter_speechSequence.__dict__.get("apply")
		self._origApply = filter_speechSequence.apply

		def apply(value, **kwargs):
			if not self._active:
				return self._origApply(value, **kwargs)
			self.maths.watch()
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
		if self._mutex:
			ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(self._mutex))
			self._mutex = None
		pre_speech.unregister(self.onPreSpeech)
		self.maths.close()
		if self._marker:
			self._marker.close()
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
		maths = []  # 每個 parts 是哪個數學式的念法，不是數學式是 None
		start = 0
		# 內容的字串：(序列第幾項, 屬於第幾段, 在這段內容裡從第幾個字開始, 前面去掉幾個空白)
		contentItems = []

		def flush():
			if parts or (infos and mode == "status"):
				segments.append((start, mathpic.join(parts, maths), " ".join(infos)))

		for i, item in enumerate(seq):
			if isinstance(item, CallbackCommand):
				flush()
				parts, infos, maths = [], [], []
				start = i + 1
			elif isinstance(item, str):
				s = item.strip()
				if not s:
					continue
				math = getattr(item, "math", None)
				if math is None and getattr(item, "spans", None):
					math = mathpic.Scripts(item, s)
				if math is None and mode != "inline" and not isinstance(item, Content) and (s in self._noiseWords or self._noiseRe.match(s)):
					infos.append(s)
				else:
					off = sum(len(p) for p in parts) + len(parts)  # 段內容是 " ".join(parts)
					contentItems.append((i, len(segments), off, len(item) - len(item.lstrip())))
					parts.append(s)
					maths.append(math)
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
		loc = frame.locate(offset)
		if not loc:
			return
		page = frame.pageOf(loc[0])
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
		if self.locked:
			return  # 鎖住：大字停在鎖住的那一則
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

	def event_UIA_elementSelected(self, obj, nextHandler):
		# Windows 11 新版輸入法：候選字剛打開時沒有焦點事件，NVDA 用選取事件念第一個候選字
		if not _isCandidate(obj):
			nextHandler()
			return
		self._suppress += 1
		try:
			nextHandler()
		finally:
			self._suppress -= 1
		try:
			self._showCandidates(obj)
		except Exception:
			log.debugWarning("largePrint: 顯示候選字失敗", exc_info=True)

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
		if self.locked:
			return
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

	# ---- 給大字視窗（core.frame）用 ----
	def conf(self):
		return conf()

	def composing(self):
		return _composing()

	def focusSpan(self):
		return focusSpan()

	def focusPoint(self):
		return focusPoint()

	def gettext(self, s):
		return _(s)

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

	@staticmethod
	def _mathAsSpoken(line, text, offset):
		"""那一行有算式（Word 的方程式等）時，算式換成 NVDA 語音念的念法（2 分之 1），跟語音一致。
		Word（UIA）那一行的文字裡，算式是 Word 自己的念法（1 2 分之），欄位裡算式是空的，
		所以照欄位重組：算式以外的字照欄位，算式放 NVDA 的念法。
		游標在第一個算式前照原位，在最後一個算式後照它後面還有幾個字對回去，其他（落在算式裡）放在算式念法的後面。沒有算式照原樣傳回。"""
		import textInfos
		import controlTypes

		def isMath(f):
			return (
				isinstance(f, textInfos.FieldCommand)
				and f.command == "controlStart"
				and f.field.get("role") == controlTypes.Role.MATH
			)

		fields = line.getTextWithFields()
		if not any(isMath(f) for f in fields):
			return text, offset
		import mathPres

		init = getattr(mathPres, "ensureInit", None)
		if init:
			init()
		provider = getattr(mathPres, "speechProvider", None)
		if not provider:
			return text, offset
		out = []  # (字, 是不是算式)
		mathMls = []
		depth = 0  # 在算式裡第幾層（算式裡的字略過）
		for f in fields:
			if isinstance(f, str):
				if not depth and f:
					if out and out[-1][1] and not f[0].isspace():
						out[-1] = (out[-1][0] + " ", True)  # 算式念法跟後面的字隔一格
					out.append((f, False))
				continue
			if isMath(f):
				if depth == 0:
					spoken = ""
					try:
						mathMl = line.getMathMl(f.field)
						seq = provider.getSpeechForMathMl(mathMl)
						spoken = " ".join(s.strip() for s in seq if isinstance(s, str) and s.strip())
					except Exception:
						log.debugWarning("largePrint: 讀算式念法失敗", exc_info=True)
					if spoken:  # 空的方程式（沒有內容的殼）、讀不到的：只略過這一個
						mathMls.append(mathMl)
						if out and out[-1][0] and not out[-1][0][-1].isspace():
							out.append((" ", False))
						out.append((spoken, True))
				depth += 1
			elif isinstance(f, textInfos.FieldCommand) and f.command == "controlEnd" and depth:
				depth -= 1
		if not mathMls:
			return text, offset
		# 去掉行尾換行，算出每塊在新字串的位置
		while out and not out[-1][1] and out[-1][0].endswith(("\r", "\n")):
			s = out[-1][0].rstrip("\r\n")
			out[-1] = (s, False)
			if s:
				break
			out.pop()
		newText = "".join(s for s, _m in out)
		# 游標：照後面剩幾個字（算式以外的字跟原文一樣）對回去
		after = len(text) - offset
		tail = 0  # 最後一個算式後面有幾個字
		mathEnd = len(newText)
		pos = len(newText)
		for s, m in reversed(out):
			if m:
				mathEnd = pos
				break
			tail += len(s)
			pos -= len(s)
		head = 0  # 第一個算式前面有幾個字
		for s, m in out:
			if m:
				break
			head += len(s)
		if offset < head or (offset == head and after > tail):
			newOffset = offset
		elif after <= tail:
			newOffset = len(newText) - after
		else:
			newOffset = mathEnd
		newText = newText.rstrip()
		newOffset = max(0, min(newOffset, len(newText)))
		spans, at, found = [], 0, iter(mathMls)
		for s, m in out:
			if m:
				spans.append((at, at + len(s.rstrip()), next(found)))
			at += len(s)
		return makeMath(newText, spans), newOffset  # 算式的位置也記著：大字畫成圖

	@staticmethod
	def _scriptsAsSpoken(line, text, offset):
		"""那一行有用上標、下標格式打的字（x²）：換成念法、記著原本的樣子，大字照排版畫。nemethWord 提供。"""
		get = getattr(line, "withScripts", None)
		got = get(str(text), spansOf(text)) if get and text.strip() else None
		if not got:
			return text, offset
		new, spans, where = got
		at = bisect.bisect_left(where, offset)
		if at < len(where) and where[at] != offset and at:
			at = bisect.bisect_left(where, where[at - 1])  # 單位、化學式中間的字
		return makeMath(new, spans), at

	def _showCaretLine(self):
		self._lineTimer = None
		if self.locked:
			self._pendingInfo = self._pendingFallback = ""
			return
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
			try:
				text, offset = self._mathAsSpoken(line, text, offset)
			except Exception:
				log.debugWarning("largePrint: 算式換成念法失敗", exc_info=True)
			try:
				text, offset = self._scriptsAsSpoken(line, text, offset)
			except Exception:
				log.debugWarning("largePrint: 上標、下標換成念法失敗", exc_info=True)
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
						text = insertText(text, offset, s)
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
		locked = _("Locked") if self.locked else ""
		if self.browseIndex is None:
			text, info, caret = self.history[-1]
			return text, locked, info, caret
		text, info, caret = self.history[self.browseIndex]
		label = _("item {index}/{count}").format(index=self.browseIndex + 1, count=len(self.history))
		return text, "\u3000".join(s for s in (locked, label) if s), info, caret

	# ---- 數學式的圖（core.frame 叫的）----
	def mathPicture(self, text, px, colour, maxW, maxH):
		return self.maths.picture(text, px, colour, maxW, maxH, bool(conf()["bold"]))

	def mathPictures(self, maths, px, colour, maxW, maxH):
		return self.maths.pictures(maths, px, colour, maxW, maxH, bool(conf()["bold"]))

	def mathWaiting(self):
		pass  # 畫好會再叫 _mathDrawn

	def _mathDrawn(self):
		if self.shown and self.history and isinstance(self.currentView()[0], (MathText, MathLine)):
			self._refresh()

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
			self.frame = BigTextFrame(self, CATEGORY)
		self.browseIndex = None
		self.pageIndex = 0
		self.shown = True
		self.frame.update()
		for g, s in self._shownGestures.items():
			self.bindGesture(g, s)

	def _hide(self):
		self.shown = False
		self.locked = False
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

	@script(
		# Translators: input gesture description
		description=_("Large Print: lock the large print on what it shows now, or unlock it"),
		gesture="kb:NVDA+shift+l")
	def script_lock(self, gesture):
		if self.locked:
			self.locked = False
			self._refresh()
			self._message(_("Unlocked"))
			return
		if not self.shown or not self.history:
			tones.beep(220, 60)
			return
		self.locked = True
		self._refresh()
		self._message(_("Locked"))

	@script(
		# Translators: input gesture description
		description=_("Large Print: show or hide Zhuyin beside Chinese characters"),
		gesture="kb:NVDA+shift+k")
	def script_zhuyin(self, gesture):
		c = conf()
		c["zhuyin"] = not c["zhuyin"]
		if c["zhuyin"]:
			zhuyin.preload()
		self.pageIndex = 0
		self._refresh()
		self._message(_("Zhuyin on") if c["zhuyin"] else _("Zhuyin off"))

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
		if self.locked:
			tones.beep(220, 60)  # 鎖住：不換到前一則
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
		if self.locked:
			tones.beep(220, 60)  # 鎖住：不換到下一則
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
		text = self.frame.pageText()
		if not text.strip():
			return
		self._suppress += 1
		try:
			speech.cancelSpeech()
			speech.speakText(text)
		finally:
			self._suppress -= 1
