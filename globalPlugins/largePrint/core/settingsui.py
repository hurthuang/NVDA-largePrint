# 大字外觀的設定（位置、螢幕、高度、字的大小、行距、字距、字型、粗體、注音、配色、不透明度）。
# NVDA 附加元件的設定頁和獨立 app 的設定對話框共用，順序、文字都一樣。不能 import NVDA 的東西。
# h：有 addLabeledControl(label, wxCtrlClass, **kw) 和 addItem(ctrl) 的排版小幫手（NVDA 的 guiHelper.BoxSizerHelper，
#   或 app 自己的 LabeledSizer）；gettext：翻譯；spin：數字欄位的類別（NVDA 用 SelectOnFocusSpinCtrl）。

import wx

from . import zhuyin
from .colours import CUSTOM_SCHEME, MIN_CONTRAST, SCHEME_COLOURS, colourHex, contrastRatio, parseColour


def positions(_):
	return [
		("auto", _("Automatic (above or below, away from the focus)")),
		("follow", _("Follow the focus (below it, or above if there is no room)")),
		("top", _("Always at the top")),
		("bottom", _("Always at the bottom")),
	]


def schemes(_):
	"""[(代號, 名稱, 底色, 字色)]"""
	labels = {
		"yellowOnBlack": _("Yellow on black"),
		"whiteOnBlack": _("White on black"),
		"greenOnBlack": _("Green on black"),
		"blackOnWhite": _("Black on white"),
		"blackOnYellow": _("Black on yellow"),
		"whiteOnBlue": _("White on blue"),
	}
	return [(k, labels[k], bg, fg) for k, bg, fg in SCHEME_COLOURS]


class DisplaySettings:
	def __init__(self, parent, h, c, gettext, spin=wx.SpinCtrl, positionKeys=None, focusDisplayLabel=None, positionLabels=None):
		"""positionKeys：只列這些位置（獨立 app 沒有焦點，不列「跟著焦點浮動」）。
		focusDisplayLabel、positionLabels：換成別的說法（獨立 app 避開的是滑鼠、用的是滑鼠所在的螢幕）。"""
		_ = gettext
		self._ = gettext
		self.parent = parent
		self.positions = [
			(k, (positionLabels or {}).get(k, label)) for k, label in positions(_) if positionKeys is None or k in positionKeys
		]
		self.schemes = schemes(_)
		self.position = h.addLabeledControl(_("&Position:"), wx.Choice, choices=[label for _k, label in self.positions])
		keys = [k for k, _label in self.positions]
		self.position.SetSelection(keys.index(c["position"]) if c["position"] in keys else 0)
		# 螢幕：主螢幕、焦點所在的螢幕，再列出現在接著的每個螢幕
		self.displayKeys = ["primary", "focus"]
		# Translators: choices of the Display setting
		labels = [_("Primary display"), focusDisplayLabel or _("The display with the focus")]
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
			_("Maximum &height (percent of the screen):"), spin,
			min=20, max=100, initial=c["heightPercent"],
		)
		self.size = h.addLabeledControl(
			_("Text &size (pixels):"), spin,
			min=16, max=800, initial=c["fontSize"],
		)
		# Translators: setting; height of a line as a percentage of the text height (115 was the fixed value before)
		self.lineSpacing = h.addLabeledControl(
			_("&Line spacing (percent of the text height):"), spin,
			min=100, max=300, initial=c["lineSpacing"],
		)
		# Translators: setting; extra space after each character as a percentage of the text size
		self.charSpacing = h.addLabeledControl(
			_("Ch&aracter spacing (percent of the text size):"), spin,
			min=0, max=100, initial=c["charSpacing"],
		)
		faces = sorted({f for f in wx.FontEnumerator.GetFacenames() if not f.startswith("@")}, key=str.lower)
		if c["fontFace"] not in faces:
			faces.insert(0, c["fontFace"])
		self.faces = faces
		self.face = h.addLabeledControl(_("&Font:"), wx.Choice, choices=faces)
		self.face.SetSelection(faces.index(c["fontFace"]))
		self.bold = h.addItem(wx.CheckBox(parent, label=_("&Bold")))
		self.bold.SetValue(c["bold"])
		# Translators: setting; when on, Chinese characters are drawn with Zhuyin (Bopomofo) beside them using the bundled font
		self.zhuyin = h.addItem(wx.CheckBox(parent, label=_("Show &Zhuyin (Bopomofo) beside Chinese characters")))
		self.zhuyin.SetValue(c["zhuyin"])
		# Translators: the last choice of the Colors setting; the text and background colors below are used
		self.scheme = h.addLabeledControl(_("&Colors:"), wx.Choice, choices=[s[1] for s in self.schemes] + [_("Custom")])
		skeys = [s[0] for s in self.schemes] + [CUSTOM_SCHEME]
		self.scheme.SetSelection(skeys.index(c["colors"]) if c["colors"] in skeys else 0)
		self.scheme.Bind(wx.EVT_CHOICE, lambda evt: self._updateCustomColours())
		# 一般按鈕，按鈕上寫「自選字色：#FFFF00」，螢幕報讀念得出現在的顏色；按下去開 Windows 的色彩對話框
		# （guiHelper.addLabeledControl 不支援 wx.ColourPickerCtrl，設定頁會開不起來）
		self._colours = {
			"fg": parseColour(c["fgColor"], self.schemes[0][3]),
			"bg": parseColour(c["bgColor"], self.schemes[0][2]),
		}
		self.fgColour = h.addItem(wx.Button(parent))
		self.fgColour.Bind(wx.EVT_BUTTON, lambda evt: self._pickColour("fg"))
		self.bgColour = h.addItem(wx.Button(parent))
		self.bgColour.Bind(wx.EVT_BUTTON, lambda evt: self._pickColour("bg"))
		self._labelColourButtons()
		self._updateCustomColours()
		self.opacity = h.addLabeledControl(
			_("Opaci&ty (percent, 100 = opaque):"), spin,
			min=50, max=100, initial=c["opacity"],
		)

	def _isCustom(self):
		return self.scheme.GetSelection() == len(self.schemes)

	def _updateCustomColours(self):
		on = self._isCustom()
		self.fgColour.Enable(on)
		self.bgColour.Enable(on)

	def _labelColourButtons(self):
		_ = self._
		# Translators: button; {colour} is the current custom text color, like #FFFF00
		self.fgColour.SetLabel(_("Custom te&xt color: {colour}").format(colour=colourHex(self._colours["fg"])))
		# Translators: button; {colour} is the current custom background color, like #000000
		self.bgColour.SetLabel(_("Custom backgrou&nd color: {colour}").format(colour=colourHex(self._colours["bg"])))

	def _pickColour(self, which):
		rgb = pickColour(self.parent, self._colours[which])
		if rgb is None:
			return
		self._colours[which] = rgb
		self._labelColourButtons()
		self.parent.Layout()

	def _pickedColours(self):
		return self._colours["fg"], self._colours["bg"]

	def isValid(self, askYesNo):
		"""自選顏色對比太低時先問；askYesNo(訊息) 傳回 True 才存。"""
		if not self._isCustom():
			return True
		fg, bg = self._pickedColours()
		ratio = contrastRatio(fg, bg)
		if ratio >= MIN_CONTRAST:
			return True
		_ = self._
		return askYesNo(
			# Translators: asked when saving custom colors whose contrast is low; {ratio} is like 2.1
			_(
				"The custom text and background colors have low contrast ({ratio}:1; at least 3:1 is recommended), "
				"so the large print may be hard to read. Save them anyway?"
			).format(ratio=f"{ratio:.1f}")
		)

	def save(self, c):
		c["position"] = self.positions[self.position.GetSelection()][0]
		c["display"] = self.displayKeys[self.display.GetSelection()]
		c["lineSpacing"] = self.lineSpacing.GetValue()
		c["charSpacing"] = self.charSpacing.GetValue()
		fg, bg = self._pickedColours()
		c["fgColor"] = colourHex(fg)
		c["bgColor"] = colourHex(bg)
		c["heightPercent"] = self.height.GetValue()
		c["fontSize"] = self.size.GetValue()
		c["fontFace"] = self.faces[self.face.GetSelection()]
		c["colors"] = CUSTOM_SCHEME if self._isCustom() else self.schemes[self.scheme.GetSelection()][0]
		c["bold"] = self.bold.GetValue()
		c["zhuyin"] = self.zhuyin.GetValue()
		if c["zhuyin"]:
			zhuyin.preload()
		c["opacity"] = self.opacity.GetValue()


def pickColour(parent, rgb):
	"""Windows 的色彩對話框；選了傳回 (r, g, b)，取消傳回 None。"""
	data = wx.ColourData()
	data.SetChooseFull(True)
	data.SetColour(wx.Colour(*rgb))
	with wx.ColourDialog(parent, data) as dlg:
		if dlg.ShowModal() != wx.ID_OK:
			return None
		# 一定要在對話框還在的時候抄成數字：GetColour() 傳回的是對話框裡的物件，
		# 離開 with 對話框刪掉後再讀會讀到已經釋放的記憶體，NVDA 直接當掉
		col = dlg.GetColourData().GetColour()
		return (col.Red(), col.Green(), col.Blue())
