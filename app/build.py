"""打包獨立版：PyInstaller 做成一個資料夾（不用安裝 Python），再壓成 zip。

用法（在 app 資料夾）：.venv\\Scripts\\python build.py
輸出：dist\\LargePrint\\（LargePrint.exe 和附帶的檔案）、dist\\LargePrint-<版本>.zip

用資料夾（--onedir）不用單一 exe（--onefile）：單一 exe 每次開都要先解壓縮到暫存資料夾，比較慢，
也比較容易被防毒軟體誤判。
"""

import os
import shutil
import subprocess
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PKG = os.path.join(ROOT, "globalPlugins", "largePrint")
sys.path.insert(0, HERE)
from version import VERSION  # noqa: E402

NAME = "LargePrint"
DIST = os.path.join(HERE, "dist")
BUILD = os.path.join(HERE, "build")


def makeIcon(path):
	"""工作列、exe 的圖示：黑底黃字「大」（跟通知區的圖示一樣）。"""
	import wx

	app = wx.App(False)  # 畫圖要先有 wx.App
	size = 256
	bmp = wx.Bitmap(size, size)
	dc = wx.MemoryDC(bmp)
	dc.SetBackground(wx.Brush(wx.Colour(0, 0, 0)))
	dc.Clear()
	dc.SetTextForeground(wx.Colour(255, 255, 0))
	dc.SetFont(wx.Font(wx.FontInfo(wx.Size(0, int(size * 0.92))).FaceName("Microsoft JhengHei").Bold()))
	w, h = dc.GetTextExtent("大")
	dc.DrawText("大", (size - w) // 2, (size - h) // 2)
	dc.SelectObject(wx.NullBitmap)
	png = path + ".png"
	bmp.SaveFile(png, wx.BITMAP_TYPE_PNG)
	# ICO 檔裡直接放一張 256×256 的 PNG（Windows Vista 以後都看得懂）
	data = open(png, "rb").read()
	os.remove(png)
	import struct

	header = struct.pack("<HHH", 0, 1, 1)
	entry = struct.pack("<BBBBHHII", 0, 0, 0, 0, 1, 32, len(data), 6 + 16)
	with open(path, "wb") as f:
		f.write(header + entry + data)
	app.Destroy()


def wxCatalog():
	import wx

	return os.path.join(os.path.dirname(wx.__file__), "locale", "zh_TW", "LC_MESSAGES", "wxstd.mo")


def main():
	for d in (DIST, BUILD):
		shutil.rmtree(d, ignore_errors=True)
	os.makedirs(BUILD)
	if not os.path.exists(os.path.join(HERE, "math", "draw.html")):
		sys.exit("沒有 app\\math：先執行 getmath.py")
	icon = os.path.join(BUILD, "LargePrint.ico")
	makeIcon(icon)
	sep = os.pathsep
	zh = os.path.join(PKG, "core", "zhuyin")
	args = [
		sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed", "--onedir",
		"--name", NAME, "--icon", icon,
		"--distpath", DIST, "--workpath", BUILD, "--specpath", BUILD,
		"--paths", PKG,
		# 注音的字型和資料、翻譯檔（core/zhuyin 用 __file__ 找資料，要放在一樣的相對位置）
		"--add-data", f"{zh}{sep}core/zhuyin",
		"--add-data", f"{os.path.join(ROOT, 'locale', 'zh_TW', 'LC_MESSAGES', 'nvda.mo')}{sep}locale/zh_TW/LC_MESSAGES",
		# wx 自己的對話框按鈕（確定、取消）的中文翻譯（largeprint_app.useWxChinese）
		"--add-data", f"{wxCatalog()}{sep}wx/locale/zh_TW/LC_MESSAGES",
		# comtypes 執行時才產生的 UIA、SAPI 包裝，先產生好一起帶著
		"--collect-submodules", "comtypes.gen",
		# 數學式：MathJax、MathCAT（getmath.py 準備的）
		"--add-data", f"{os.path.join(HERE, 'math')}{sep}math",
		"--add-data", f"{os.path.join(HERE, 'licenses')}{sep}licenses",
		# EQ 欄位：LaTeX 轉 MathML（符號表是資料檔）
		"--collect-data", "latex2mathml",
		"--hidden-import", "wx.html2",
		# 畫數學式的 WebView2：執行時才載入，PyInstaller 找不到，要自己帶
		"--add-binary", f"{os.path.join(os.path.dirname(wxCatalog()), *[os.pardir] * 3, 'WebView2Loader.dll')}{sep}wx",
		"--hidden-import", "core.frame", "--hidden-import", "core.settingsui",
		os.path.join(HERE, "largeprint_app.py"),
	]
	subprocess.check_call(args, cwd=HERE)
	out = os.path.join(DIST, NAME)
	# 使用說明、授權
	shutil.copy(os.path.join(HERE, "說明.txt"), os.path.join(out, "說明.txt"))
	shutil.copy(os.path.join(ROOT, "LICENSE"), os.path.join(out, "LICENSE.txt"))
	# 壓縮：zip 裡是 LargePrint\ 整個資料夾
	beta = "Beta-" if "-" in VERSION else ""  # 為什麼要分：見 updater.ASSETS
	zpath = os.path.join(DIST, f"{beta}{NAME}-{VERSION}.zip")
	with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
		for base, _dirs, files in os.walk(out):
			for fn in files:
				full = os.path.join(base, fn)
				z.write(full, os.path.relpath(full, DIST).replace(os.sep, "/"))
	print("done:", zpath, round(os.path.getsize(zpath) / 1e6, 1), "MB")


if __name__ == "__main__":
	main()
