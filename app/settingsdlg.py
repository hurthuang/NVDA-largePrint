# 設定對話框。大字外觀那一段跟 NVDA 附加元件的設定頁共用（core.settingsui），後面是獨立版自己的設定。

import wx
import wx.lib.scrolledpanel

from core.colours import colourHex, parseColour
from core.settingsui import DisplaySettings, pickColour

import autostart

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

	def heading(self, text):
		st = wx.StaticText(self.parent, label=text)
		f = st.GetFont()
		st.SetFont(f.Bold().Larger())
		self.sizer.Add(st, 0, wx.LEFT | wx.TOP | wx.RIGHT, 8)


class SettingsDialog(wx.Dialog):
	def __init__(self, ctl):
		super().__init__(None, title="大字顯示設定", style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
		self.ctl = ctl
		c = ctl.settings
		panel = wx.lib.scrolledpanel.ScrolledPanel(self)
		sizer = wx.BoxSizer(wx.VERTICAL)
		h = LabeledSizer(panel, sizer)

		h.heading("大字")
		self.disp = DisplaySettings(
			panel, h, c, ctl.gettext,
			positionKeys=("auto", "top", "bottom"), focusDisplayLabel="滑鼠所在的螢幕",
			positionLabels={"auto": "自動（避開滑鼠，放在上方或下方）"},
		)

		h.heading("抓字")
		self.unit = h.addLabeledControl("一次抓(&U)：", wx.Choice, choices=["一行", "一段"])
		self.unit.SetSelection(1 if c["paragraph"] else 0)
		self.dwell = h.addLabeledControl("滑鼠停多久才抓字（毫秒）(&W)：", wx.SpinCtrl, min=50, max=3000, initial=c["dwellMs"])
		self.hide = h.addLabeledControl("停在沒有字的地方多久收起大字（毫秒，0＝不收）(&K)：", wx.SpinCtrl, min=0, max=10000, initial=c["hideMs"])
		self.moveMouse = h.addItem(wx.CheckBox(panel, label="鍵盤換行、一路念下去時，滑鼠游標移到那一行(&M)"))
		self.moveMouse.SetValue(c["moveMouse"])
		self.followCaret = h.addItem(wx.CheckBox(panel, label="用鍵盤時，大字跟著游標：打字的那一行、方向鍵或 Tab 選到的項目(&G)"))
		self.followCaret.SetValue(c["followCaret"])
		self.magnifyComposition = h.addItem(wx.CheckBox(panel, label="記事本、LINE 這類讀不到組字的程式：把組字那一塊畫面放大(&Q)"))
		self.magnifyComposition.SetValue(c["magnifyComposition"])
		self.candVertical = h.addLabeledControl("候選字排列(&2)：", wx.Choice,
			choices=["直排（跟微軟注音的選字框一樣）", "橫排（一次看比較多個）"])
		self.candVertical.SetSelection(0 if c["candVertical"] else 1)
		self.magnifyScales = [0] + MAGNIFY_SCALES
		if c["magnifyScale"] not in self.magnifyScales:
			self.magnifyScales.append(c["magnifyScale"])
		self.magnifyScale = h.addLabeledControl("組字放大幾倍(&X)：", wx.Choice,
			choices=["自動（跟大字差不多大）"] + [f"{s} 倍" for s in self.magnifyScales[1:]])
		self.magnifyScale.SetSelection(self.magnifyScales.index(c["magnifyScale"]))

		h.heading("外框")
		self.highlight = h.addItem(wx.CheckBox(panel, label="在原文上框出大字顯示的那一行(&R)"))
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
		self.hlFill = h.addItem(wx.CheckBox(panel, label="框裡加淡淡的底色（像螢光筆，最醒目，原文會變淡一點）(&J)"))
		self.hlFill.SetValue(c["highlightFill"])

		h.heading("語音（按 Ctrl+Alt+S 才念）")
		self.voices = [""] + ctl.voice.voices()
		names = ["自動（中文（台灣）的語音）"] + self.voices[1:]
		if c["voice"] and c["voice"] not in self.voices:
			self.voices.append(c["voice"])
			names.append(c["voice"] + "（找不到）")
		self.voice = h.addLabeledControl("語音(&V)：", wx.Choice, choices=names)
		self.voice.SetSelection(self.voices.index(c["voice"]) if c["voice"] in self.voices else 0)
		self.rate = h.addLabeledControl("語速（-10～10，0＝正常）(&Y)：", wx.SpinCtrl, min=-10, max=10, initial=c["rate"])

		h.heading("開啟")
		self.autostart = h.addItem(wx.CheckBox(panel, label="開機時自動開啟大字顯示(&1)"))
		self.autostart.SetValue(autostart.enabled())
		self.checkUpdates = h.addItem(wx.CheckBox(panel, label="自動檢查有沒有新版（一天一次，有新版會在通知區提示）(&3)"))
		self.checkUpdates.SetValue(c["checkUpdates"])

		panel.SetSizer(sizer)
		panel.SetupScrolling(scroll_x=False)
		outer = wx.BoxSizer(wx.VERTICAL)
		outer.Add(panel, 1, wx.EXPAND | wx.ALL, 4)
		outer.Add(self.CreateStdDialogButtonSizer(wx.OK | wx.CANCEL | wx.APPLY), 0, wx.EXPAND | wx.ALL, 8)
		self.SetSizer(outer)
		# 高度不超過螢幕的八成，放不下就捲動
		best = sizer.CalcMin()
		area = wx.Display(wx.Display.GetFromWindow(self) if wx.Display.GetFromWindow(self) >= 0 else 0).GetClientArea()
		self.SetSize(min(best.width + 60, area.width - 40), min(best.height + 120, area.height * 8 // 10))
		self.CentreOnScreen()
		self.applied = False  # 按過「套用」：取消時不用還原
		self.Bind(wx.EVT_BUTTON, self._onOk, id=wx.ID_OK)
		self.Bind(wx.EVT_BUTTON, self._onApply, id=wx.ID_APPLY)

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

	def _onOk(self, evt):
		if self._save():
			self.EndModal(wx.ID_OK)

	def _onApply(self, evt):
		"""存起來、馬上生效，視窗不關（邊調邊看大字）。"""
		if self._save():
			self.applied = True
			self.ctl._applySettings()

	def _save(self):
		ask = lambda msg: wx.MessageBox(msg, "大字顯示", wx.YES_NO | wx.NO_DEFAULT | wx.ICON_WARNING, self) == wx.YES  # noqa: E731
		if not self.disp.isValid(ask):
			return False
		c = self.ctl.settings
		self.disp.save(c)
		c["paragraph"] = self.unit.GetSelection() == 1
		c["dwellMs"] = self.dwell.GetValue()
		c["hideMs"] = self.hide.GetValue()
		c["moveMouse"] = self.moveMouse.GetValue()
		c["followCaret"] = self.followCaret.GetValue()
		c["magnifyComposition"] = self.magnifyComposition.GetValue()
		c["candVertical"] = self.candVertical.GetSelection() == 0
		c["magnifyScale"] = self.magnifyScales[self.magnifyScale.GetSelection()]
		c["highlight"] = self.highlight.GetValue()
		c["highlightColor"] = self.hlColours[self._hlColourSel][0]
		c["highlightWidth"] = HIGHLIGHT_WIDTHS[self.hlWidth.GetSelection()][0]
		c["highlightFill"] = self.hlFill.GetValue()
		c["voice"] = self.voices[self.voice.GetSelection()]
		c["rate"] = self.rate.GetValue()
		c["checkUpdates"] = self.checkUpdates.GetValue()
		if self.autostart.GetValue() != autostart.enabled():
			autostart.setEnabled(self.autostart.GetValue())
		return True
