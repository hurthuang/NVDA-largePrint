# 自動更新：查 GitHub 上 LargePrint 的新版（正式版只通知正式版，測試版兩種都通知），下載 zip、核對 sha256、解壓縮，
# 等這個程式結束後用 robocopy 把新檔案蓋到現在的資料夾，再重新開啟。設定在 %APPDATA%，不受影響。

import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import zipfile

log = logging.getLogger("largePrint.app")

REPO = "hurthuang/LargePrint"
API = f"https://api.github.com/repos/{REPO}/releases?per_page=20"
PAGE = f"https://github.com/{REPO}/releases"
CHECK_EVERY = 24 * 3600
# 測試版的檔名是 Beta-LargePrint-…：0.2.2 以前的更新程式不分正式、測試，但只認 LargePrint- 開頭，這樣就不會通知
ASSETS = ("LargePrint-", "Beta-LargePrint-")
UA = "LargePrint-app-updater"


def versionKey(v):
	"""「0.1.0-test」「v0.2.0」→ 可以比大小的值：數字一樣時，正式版比測試版新。"""
	m = re.match(r"v?(\d+(?:\.\d+)*)(?:-(.+))?$", v.strip())
	if not m:
		return None
	nums = tuple(int(x) for x in m.group(1).split("."))
	nums += (0,) * (4 - len(nums))
	return nums, 0 if m.group(2) else 1, m.group(2) or ""


def _get(url, timeout=20):
	req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/vnd.github+json"})
	return urllib.request.urlopen(req, timeout=timeout)


def latest(current):
	"""比 current 新的最新一版：{"version", "url"（下載 zip）, "size", "sha256", "page"}；沒有新版是 None。"""
	cur = versionKey(current)
	with _get(API) as r:
		releases = json.load(r)
	best = None
	for rel in releases:
		if rel.get("draft"):
			continue
		key = versionKey(rel.get("tag_name") or "")
		if key is None or (cur is not None and key <= cur):
			continue
		if not key[1] and cur is not None and cur[1]:
			continue  # 現在用的是正式版：不通知測試版
		asset = next((a for a in rel.get("assets") or []
			if a.get("name", "").startswith(ASSETS) and a["name"].endswith(".zip")), None)
		if not asset:
			continue
		if best is None or key > best[0]:
			digest = asset.get("digest") or ""
			best = (key, {
				"version": rel["tag_name"].lstrip("v"),
				"url": asset["browser_download_url"],
				"size": asset.get("size") or 0,
				"sha256": digest[7:] if digest.startswith("sha256:") else "",
				"page": rel.get("html_url") or PAGE,
			})
	return best[1] if best else None


class State:
	"""上次查新版的時間、使用者說「先不要」的版本：存在 update.json（不放 settings.json，免得觸發重新讀設定）。"""

	def __init__(self, path):
		self.path = path
		try:
			with open(path, encoding="utf-8") as f:
				self.data = json.load(f)
		except (OSError, ValueError):
			self.data = {}

	def get(self, k, default=None):
		return self.data.get(k, default)

	def set(self, k, v):
		self.data[k] = v
		try:
			with open(self.path, "w", encoding="utf-8") as f:
				json.dump(self.data, f)
		except OSError:
			log.exception("cannot save update state")


def checkAsync(current, onDone):
	"""背景查新版；查完在背景執行緒呼叫 onDone(info 或 None, 錯誤或 None)。"""
	def run():
		try:
			onDone(latest(current), None)
		except Exception as e:
			log.info("update check failed: %s", e)
			onDone(None, e)
	threading.Thread(target=run, daemon=True).start()


def canSelfUpdate():
	"""打包版、而且資料夾可以寫（不是放在 Program Files 這類地方）才能自己換檔案。"""
	if not getattr(sys, "frozen", False):
		return False
	d = installDir()
	if not os.path.isdir(os.path.join(d, "_internal")):
		return False
	try:
		probe = os.path.join(d, ".write-test")
		with open(probe, "w") as f:
			f.write("x")
		os.remove(probe)
		return True
	except OSError:
		return False


def installDir():
	return os.path.dirname(os.path.abspath(sys.executable))


class Download:
	"""背景下載並解壓縮。progress：已下載的位元組；done：完成；error：失敗的原因；newDir：解壓好的新版資料夾。"""

	def __init__(self, info):
		self.info = info
		self.progress = 0
		self.total = info.get("size") or 0
		self.done = False
		self.error = None
		self.cancelled = False
		self.newDir = None
		self.work = os.path.join(tempfile.gettempdir(), "LargePrint-update")
		threading.Thread(target=self._run, daemon=True).start()

	def _run(self):
		try:
			shutil.rmtree(self.work, ignore_errors=True)
			os.makedirs(self.work, exist_ok=True)
			zpath = os.path.join(self.work, "update.zip")
			h = hashlib.sha256()
			with _get(self.info["url"], timeout=60) as r, open(zpath, "wb") as f:
				if not self.total:
					self.total = int(r.headers.get("Content-Length") or 0)
				while True:
					if self.cancelled:
						raise RuntimeError("cancelled")
					chunk = r.read(65536)
					if not chunk:
						break
					f.write(chunk)
					h.update(chunk)
					self.progress += len(chunk)
			if self.info.get("sha256") and h.hexdigest() != self.info["sha256"]:
				raise RuntimeError("下載的檔案不完整（sha256 不符），請再試一次")
			out = os.path.join(self.work, "new")
			with zipfile.ZipFile(zpath) as z:
				z.extractall(out)
			exe = os.path.join(out, "LargePrint", "LargePrint.exe")
			if not os.path.exists(exe):
				raise RuntimeError("下載的檔案裡沒有 LargePrint.exe")
			self.newDir = os.path.dirname(exe)
		except Exception as e:
			if not self.cancelled:
				log.exception("update download failed")
				self.error = str(e) or type(e).__name__
		finally:
			self.done = True


def install(newDir):
	"""寫一個小批次檔：等這個程式結束，把新版蓋到現在的資料夾（多的舊檔刪掉），再開新版。呼叫後要馬上結束程式。"""
	target = installDir()
	exe = os.path.join(target, "LargePrint.exe")
	work = os.path.dirname(os.path.dirname(newDir))
	bat = os.path.join(work, "update.bat")
	logFile = os.path.join(work, "update.log")
	pid = os.getpid()
	lines = [
		"@echo off",
		"chcp 65001 >nul",
		":wait",
		f'tasklist /FI "PID eq {pid}" /NH | find "{pid}" >nul && (ping -n 2 127.0.0.1 >nul & goto wait)',
		# 外層只覆蓋不刪（資料夾可能被解壓縮到桌面這類放著別的檔案的地方）；
		# _internal 是程式自己的，跟新版一模一樣（舊版多的檔案刪掉）
		f'robocopy "{newDir}" "{target}" /E /XD _internal /R:10 /W:1 /NP /NFL /NDL > "{logFile}"',
		f'robocopy "{newDir}\\_internal" "{target}\\_internal" /MIR /R:10 /W:1 /NP /NFL /NDL >> "{logFile}"',
		f'start "" "{exe}"',
		"exit",
	]
	with open(bat, "w", encoding="utf-8", newline="\r\n") as f:
		f.write("\n".join(lines) + "\n")
	subprocess.Popen(["cmd.exe", "/c", bat], creationflags=0x08000000 | 0x00000200,  # CREATE_NO_WINDOW、NEW_PROCESS_GROUP
		close_fds=True, cwd=work)
	log.info("update installer started for %s", target)


def due(state):
	return time.time() - float(state.get("checkedAt", 0) or 0) >= CHECK_EVERY
