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

import wx

from mathspeech import MATH_DIR

log = logging.getLogger("largePrint.mathdraw")
WAIT = "wait"  # 正在畫
TIMEOUT_MS = 6000
IDLE_MS = 10 * 60 * 1000
SCRIPT = 0.85  # 次方、下標的大小（MathJax 預設 0.71，低視力看不清楚）


class Painter:
	def __init__(self, onDone):
		self.onDone = onDone  # 畫好一個（或畫不出來）就叫
		self._pics = {}  # 要畫的 → wx.Bitmap、None（畫不出來）、WAIT
		self._queue = []
		self._now = None  # 正在畫的
		self._frame = self._view = None
		self._ready = self._broken = False
		self._timer = None
		self._idle = None
		self._n = 0

	def picture(self, mathml, px, colour, maxW, maxH, bold=False):
		"""wx.Bitmap（背景透明）、WAIT，或 None。太寬太高就縮到放得下（圖的 fit 是縮成幾倍）。"""
		if self._broken:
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
		return self._pics.get(key)

	def _open(self):
		import wx.html2 as html2

		page = os.path.join(MATH_DIR, "draw.html")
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
		else:
			log.info("cannot draw math: %s", d.get("error"))
		self._done(bmp)

	def _done(self, bmp):
		self._stop("_timer")
		key, self._now = self._now, None
		if key is not None:
			self._pics[key] = bmp
		self._idle = wx.CallLater(IDLE_MS, self._close)
		self._next()
		self.onDone()

	def _fail(self, why):
		"""整個不能用：這次執行都改顯示文字。"""
		if self._broken:
			return
		log.warning("math drawing not available: %s", why)
		self._broken = True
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
		self._stop("_idle")
		if self._frame:
			self._frame.Destroy()
		self._frame = self._view = None
		self._ready = False

	def close(self):
		self._broken = True
		self._close()
