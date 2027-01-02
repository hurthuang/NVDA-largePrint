# 設定對話框。大字外觀那一段跟 NVDA 附加元件的設定頁共用（core.settingsui），後面是獨立版自己的設定。

import wx
import wx.lib.scrolledpanel

from core.colours import colourHex, parseColour
from core.settingsui import DisplaySettings, pickColour

import ctypes

import autostart
import hotkeys
import voice
from mathspeech import CAPITALS
from version import VERSION

HIGHLIGHT_COLOURS = [
	("text", "跟大字的字色一樣"),
	("#FFFF00", "黃色"),
	("#FF00FF", "洋紅色"),
	("#FF0000", "紅色"),
	("#00FF00", "綠色"),
	("#0080FF", "藍色"),
	("#FF8000", "橘色"),
]
MAGNIFY_SCALES = [2, 3, 4, 5, 6, 8, 10, 12]
HIGHLIGHT_WIDTHS =[("thin", "細"), ("medium", "中"), ("thick", "粗"), ("heavy", "很粗")]
DWELLS = [50, 100, 150, 200, 300, 500, 800, 1000, 1500, 2000, 3000]  # 毫秒
READ_DELAYS = [300, 500, 800, 1000, 1500, 2000]
HIDES = [0, 100, 300, 500, 1000, 2000, 3000, 5000, 10000]
DIM_LEVELS = [(0, "不調暗")] + [(p, f"暗 {p}%") for p in (5, 10, 15, 20, 25, 30, 40, 50)]


class LabeledSizer:
	"""跟 NVDA 的 guiHelper.BoxSizerHelper 一樣的 addLabeledControl／addItem（標籤在控制項前面，螢幕報讀念得到）。"""

	def __init__(self, parent, sizer):
		self.parent, self.sizer = parent, sizer

	def addLabeledControl(self, label, cls, **kw):
		row = wx.BoxSizer(wx.HORIZONTAL)
		row.Add(wx.StaticText(self.parent, label=label), 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 8)
		ctrl = cls(self.parent, **kw)
		row.Add(ctrl, 0, wx.ALIGN_CENTER_VERTICAL)
		self.sizer.Add(row, 0, wx.ALL, 4)
		return ctrl

	def addItem(self, ctrl):
		self.sizer.Add(ctrl, 0, wx.ALL, 4)
		return ctrl

	def group(self, title):
		"""有框的一段。用群組方塊而不是一行字：按 Tab 進到這一段時，螢幕報讀會先念這一段的名稱。"""
		s = wx.StaticBoxSizer(wx.VERTICAL, self.parent, title)
		box = s.GetStaticBox()
		box.SetOwnFont(box.GetFont().Bold().Larger())  # Own：裡面的控制項不要跟著變粗
		self.sizer.Add(s, 0, wx.EXPAND | wx.ALL, 6)
		return LabeledSizer(box, s)

	def buttons(self, items):
		"""一排按鈕 [(文字, 按下去做什麼)]，回傳按鈕。"""
		row = wx.BoxSizer(wx.HORIZONTAL)
		out = []
		for label, fn in items:
			b = wx.Button(self.parent, label=label)
			b.Bind(wx.EVT_BUTTON, fn)
			row.Add(b, 0, wx.RIGHT, 8)
			out.append(b)
		self.sizer.Add(row, 0, wx.ALL, 4)
		return out


def msChoices(values, cur, zero=None):
	"""用「秒」選的選單：(毫秒的清單, 文字的清單)。原本設的數字不在裡面時加進去，不會被改掉。"""
	keys = sorted(set(values) | {cur})
	return keys, [zero if zero and k == 0 else f"{k / 1000:g} 秒" for k in keys]


class KeyCaptureDialog(wx.Dialog):
	"""按下新的快速鍵（規則見 hotkeys.usable）；Esc 取消。"""

	def __init__(self, parent, label):
		super().__init__(parent, title=f"{label}：按下新的快速鍵")
		self.result = None
		sizer = wx.BoxSizer(wx.VERTICAL)
		self.msg = wx.StaticText(self, label=(
			f"請按下「{label}」要用的按鍵組合，例如 Ctrl+Alt+]。\n"
			"要同時按住兩個修飾鍵（Ctrl、Alt、Shift、Win，其中要有 Ctrl、Alt 或 Win）。按 Esc 取消。"))
		sizer.Add(self.msg, 0, wx.ALL, 12)
		# 一個可以拿到焦點、念得出說明的地方接按鍵（螢幕報讀會念它的名稱）
		self.box = wx.TextCtrl(self, style=wx.TE_READONLY, name="按下新的快速鍵")
		self.box.SetValue("（還沒按）")
		sizer.Add(self.box, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 12)
		btns = wx.StdDialogButtonSizer()
		cancel = wx.Button(self, wx.ID_CANCEL, "取消")
		btns.AddButton(cancel)
		btns.Realize()
		sizer.Add(btns, 0, wx.ALL | wx.ALIGN_RIGHT, 8)
		self.SetSizerAndFit(sizer)
		self.CentreOnParent()
		self.Bind(wx.EVT_CHAR_HOOK, self._onKey)
		self.box.SetFocus()

	def _onKey(self, evt):
		vk = evt.GetRawKeyCode()
		win = any(ctypes.windll.user32.GetKeyState(k) & 0x8000 for k in (0x5B, 0x5C))
		mods = ((hotkeys.MOD_CONTROL if evt.ControlDown() else 0) | (hotkeys.MOD_ALT if evt.AltDown() else 0)
			| (hotkeys.MOD_SHIFT if evt.ShiftDown() else 0) | (hotkeys.MOD_WIN if win else 0))
		if vk in hotkeys.MODIFIER_VKS:
			return  # 只按了 Ctrl、Alt：等後面的鍵
		if not hotkeys.usable(mods):
			if vk == 0x1B:  # Esc
				self.EndModal(wx.ID_CANCEL)
				return
			if vk == 0x09:  # Tab：照常移到「取消」
				evt.Skip()
				return
			self.box.SetValue("要同時按住兩個修飾鍵，例如 Ctrl+Alt，請再按一次")
			return
		key = hotkeys.fmt(mods, vk)
		if key is None:
			self.box.SetValue("這個鍵不能用，請換一個")
			return
		self.result = key
		self.EndModal(wx.ID_OK)


class AddonFoundDialog(wx.Dialog):
	"""NVDA 的大字顯示附加元件也在執行：建議關掉這個程式。按「關掉」回傳 wx.ID_OK。"""

	def __init__(self, autostartOn):
		super().__init__(None, title="大字顯示", style=wx.DEFAULT_DIALOG_STYLE | wx.STAY_ON_TOP)
		sizer = wx.BoxSizer(wx.VERTICAL)
		sizer.Add(wx.StaticText(self, label=(
			"偵測到 NVDA 的大字顯示附加元件正在執行。\n"
			"兩個一起開會出現兩個大字視窗，用 NVDA 的話，用附加元件就夠了。\n\n"
			"要關掉大字顯示（獨立版）嗎？")), 0, wx.ALL, 12)
		self.noAutostart = None
		if autostartOn:
			self.noAutostart = wx.CheckBox(self, label="也取消開機自動開啟(&A)")
			sizer.Add(self.noAutostart, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 12)
		# 不放「以後不要再問」：勾了以後兩個一直開著，學生、老師不知道怎麼辦。真的要兩個一起開，到設定裡取消
		sizer.Add(wx.StaticText(self, label="（真的要兩個一起開，可以在大字顯示設定的「一般」那一頁，取消「問要不要關掉這個程式」。）"),
			0, wx.LEFT | wx.RIGHT, 12)
		row = wx.BoxSizer(wx.HORIZONTAL)
		yes = wx.Button(self, wx.ID_OK, "關掉(&C)")
		no = wx.Button(self, wx.ID_CANCEL, "不要(&K)")
		row.Add(yes, 0, wx.RIGHT, 8)
		row.Add(no, 0)
		sizer.Add(row, 0, wx.ALL | wx.ALIGN_RIGHT, 12)
		self.SetSizerAndFit(sizer)
		yes.SetDefault()
		yes.SetFocus()
		self.CentreOnScreen()


class SettingsDialog(wx.Dialog):
	"""三個分頁：視覺（大字、抓字、外框）、語音、一般（啟動、快速鍵、多組設定）。下面的按鈕三頁共用。"""

	def __init__(self, ctl, page=0):
		super().__init__(None, title=f"大字顯示設定（{VERSION}）", style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
		self.ctl = ctl
		self.book = wx.Notebook(self)
		self._pages = []
		self._visualPage(self._page("視覺"), ctl.settings)
		self._speechPage(self._page("語音"), ctl.settings)
		self._generalPage(self._page("一般"), ctl.settings)
		for p in self._pages:
			p.SetupScrolling(scroll_x=False, scrollToTop=False)  # Tab 到畫面外的項目時自己捲過去
		self.book.SetSelection(page)
		self._enable()

		outer = wx.BoxSizer(wx.VERTICAL)
		outer.Add(self.book, 1, wx.EXPAND | wx.ALL, 4)
		# 按鈕自己寫中文（wx 的標準按鈕是英文 OK、Cancel、Apply）。Alt 的字母：每一頁自己的可以重複，
		# 但不能跟這裡的 O 一樣；套用不加（Enter＝確定、Esc＝取消，套用用 Tab 到）
		row = wx.BoxSizer(wx.HORIZONTAL)
		reset = wx.Button(self, label="全部還原成預設值(&O)…")
		reset.Bind(wx.EVT_BUTTON, self._onResetAll)
		row.Add(reset, 0, wx.ALIGN_CENTER_VERTICAL)
		row.AddStretchSpacer()
		okBtn = wx.Button(self, wx.ID_OK, "確定")
		okBtn.SetDefault()
		for b in (okBtn, wx.Button(self, wx.ID_CANCEL, "取消"), wx.Button(self, wx.ID_APPLY, "套用")):
			row.Add(b, 0, wx.LEFT, 8)
		outer.Add(row, 0, wx.EXPAND | wx.ALL, 8)
		self.SetSizer(outer)
		# 高度不超過螢幕的八成，放不下就捲動
		best = [p.GetSizer().CalcMin() for p in self._pages]
		area = wx.Display(wx.Display.GetFromWindow(self) if wx.Display.GetFromWindow(self) >= 0 else 0).GetClientArea()
		self.SetSize(min(max(s.width for s in best) + 70, area.width - 40),
			min(max(s.height for s in best) + 160, area.height * 8 // 10))
		self.CentreOnScreen()
		self.applied = False  # 按過「套用」：取消時不用還原
		self.reopen = False  # 換了一組、匯入了：關掉再開，顯示新的設定
		self.Bind(wx.EVT_BUTTON, self._onOk, id=wx.ID_OK)
		self.Bind(wx.EVT_BUTTON, self._onApply, id=wx.ID_APPLY)

	def _page(self, title):
		panel = wx.lib.scrolledpanel.ScrolledPanel(self.book, name="")  # 預設的名稱是英文，螢幕報讀可能會念
		panel.SetSizer(wx.BoxSizer(wx.VERTICAL))
		self.book.AddPage(panel, title)
		self._pages.append(panel)
		return LabeledSizer(panel, panel.GetSizer())

	def _visualPage(self, page, c):
		h = page.group("大字")
		self.disp = DisplaySettings(
			h.parent, h, c, self.ctl.gettext,
			positionKeys=("auto", "top", "bottom"), focusDisplayLabel="滑鼠所在的螢幕",
			positionLabels={"auto": "自動（避開滑鼠，放在上方或下方）"},
		)

		h = page.group("抓字")
		# 不只滑鼠：鍵盤換行、一路念下去也照這個
		self.unit = h.addLabeledControl("一次抓(&U)：", wx.Choice, choices=["一行", "一段"])
		self.unit.SetSelection(1 if c["paragraph"] else 0)

		h = page.group("滑鼠")
		self.dwells, labels = msChoices(DWELLS, c["dwellMs"])
		self.dwell = h.addLabeledControl("停多久才抓字(&W)：", wx.Choice, choices=labels)
		self.dwell.SetSelection(self.dwells.index(c["dwellMs"]))
		self.hides, labels = msChoices(HIDES, c["hideMs"], zero="不收")
		self.hide = h.addLabeledControl("停在沒有字的地方，多久收起大字(&K)：", wx.Choice, choices=labels)
		self.hide.SetSelection(self.hides.index(c["hideMs"]))

		h = page.group("鍵盤")
		self.followCaret = h.addItem(wx.CheckBox(h.parent, label="大字跟著游標（打字那一行、方向鍵或 Tab 選到的項目）(&G)"))
		self.followCaret.SetValue(c["followCaret"])
		self.moveMouse = h.addItem(wx.CheckBox(h.parent, label="用快速鍵換行或朗讀時，滑鼠游標跟著移過去(&M)"))
		self.moveMouse.SetValue(c["moveMouse"])

		h = page.group("輸入法")
		self.magnifyComposition = h.addItem(wx.CheckBox(h.parent, label="放大組字畫面（記事本、LINE 等讀不到組字的程式）(&Q)"))
		self.magnifyComposition.SetValue(c["magnifyComposition"])
		self.magnifyScales = [0] + MAGNIFY_SCALES
		if c["magnifyScale"] not in self.magnifyScales:
			self.magnifyScales.append(c["magnifyScale"])
		self.magnifyScale = h.addLabeledControl("組字放大幾倍(&V)：", wx.Choice,
			choices=["自動（跟大字差不多大）"] + [f"{s} 倍" for s in self.magnifyScales[1:]])
		self.magnifyScale.SetSelection(self.magnifyScales.index(c["magnifyScale"]))
		self.candVertical = h.addLabeledControl("候選字排列(&Y)：", wx.Choice,
			choices=["直排（像微軟注音）", "橫排（一次看比較多個）"])
		self.candVertical.SetSelection(0 if c["candVertical"] else 1)

		h = page.group("外框")
		self.highlight = h.addItem(wx.CheckBox(h.parent, label="框出原文的那一行(&R)"))
		self.highlight.SetValue(c["highlight"])
		self.hlColours = list(HIGHLIGHT_COLOURS)
		if c["highlightColor"] not in [k for k, _l in self.hlColours]:
			self.hlColours.append((c["highlightColor"], "自選 " + c["highlightColor"]))
		self.hlColours.append(("pick", "自選…"))
		self.hlColour = h.addLabeledControl("外框顏色(&E)：", wx.Choice, choices=[label for _k, label in self.hlColours])
		self.hlColour.SetSelection([k for k, _l in self.hlColours].index(c["highlightColor"]))
		self._hlColourSel = self.hlColour.GetSelection()
		self.hlColour.Bind(wx.EVT_CHOICE, self._onHlColour)
		self.hlWidth = h.addLabeledControl("外框粗細(&I)：", wx.Choice, choices=[label for _k, label in HIGHLIGHT_WIDTHS])
		wkeys = [k for k, _l in HIGHLIGHT_WIDTHS]
		self.hlWidth.SetSelection(wkeys.index(c["highlightWidth"]) if c["highlightWidth"] in wkeys else 2)
		self.hlFill = h.addItem(wx.CheckBox(h.parent, label="框內加淡底色（像螢光筆，原文會變淡一點）(&J)"))
		self.hlFill.SetValue(c["highlightFill"])
		self.dimLevels = list(DIM_LEVELS)
		if c["dimOutside"] not in [k for k, _l in self.dimLevels]:
			self.dimLevels.append((c["dimOutside"], f"暗 {c['dimOutside']}%"))
		self.dim = h.addLabeledControl("外框以外調暗（閱讀尺）(&8)：", wx.Choice, choices=[label for _k, label in self.dimLevels])
		self.dim.SetSelection([k for k, _l in self.dimLevels].index(c["dimOutside"]))
		for box in (self.followCaret, self.magnifyComposition, self.highlight):
			box.Bind(wx.EVT_CHECKBOX, lambda evt: self._enable())

	def _enable(self):
		"""要先勾別的才有作用的項目：沒勾就灰掉。"""
		follow, box = self.followCaret.GetValue(), self.highlight.GetValue()
		self.magnifyComposition.Enable(follow)
		self.magnifyScale.Enable(follow and self.magnifyComposition.GetValue())
		self.candVertical.Enable(follow)
		self.readDelay.Enable(self.autoRead.GetValue())
		self.echo["echoTone"].Enable(self.echo["echoComposition"].GetValue())
		for w in (self.hlColour, self.hlWidth, self.hlFill, self.dim):
			w.Enable(box)

	def _speechPage(self, page, c):
		h = page.group("自動朗讀")
		self.autoRead = h.addItem(wx.CheckBox(h.parent, label="自動念滑鼠指到、鍵盤移到的字（按 Ctrl 停）(&R)"))
		self.autoRead.SetValue(c["autoRead"])
		self.autoRead.Bind(wx.EVT_CHECKBOX, lambda evt: self._enable())
		self.readDelays, labels = msChoices(READ_DELAYS, c["autoReadMs"])
		self.readDelay = h.addLabeledControl("滑鼠停多久才念(&W)：", wx.Choice, choices=labels)
		self.readDelay.SetSelection(self.readDelays.index(c["autoReadMs"]))

		h = page.group("字幕")
		self.capSpeak = h.addItem(wx.CheckBox(h.parent, label="滑鼠停在 YouTube、Netflix 字幕上時念出來（按 Ctrl 停）(&N)"))
		self.capSpeak.SetValue(c["capSpeak"])

		h = page.group("移動游標")
		self.caretChar = h.addItem(wx.CheckBox(h.parent, label="上下左右鍵只念游標所在的字（不念整行）(&A)"))
		self.caretChar.SetValue(c["caretChar"])

		h = page.group("邊打邊念")
		self.echo = {}
		for key, label in (
			("echoChars", "念打好的字：中文逐字，英文念單字(&C)"),
			("echoSentences", "打完一段再念一次（遇到逗號、句號等標點或按 Enter）(&S)"),
			("echoComposition", "念注音符號和倉頡字根（Word、Edge 等程式才有）(&B)"),
			("echoTone", "念注音時也念聲調(&T)"),
			("echoLetters", "念英文字母(&L)"),
			("echoIme", "切換輸入法、中文或英文時念出來(&I)"),
		):
			self.echo[key] = h.addItem(wx.CheckBox(h.parent, label=label))
			self.echo[key].SetValue(c[key])
		self.echo["echoComposition"].Bind(wx.EVT_CHECKBOX, lambda evt: self._enable())

		h = page.group("語音（全部朗讀共用）")
		self.voices = [""] + self.ctl.voice.voices()
		names = ["自動（台灣中文）"] + self.voices[1:]
		if c["voice"] and c["voice"] not in self.voices:
			self.voices.append(c["voice"])
			names.append(c["voice"] + "（找不到）")
		self.voice = h.addLabeledControl("中文語音(&V)：", wx.Choice, choices=names)
		self.voice.SetSelection(self.voices.index(c["voice"]) if c["voice"] in self.voices else 0)
		self.voicesEn = ["", voice.SAME] + self.voices[1:]
		names = ["自動（英文語音）", "跟中文語音同一個"] + names[1:]
		if c["voiceEnglish"] not in self.voicesEn:
			self.voicesEn.append(c["voiceEnglish"])
			names.append(c["voiceEnglish"] + "（找不到）")
		self.voiceEn = h.addLabeledControl("英文語音(&E)：", wx.Choice, choices=names)
		self.voiceEn.SetSelection(self.voicesEn.index(c["voiceEnglish"]))
		self.rate = h.addLabeledControl("語速（-10 最慢，0 正常，10 最快）(&Y)：", wx.SpinCtrl, min=-10, max=10, initial=c["rate"])
		self.mathCaps = h.addLabeledControl("數學式的大寫字母要不要念「大寫」(&D)：", wx.Choice,
			choices=["自動：連在一起的（AB、ABC）和化學式不念", "一律念", "一律不念"])
		self.mathCaps.SetSelection(CAPITALS.index(c["mathCaps"]))
		self.capsPitch = h.addItem(wx.CheckBox(h.parent, label="大寫字母提高音調（數學式，和單獨念一個字母時）(&P)"))
		self.capsPitch.SetValue(c["capsPitch"])
		self.stopCaret = h.addItem(wx.CheckBox(h.parent, label="按 Ctrl 停止朗讀時，文字游標移到念到的地方(&M)"))
		self.stopCaret.SetValue(c["stopCaret"])
		self.endCaret = h.addItem(wx.CheckBox(h.parent, label="用 [ ] 換行、翻頁，念完時文字游標移到最後面(&K)"))
		self.endCaret.SetValue(c["endCaret"])

	def _generalPage(self, page, c):
		h = page.group("啟動與更新")
		self.autostart = h.addItem(wx.CheckBox(h.parent, label="開機時自動開啟大字顯示(&A)"))
		self.autostart.SetValue(autostart.enabled())
		self.checkUpdates = h.addItem(wx.CheckBox(h.parent, label="每天檢查新版（有新版會在通知區提示）(&U)"))
		self.checkUpdates.SetValue(c["checkUpdates"])
		self.askAboutAddon = h.addItem(wx.CheckBox(h.parent, label="NVDA 的大字顯示附加元件也在執行時，問要不要關掉這個程式(&N)"))
		self.askAboutAddon.SetValue(c["askAboutAddon"])

		h = page.group("快速鍵")
		self.keys = hotkeys.allKeys(c)
		self.keyList = h.addLabeledControl("快速鍵(&K)：", wx.ListBox, size=(520, -1),
			choices=self._keyLines(), style=wx.LB_SINGLE)
		self.keyList.SetMinSize((520, 9 * self.keyList.GetCharHeight() + 12))
		self.keyList.SetSelection(0)
		h.buttons([("加一個按鍵(&D)…", self._onAddKey), ("拿掉一個按鍵(&R)…", self._onRemoveKey),
			("快速鍵全部還原預設(&E)", self._onResetKeys)])
		self.keyNote = h.addItem(wx.StaticText(h.parent))
		self._showKeyNote()

		h = page.group("多組設定（上課、考試、外接螢幕…）")
		h.addItem(wx.StaticText(h.parent, label="存好以後，也可以從通知區「大」圖示的選單「換一組設定」換過去。"))
		self.profileList = h.addLabeledControl("存好的設定(&P)：", wx.ListBox, size=(320, -1), style=wx.LB_SINGLE)
		self.profileList.SetMinSize((320, 4 * self.profileList.GetCharHeight() + 12))
		_save, self.useBtn, self.deleteBtn = h.buttons([("把現在的設定存成一組(&S)…", self._onSaveProfile),
			("換成選的這組(&C)", self._onUseProfile), ("刪掉選的這組(&X)…", self._onDeleteProfile)])
		h.buttons([("全部匯出到檔案(&T)…", self._onExport), ("從檔案匯入(&I)…", self._onImport)])
		self._fillProfiles()

	def _onHlColour(self, evt):
		keys = [k for k, _l in self.hlColours]
		if keys[self.hlColour.GetSelection()] != "pick":
			self._hlColourSel = self.hlColour.GetSelection()
			return
		cur = keys[self._hlColourSel]
		rgb = pickColour(self, parseColour(cur, (255, 255, 0)) if cur.startswith("#") else (255, 255, 0))
		if rgb is None:
			self.hlColour.SetSelection(self._hlColourSel)
			return
		hexc = colourHex(rgb)
		if hexc not in keys:
			self.hlColours.insert(len(self.hlColours) - 1, (hexc, "自選 " + hexc))
			self.hlColour.Insert("自選 " + hexc, len(self.hlColours) - 2)
		self._hlColourSel = [k for k, _l in self.hlColours].index(hexc)
		self.hlColour.SetSelection(self._hlColourSel)

	# ---- 快速鍵 ----
	def _keyLines(self):
		return [f"{label}：{'、'.join(self.keys[name]) or '沒有'}" for name, label, _k in hotkeys.COMMANDS]

	def _failedNote(self):
		failed = getattr(self.ctl, "hotkeyFailed", [])
		if not failed:
			return ""
		return "這些按鍵別的程式已經在用、沒有作用：" + "、".join(k for _n, k in failed)

	def _showKeyNote(self):
		self.keyNote.SetLabel(self._failedNote().replace("、", "、 "))
		self.keyNote.Wrap(560)  # 太多個時折行（Wrap 只在空白的地方折），不要把視窗撐寬

	def _selected(self):
		i = self.keyList.GetSelection()
		return hotkeys.COMMANDS[i if i >= 0 else 0][:2]

	def _refreshKeys(self, sel):
		self.keyList.Set(self._keyLines())
		self.keyList.SetSelection(sel)
		self.keyList.SetFocus()

	def _onAddKey(self, evt):
		name, label = self._selected()
		sel = max(0, self.keyList.GetSelection())
		self.ctl.unregisterHotkeys()  # 錄按鍵時先放掉，不然按下去會直接執行
		try:
			dlg = KeyCaptureDialog(self, label)
			ok = dlg.ShowModal() == wx.ID_OK
			key = dlg.result
			dlg.Destroy()
		finally:
			self.ctl._registerHotkeys()
		if not ok or not key:
			self._refreshKeys(sel)
			return
		norm = hotkeys.normalize(key)
		for other, keys in self.keys.items():
			if norm in [hotkeys.normalize(k) for k in keys]:
				if other == name:
					wx.MessageBox(f"「{label}」已經有 {key} 了。", "大字顯示", wx.ICON_INFORMATION, self)
					self._refreshKeys(sel)
					return
				if wx.MessageBox(f"{key} 現在是「{hotkeys.LABELS[other]}」的快速鍵。\n要改成「{label}」嗎？",
						"大字顯示", wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, self) != wx.YES:
					self._refreshKeys(sel)
					return
				self.keys[other] = [k for k in keys if hotkeys.normalize(k) != norm]
		self.keys[name] = self.keys[name] + [key]
		self._refreshKeys(sel)

	def _onRemoveKey(self, evt):
		name, label = self._selected()
		sel = max(0, self.keyList.GetSelection())
		keys = self.keys[name]
		if not keys:
			wx.MessageBox(f"「{label}」沒有快速鍵。", "大字顯示", wx.ICON_INFORMATION, self)
			return
		if len(keys) == 1:
			i = 0
			if wx.MessageBox(f"拿掉「{label}」的 {keys[0]}？拿掉後只能從通知區的選單用。",
					"大字顯示", wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, self) != wx.YES:
				return
		else:
			i = wx.GetSingleChoiceIndex(f"要拿掉「{label}」的哪一個按鍵？", "大字顯示", keys, self)
			if i < 0:
				return
		self.keys[name] = keys[:i] + keys[i + 1:]
		self._refreshKeys(sel)

	def _onResetKeys(self, evt):
		if wx.MessageBox("所有快速鍵都還原成預設？", "大字顯示", wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, self) != wx.YES:
			return
		self.keys = {name: list(keys) for name, keys in hotkeys.DEFAULT_KEYS.items()}
		self._refreshKeys(max(0, self.keyList.GetSelection()))

	# ---- 多組設定 ----
	def _fillProfiles(self, select=None):
		"""存好的每一組列成清單（以前是一行字，按 Tab 聽不到）；預設選現在用的那一組。"""
		self.profileNames = names = list(self.ctl.settings["profiles"])
		cur = self.ctl.currentProfile()
		self.profileList.Set([n + ("（現在用的）" if n == cur else "") for n in names] or ["（還沒有）"])
		select = select if select in names else cur
		self.profileList.SetSelection(names.index(select) if select in names else 0)
		self.useBtn.Enable(bool(names))
		self.deleteBtn.Enable(bool(names))

	def _selectedProfile(self):
		i = self.profileList.GetSelection()
		return self.profileNames[i] if 0 <= i < len(self.profileNames) else None

	def _applyNow(self):
		"""先把這個視窗裡的設定套用（跟按「套用」一樣）；有不對的地方回傳 False。"""
		if not self._save():
			return False
		self.applied = True
		self.ctl._applySettings()
		self._showKeyNote()
		return True

	def _ask(self, msg, style=wx.ICON_QUESTION):
		return wx.MessageBox(msg, "大字顯示", wx.YES_NO | wx.NO_DEFAULT | style, self) == wx.YES

	def _onSaveProfile(self, evt):
		names = list(self.ctl.settings["profiles"])
		dlg = wx.TextEntryDialog(self, "這一組設定叫什麼名字？（例如：上課、考試、外接螢幕）\n"
			"會先套用這個視窗裡的設定，再存起來。", "把現在的設定存成一組", self.ctl.currentProfile() or "")
		ok = dlg.ShowModal() == wx.ID_OK
		name = dlg.GetValue().strip()
		dlg.Destroy()
		if not ok or not name:
			return
		if name in names and not self._ask(f"已經有「{name}」了，要換成現在的設定嗎？"):
			return
		if not self._applyNow():
			return
		self.ctl.saveProfile(name)
		self._fillProfiles(name)
		wx.MessageBox(f"存好了「{name}」。之後可以從通知區「大」圖示的選單「換一組設定」換過來。", "大字顯示",
			wx.ICON_INFORMATION, self)

	def _onUseProfile(self, evt):
		name = self._selectedProfile()
		if name is None or not self._ask(f"換成「{name}」？\n這個視窗裡還沒套用的改變不會留下。"):
			return
		self.ctl.useProfile(name, fromDialog=True)
		self._close(reopen=True)

	def _onDeleteProfile(self, evt):
		name = self._selectedProfile()
		if name is None or not self._ask(f"刪掉「{name}」？（現在的設定不會變）"):
			return
		self.ctl.deleteProfile(name)
		self._fillProfiles()
		self.profileList.SetFocus()  # 刪到沒有了，刪除的按鈕會灰掉，焦點不能留在那裡

	def _onExport(self, evt):
		dlg = wx.FileDialog(self, "匯出設定（現在的設定和存好的每一組）", defaultFile="大字顯示設定.json",
			wildcard="大字顯示設定 (*.json)|*.json", style=wx.FD_SAVE | wx.FD_OVERWRITE_PROMPT)
		ok = dlg.ShowModal() == wx.ID_OK
		path = dlg.GetPath()
		dlg.Destroy()
		if not ok or not self._applyNow():
			return
		try:
			self.ctl.exportSettings(path)
		except OSError as e:
			wx.MessageBox(f"存不進去：{e.strerror}", "大字顯示", wx.ICON_WARNING, self)
			return
		wx.MessageBox("匯出好了。到另一台電腦的大字顯示設定「一般」那一頁按「從檔案匯入」。", "大字顯示", wx.ICON_INFORMATION, self)

	def _onImport(self, evt):
		dlg = wx.FileDialog(self, "匯入設定", wildcard="大字顯示設定 (*.json)|*.json|所有檔案 (*.*)|*.*",
			style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
		ok = dlg.ShowModal() == wx.ID_OK
		path = dlg.GetPath()
		dlg.Destroy()
		if not ok:
			return
		try:
			settings, profiles = self.ctl.readExport(path)
		except (OSError, ValueError) as e:
			msg = e.strerror if isinstance(e, OSError) else str(e)
			wx.MessageBox(f"沒辦法匯入：{msg}", "大字顯示", wx.ICON_WARNING, self)
			return
		have = self.ctl.settings["profiles"]
		same = [n for n in profiles if n in have]
		msg = "現在的設定會換成檔案裡的（開機自動開啟、自動檢查更新不變）。"
		if profiles:
			msg += f"\n檔案裡有 {len(profiles)} 組設定：{'、'.join(profiles)}。"
			if same:
				msg += f"\n這台電腦已經有的同名的組會換掉：{'、'.join(same)}。"
		if not self._ask(msg + "\n\n要匯入嗎？", wx.ICON_WARNING):
			return
		self.ctl.importSettings(settings, profiles)
		self._close(reopen=True)

	def _onResetAll(self, evt):
		"""設定調亂了：全部回到剛安裝時的樣子（存好的組、開機自動開啟、自動檢查更新不動）。"""
		names = list(self.ctl.settings["profiles"])
		keep = "開機自動開啟、自動檢查更新、偵測 NVDA 附加元件時要不要問"
		if names:
			keep += "，還有存好的 " + "、".join(names) + " 這幾組設定"
		if not self._ask("三頁的設定（視覺、語音、快速鍵）都還原成剛安裝時的樣子？\n\n"
				f"{keep}不會變。\n還原後馬上生效，這個視窗裡還沒套用的改變不會留下。", wx.ICON_WARNING):
			return
		self.ctl.resetSettings()
		self._close(reopen=True)

	def _close(self, reopen):
		"""換了一組、匯入了：關掉視窗，主程式再開一次，控制項顯示新的設定。"""
		self.applied = True
		self.reopen = reopen
		self.EndModal(wx.ID_CANCEL)

	def _onOk(self, evt):
		if self._save():
			self.ctl._registerHotkeys()
			if self.ctl.hotkeyFailed:
				wx.MessageBox(self._failedNote(), "大字顯示", wx.ICON_WARNING, self)
			self.EndModal(wx.ID_OK)

	def _onApply(self, evt):
		"""存起來、馬上生效，視窗不關（邊調邊看大字）。"""
		if self._save():
			self.applied = True
			self.ctl._applySettings()
			self._showKeyNote()

	def _save(self):
		ask = lambda msg: wx.MessageBox(msg, "大字顯示", wx.YES_NO | wx.NO_DEFAULT | wx.ICON_WARNING, self) == wx.YES  # noqa: E731
		if not self.disp.isValid(ask):
			return False
		c = self.ctl.settings
		self.disp.save(c)
		c["paragraph"] = self.unit.GetSelection() == 1
		c["dwellMs"] = self.dwells[self.dwell.GetSelection()]
		c["hideMs"] = self.hides[self.hide.GetSelection()]
		c["moveMouse"] = self.moveMouse.GetValue()
		c["followCaret"] = self.followCaret.GetValue()
		c["magnifyComposition"] = self.magnifyComposition.GetValue()
		c["candVertical"] = self.candVertical.GetSelection() == 0
		c["magnifyScale"] = self.magnifyScales[self.magnifyScale.GetSelection()]
		c["highlight"] = self.highlight.GetValue()
		c["highlightColor"] = self.hlColours[self._hlColourSel][0]
		c["highlightWidth"] = HIGHLIGHT_WIDTHS[self.hlWidth.GetSelection()][0]
		c["highlightFill"] = self.hlFill.GetValue()
		c["dimOutside"] = self.dimLevels[self.dim.GetSelection()][0]
		c["voice"] = self.voices[self.voice.GetSelection()]
		c["voiceEnglish"] = self.voicesEn[self.voiceEn.GetSelection()]
		c["rate"] = self.rate.GetValue()
		c["mathCaps"] = CAPITALS[self.mathCaps.GetSelection()]
		c["capsPitch"] = self.capsPitch.GetValue()
		c["stopCaret"] = self.stopCaret.GetValue()
		c["endCaret"] = self.endCaret.GetValue()
		for key, box in self.echo.items():
			c[key] = box.GetValue()
		c["autoRead"] = self.autoRead.GetValue()
		c["caretChar"] = self.caretChar.GetValue()
		c["capSpeak"] = self.capSpeak.GetValue()
		c["autoReadMs"] = self.readDelays[self.readDelay.GetSelection()]
		c["checkUpdates"] = self.checkUpdates.GetValue()
		c["askAboutAddon"] = self.askAboutAddon.GetValue()
		c["hotkeys"] = hotkeys.overrides(self.keys)
		if self.autostart.GetValue() != autostart.enabled():
			autostart.setEnabled(self.autostart.GetValue())
		return True
