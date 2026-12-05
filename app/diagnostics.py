# 回報問題用的診斷資訊：版本、Windows、螢幕、語音、改過的設定、記錄檔最後幾行。
# 不含抓到的字（記錄檔本來就不記）；多組設定只寫有幾組，不寫名稱（名稱可能是學生的名字）；
# 使用者資料夾換成 %USERPROFILE%。先在視窗裡給老師看過，按「複製」才放到剪貼簿。

import os
import platform
import subprocess
import sys

import wx

import hotkeys
from version import VERSION

LOG_LINES = 40


def _hideHome(text):
	home = os.path.expanduser("~")
	if home and home != "~":
		text = text.replace(home, "%USERPROFILE%")
	return text


def _displays():
	lines = []
	for i in range(wx.Display.GetCount()):
		d = wx.Display(i)
		g = d.GetGeometry()
		try:
			scale = f"，縮放 {round(d.GetScaleFactor() * 100)}%"
		except Exception:
			scale = ""
		main = "，主螢幕" if d.IsPrimary() else ""
		lines.append(f"  {i + 1}：{g.width}×{g.height}，位置 ({g.x}, {g.y}){scale}{main}")
	return lines


def _logTail(path):
	try:
		with open(path, encoding="utf-8", errors="replace") as f:
			lines = f.read().splitlines()
	except OSError as e:
		return [f"  （讀不到記錄檔：{e.strerror}）"]
	return ["  " + line for line in lines[-LOG_LINES:]] or ["  （空的）"]


def collect(ctl, appName, logFile, snap):
	"""ctl 是 largeprint_app.Controller；snap 是改過的設定（largeprint_app.snapshot）。"""
	c = ctl.settings
	win = platform.win32_ver()
	try:
		edition = platform.win32_edition() or ""
	except Exception:
		edition = ""
	lines = [
		f"{appName} {VERSION}（{'打包版' if getattr(sys, 'frozen', False) else '原始碼執行'}）",
		f"Windows {win[0]} {win[1]} {edition}（{'64' if sys.maxsize > 2 ** 32 else '32'} 位元）".replace("  ", " "),
		f"wxPython {wx.version()}，Python {platform.python_version()}",
		f"螢幕 {wx.Display.GetCount()} 個：",
	]
	lines += _displays()
	lines.append(f"大字顯示：{'開' if ctl.active else '關'}{'，已鎖定' if ctl.locked else ''}")
	try:
		voices = ctl.voice.voices()
		lines.append(f"語音：{len(voices)} 個可用；選的是 {c['voice'] or '自動'}")
	except Exception:
		lines.append("語音：讀不到")
	if ctl.hotkeyFailed:
		lines.append("沒有作用的快速鍵：" + "、".join(k for _n, k in ctl.hotkeyFailed))
	changed = {k: v for k, v in snap.items() if k != "hotkeys"}
	lines.append("改過的設定：" + ("（都是預設）" if not changed else ""))
	lines += [f"  {k} = {v!r}" for k, v in changed.items()]
	if snap.get("hotkeys"):
		lines.append("改過的快速鍵：")
		lines += [f"  {hotkeys.LABELS.get(n, n)}：{'、'.join(keys) or '沒有'}" for n, keys in snap["hotkeys"].items()]
	if not c["checkUpdates"]:
		lines.append("自動檢查更新：關")
	lines.append(f"多組設定：{len(c['profiles'])} 組")
	lines.append(f"記錄檔最後 {LOG_LINES} 行（不含抓到的字）：")
	lines += _logTail(logFile)
	return _hideHome("\n".join(lines))


class DiagnosticsDialog(wx.Dialog):
	def __init__(self, text, logFile):
		super().__init__(None, title="大字顯示：診斷資訊（回報問題用）",
			style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER | wx.STAY_ON_TOP)
		self.text = text
		self.logFile = logFile
		sizer = wx.BoxSizer(wx.VERTICAL)
		sizer.Add(wx.StaticText(self, label=(
			"下面是回報問題時有用的資料，不含抓到的字。看過沒問題，按「複製」再貼到回報的地方（網頁、Email）。")),
			0, wx.ALL, 8)
		box = wx.TextCtrl(self, value=text, style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_DONTWRAP,
			size=(720, 360), name="診斷資訊")
		sizer.Add(box, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
		row = wx.BoxSizer(wx.HORIZONTAL)
		for label, fn, bid in (("複製(&C)", self._onCopy, wx.ID_ANY),
				("打開記錄檔所在的資料夾(&F)", self._onFolder, wx.ID_ANY), ("關閉", None, wx.ID_CANCEL)):
			b = wx.Button(self, bid, label)
			if fn:
				b.Bind(wx.EVT_BUTTON, fn)
			row.Add(b, 0, wx.RIGHT, 8)
		sizer.Add(row, 0, wx.ALL | wx.ALIGN_RIGHT, 8)
		self.SetSizerAndFit(sizer)
		self.CentreOnScreen()
		box.SetFocus()

	def _onCopy(self, evt):
		ok = False
		if wx.TheClipboard.Open():
			try:
				ok = wx.TheClipboard.SetData(wx.TextDataObject(self.text))
				wx.TheClipboard.Flush()  # 關掉大字顯示以後還貼得上
			finally:
				wx.TheClipboard.Close()
		wx.MessageBox("已經複製，可以貼上了。" if ok else "複製失敗，請再按一次。", "大字顯示",
			wx.ICON_INFORMATION if ok else wx.ICON_WARNING, self)

	def _onFolder(self, evt):
		subprocess.Popen(["explorer.exe", "/select,", self.logFile])
