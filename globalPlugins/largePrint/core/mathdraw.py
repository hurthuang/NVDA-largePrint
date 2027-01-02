"""把數學式（MathML）畫成圖：看不見的 WebView2 跑 MathJax，畫好傳回 PNG。

第一次用到才打開（約 0.6 秒），之後一個不到 0.05 秒；一段時間沒用就關掉，不佔記憶體。
畫不出來（沒有 WebView2、檔案不見、太久沒回應）：picture() 傳回 None，大字改顯示念法的文字。
"""

import base64
import io
import json
import logging
import os
import pathlib
import time

import wx

log = logging.getLogger("largePrint.mathdraw")
WAIT = "wait"  # 正在畫
TIMEOUT_MS = 15000
PATIENCE_MS = 1000  # 第一個約 0.7 秒，平常不會等到
IDLE_MS = 10 * 60 * 1000
SCRIPT = 0.85  # 次方、下標的大小（MathJax 預設 0.71，低視力看不清楚）


RETRY_S = 30  # 畫太久（電腦正在忙）先顯示文字，過這麼久再試
GIVE_UP = 3  # 連續失敗幾次就不再試


class Painter:
	def __init__(self, onDone, folder):
		self.onDone = onDone  # 畫好一個（或畫不出來）就叫
		self.folder = folder  # draw.html、mathjax 在哪裡
		self._pics = {}  # 要畫的 → wx.Bitmap、None（畫不出來）、WAIT
		self._queue = []
		self._now = None  # 正在畫的
		self._frame = self._view = None
		self._ready = self._broken = False
		self._fails, self._rest = 0, 0  # 連續失敗幾次；什麼時候以後才再試
		self._timer = None
		self._idle = None
		self._waiting, self._since, self._late_timer = None, 0, None
		self._n = 0

	def pictures(self, maths, px, colour, maxW, maxH, bold=False):
		"""一行裡的好幾個數學式：每個的圖（None＝畫不出來），或 WAIT（還有沒畫好的）。"""
		if self._broken or time.monotonic() < self._rest:
			return [None] * len(maths)
		keys = [(m, px, colour, maxW, maxH, bool(bold)) for m in maths]
		todo = [k for k in dict.fromkeys(keys) if self._pics.get(k, WAIT) is WAIT]
		if not todo:
			return [self._pics[k] for k in keys]
		if len(self._pics) > 200:
			self._pics = {k: v for k, v in self._pics.items() if k in keys or k == self._now}
		for k in [k for k, v in self._pics.items() if v is WAIT and k not in todo and k != self._now]:
			del self._pics[k]
		for k in todo:
			self._pics[k] = WAIT
		self._queue = [k for k in reversed(todo) if k != self._now]
		self._next()
		return [self._ok(k) for k in keys] if self._late(keys) else WAIT

	def _ok(self, key):
		pic = self._pics.get(key)
		return None if pic is WAIT else pic

	def _late(self, keys):
		"""同一行等超過 PATIENCE_MS 還沒畫好：先顯示念法的文字，不要一直停在上一行。畫好會再換成圖。"""
		if keys != self._waiting:
			self._waiting, self._since = keys, time.monotonic()
			self._stop("_late_timer")
			self._late_timer = wx.CallLater(PATIENCE_MS + 30, self.onDone)
			return False
		return time.monotonic() - self._since > PATIENCE_MS / 1000

	def picture(self, mathml, px, colour, maxW, maxH, bold=False):
		"""wx.Bitmap（背景透明）、WAIT，或 None。太寬太高就縮到放得下（圖的 fit 是縮成幾倍）。"""
		if self._broken or time.monotonic() < self._rest:
			return None
		key = (mathml, px, colour, maxW, maxH, bool(bold))
		if key not in self._pics:
			if len(self._pics) > 60:
				self._pics = {k: v for k, v in self._pics.items() if v is WAIT}
			self._pics[key] = WAIT
			self._queue = [key]  # 只畫最新的；還沒畫的舊要求丟掉
			for k in [k for k, v in self._pics.items() if v is WAIT and k != key and k != self._now]:
				del self._pics[k]
			self._next()
		pic = self._pics.get(key)
		return None if pic is WAIT and self._late([key]) else pic

	def _open(self):
		import wx.html2 as html2

		page = os.path.join(self.folder, "draw.html")
		if not os.path.exists(page) or not html2.WebView.IsBackendAvailable(html2.WebViewBackendEdge):
			raise RuntimeError("no WebView2 or draw.html")
		self._frame = wx.Frame(None)
		self._view = html2.WebView.New(self._frame, backend=html2.WebViewBackendEdge)
		self._view.Bind(html2.EVT_WEBVIEW_LOADED, self._onLoaded)
		self._view.Bind(html2.EVT_WEBVIEW_ERROR, lambda e: self._fail("page: " + e.GetString()))
		self._view.Bind(html2.EVT_WEBVIEW_SCRIPT_MESSAGE_RECEIVED, self._onMessage)
		self._view.LoadURL(pathlib.Path(page).as_uri())

	def _onLoaded(self, evt):
		if not self._ready and self._view and evt.GetURL().startswith("file:"):
			self._ready = True
			self._view.AddScriptMessageHandler("lp")
			self._send()

	def _next(self):
		if self._now is not None or not self._queue:
			return
		self._now = self._queue.pop()
		self._stop("_idle")
		self._timer = wx.CallLater(TIMEOUT_MS, self._fail, "timeout")
		if self._view is None:
			try:
				self._open()
			except Exception as e:
				wx.CallAfter(self._fail, repr(e))
		elif self._ready:
			self._send()

	def _send(self):
		if self._now is None:
			return
		mathml, px, colour, maxW, maxH, bold = self._now
		self._n += 1
		args = (self._n, mathml, px, colour, maxW, maxH, SCRIPT, 30 if bold else 14)
		self._view.RunScriptAsync("go(%s)" % ",".join(json.dumps(a) for a in args))

	def _onMessage(self, evt):
		try:
			d = json.loads(evt.GetString())
		except ValueError:
			return
		if self._now is None or d.get("id") != self._n:
			return
		bmp = None
		if d.get("png"):
			img = wx.Image(io.BytesIO(base64.b64decode(d["png"].split(",")[1])), wx.BITMAP_TYPE_PNG)
			bmp = wx.Bitmap(img) if img.IsOk() else None
			if bmp:
				bmp.fit = d.get("fit", 1)  # 小於 1：放不下，縮小了
				bmp.depth = round(d.get("depth", 0))  # 基線以下多高：跟文字排在一行時對齊用
		else:
			log.info("cannot draw math: %s", d.get("error"))
		self._done(bmp)

	def _done(self, bmp):
		self._stop("_timer")
		key, self._now = self._now, None
		self._fails = 0
		if key is not None:
			self._pics[key] = bmp
		self._idle = wx.CallLater(IDLE_MS, self._close)
		self._next()
		self.onDone()

	def _fail(self, why):
		"""畫不出來：先顯示文字。太久沒畫好可能只是電腦忙，過一下再試；其他原因或一直失敗，這次執行都顯示文字。"""
		if self._broken:
			return
		self._fails += 1
		self._broken = why != "timeout" or self._fails >= GIVE_UP
		self._rest = time.monotonic() + RETRY_S
		log.warning("math drawing not available: %s%s", why, "" if self._broken else " (will try again)")
		self._close()
		self._pics, self._queue, self._now = {}, [], None
		self.onDone()

	def _stop(self, name):
		t = getattr(self, name)
		if t is not None:
			t.Stop()
			setattr(self, name, None)

	def _close(self):
		self._stop("_timer")
		self._stop("_late_timer")
		self._stop("_idle")
		if self._frame:
			self._frame.Destroy()
		self._frame = self._view = None
		self._ready = False

	def close(self):
		self._broken = True
		self._close()
