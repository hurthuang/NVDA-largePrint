# 開機自動開啟：寫在目前使用者的「執行」登錄機碼（不用系統管理員權限）。
# 登錄機碼本身就是設定：有這個值就是開機會開。資料夾搬家了，開啟時把路徑改成現在的位置。

import logging
import os
import sys
import winreg

log = logging.getLogger("largePrint.app")

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE = "LargePrint"


def command():
	"""開機時要執行的指令：打包版是 LargePrint.exe；從原始碼跑是 pythonw 加這個程式。"""
	if getattr(sys, "frozen", False):
		return f'"{sys.executable}"'
	exe = sys.executable
	w = os.path.join(os.path.dirname(exe), "pythonw.exe")
	main = os.path.join(os.path.dirname(os.path.abspath(__file__)), "largeprint_app.py")
	return f'"{w if os.path.exists(w) else exe}" "{main}"'


def _read():
	try:
		with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
			return winreg.QueryValueEx(k, VALUE)[0]
	except OSError:
		return None


def enabled():
	return _read() is not None


def setEnabled(on):
	try:
		with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
			if on:
				winreg.SetValueEx(k, VALUE, 0, winreg.REG_SZ, command())
			elif _read() is not None:
				winreg.DeleteValue(k, VALUE)
		return True
	except OSError:
		log.exception("cannot change autostart")
		return False


def sync():
	"""開著自動開啟、但記的是舊位置（資料夾搬家、換新版）：改成現在這一份。"""
	cur = _read()
	if cur is not None and cur != command():
		setEnabled(True)
