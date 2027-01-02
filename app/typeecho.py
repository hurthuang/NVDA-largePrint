# 邊打邊念：比較前後兩次讀到的那一段文字，決定要念什麼。不攔截鍵盤，念的是真正打進去的字。
# 這裡只管「念什麼」，不碰視窗、語音、UI Automation（測試：tests/test_typeecho.py）。
#
# 實測（微軟注音）：
# * Word：組字中的注音、國字都讀得到，選好字前就看得到國字，輸入法會回頭改前面的字；
#   游標位置偶爾慢一步（先給「游標在最前面」，下一次才對）。
# * 網頁的編輯區：按 Enter 換到空的一段時，游標還是回報在上一段，只是後面多了換行。
# * 記事本：組字中的讀不到，按 Enter 才整段出現；一次打三十幾個字以上，前面的字會先一個一個被丟出來，
#   這時還在組字（composing），先不念，等整段送出再一起念，不然會聽到很久以前打的字。
# * 按 Enter 把組好的字送出：Word、網頁的字完全沒變，所以看「按了 Enter、字沒變、也沒換行」。
# 實測（微軟倉頡，Word、網頁）：組字中的字根就是普通的國字（日 → 日月 → 明），按空白才變成打好的字；
#   只有一個字根的字（日）按空白後看起來沒變。

import re

CHAR, WORD, SENTENCE, DELETE = "char", "word", "sentence", "delete"
SYMBOL, TONE = "symbol", "tone"  # 組字中的注音符號、聲調

# 組字中的注音符號、聲調：不算打進去的字
_BOPOMOFO = re.compile("[\u3100-\u312f\u31a0-\u31bf\u02c7\u02c9\u02ca\u02cb\u02d9]")
_COMPOSING = re.compile("[\u3105-\u312f\u31a0-\u31bf\u02c7\u02c9\u02ca\u02cb\u02d9]+$")
_TONE_MARKS = {"ˉ": 1, "ˊ": 2, "ˇ": 3, "ˋ": 4, "˙": 5}
TONES = {1: "一聲", 2: "二聲", 3: "三聲", 4: "四聲", 5: "輕聲"}
_HIDDEN = re.compile("[\ufffc\u200b-\u200d\u2060\ufeff\x07]")
_END = "。？！?!，；："
_CLOSE = "」』）)\"”’"
# 一段的結尾：中文逗號、句號、分號、冒號、問號、驚嘆號（頓號不算，隔開的詞太短）；
# 英文的句點、逗點、分號、冒號後面要有空白（3.14、1,000、12:30、檔名.txt 不算）
_NEED_SPACE = ".,;:"
_SENTENCE_END = re.compile("[" + _END + "]+[" + re.escape(_CLOSE) + "]*|[.,;:]+[" + re.escape(_CLOSE) + "]*(?=\\s)|\n")
_WORD_AT_END = re.compile(r"[A-Za-z0-9\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u024f'’\-]+$")
_WORD_CHAR = re.compile(r"[A-Za-z0-9\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u024f'’\-]")
_RUN = re.compile(r"([A-Za-z0-9\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u024f'’\-]+)|[^A-Za-z0-9\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u024f'’\-]+")
_LATIN = re.compile(r"[A-Za-z0-9\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u024f]")

# 單獨打一個標點時念名稱（語音自己不念標點）
NAMES = {
	"，": "逗號", "。": "句號", "、": "頓號", "；": "分號", "：": "冒號", "？": "問號", "！": "驚嘆號",
	"「": "上引號", "」": "下引號", "『": "上雙引號", "』": "下雙引號", "（": "左括號", "）": "右括號",
	"《": "左書名號", "》": "右書名號", "〈": "左篇名號", "〉": "右篇名號", "【": "左方括號", "】": "右方括號",
	"…": "刪節號", "—": "破折號", "～": "波浪號", "·": "間隔號",
	",": "逗點", ".": "點", ";": "分號", ":": "冒號", "?": "問號", "!": "驚嘆號", "'": "撇號", "’": "撇號",
	'"': "引號", "“": "上引號", "”": "下引號", "(": "左括號", ")": "右括號", "[": "左方括號", "]": "右方括號",
	"{": "左大括號", "}": "右大括號", "<": "小於", ">": "大於", "=": "等於", "+": "加號", "-": "減號",
	"*": "星號", "/": "斜線", "\\": "反斜線", "_": "底線", "@": "小老鼠", "#": "井號", "$": "錢號", "%": "百分號",
	"&": "and 符號", "^": "次方符號", "~": "波浪號", "|": "直線", "`": "反引號",
	"＜": "小於", "＞": "大於", "＝": "等於", "＋": "加號", "－": "減號", "−": "減號", "×": "乘號", "÷": "除號", "±": "正負號",
	"≤": "小於等於", "≥": "大於等於", "≦": "小於等於", "≧": "大於等於", "≠": "不等於", "：": "冒號", "／": "斜線", "｜": "直線", "│": "直線",
	"∣": "直線", "′": "撇", "″": "雙撇", "□": "方框", "■": "實心方框", "△": "三角形", "▲": "實心三角形", "○": "圓圈", "●": "實心圓圈",
	"◎": "雙圓圈", "★": "實心星號", "☆": "空心星號", "※": "米字號", "→": "右箭頭", "←": "左箭頭", "↑": "上箭頭", "↓": "下箭頭",
	"⇒": "右雙箭頭", "‧": "間隔號", "•": "項目符號", "．": "點", "〔": "左方括號", "〕": "右方括號", "［": "左方括號", "］": "右方括號",
	"｛": "左大括號", "｝": "右大括號", "–": "連接號", "~": "波浪號", "％": "百分號",
	" ": "空白", "\u3000": "空白", "\u00a0": "空白", "\t": "定位", "\n": "換行",
}
PASTE_LIMIT = 20  # 沒在組字卻一次多出這麼多字：貼上、自動完成，不念
COMMIT = 0.25  # 按了 Enter（倉頡：空白）之後這麼久字都沒變：是把組好的字送出，不是換行
ROOTS = frozenset("日月金木水火土竹戈十大中一弓人心手口尸廿山女田難卜重Z")  # 倉頡字根
_HAN = re.compile("[\u3400-\u9fff\uf900-\ufaff\U00020000-\U0003ffff]")
SETTLE = 0.3  # 游標跟字對不上時，等這麼久還是對不上才照原樣比


def clean(s):
	s = (s or "").replace("\r\n", "\n").replace("\r", "\n").replace("\v", "\n").replace("\u00a0", " ")
	return _HIDDEN.sub("", _BOPOMOFO.sub("", s))


def spell(s):
	"""一次打出來的字念成什麼：國字連著念，英文、數字逐字母，單獨的標點念名稱。"""
	out = []
	alone = not any(c.isalnum() for c in s)
	for c in s:
		if _LATIN.match(c):
			out.append(f" {c} ")
		elif c in NAMES:
			out.append(f" {NAMES[c]} " if alone or c in " \t" and len(s) == 1 else c)
		else:
			out.append(c)
	return re.sub(" +", " ", "".join(out)).strip()


def lastSentence(before):
	"""before 最後面那一句（含句尾的標點）；最後面沒有句尾標點就是還沒打完的那一截。"""
	body = before.rstrip()
	start = 0
	for m in _SENTENCE_END.finditer(before):
		if m.end() < len(body):
			start = m.end()
	return body[start:].strip()


def _bare(s):
	return "".join(c for c in s if c.isalnum())


class TypeEcho:
	"""update() 每次讀到游標那一段就叫一次，回傳要念的 [(種類, 字)]。"""

	def __init__(self):
		self.reset()

	def reset(self):
		self._id = None
		self._full = ""
		self._caret = 0
		self._newline = False  # 游標後面緊接著換行
		self._symbols = ""  # 游標前面組字中的注音
		self._oddAt = None
		self._held = False  # 剛剛在組字：送出來的可能很長，不當成貼上
		self._roots = ""  # 游標前面組字中的倉頡字根
		self._raw = None  # 上一次讀到的（前, 後），含字根
		self._spaceDone = self._enterDone = 0.0  # 處理過的空白、Enter（按下的時間）
		self._enterAt = 0.0
		self._letters = False
		self._batch = None  # 還沒按 Enter 送出的字：(從第幾個字開始, 後面還有幾個字)
		self._said = ""  # 上一次整段念過的（記事本送出的一整段），接著的「打完一句」一樣就不再念

	def state(self):
		"""目前當基準的（哪個輸入框, 整段的字, 游標）；update 之後有變就是這次的改變已經算進去了。"""
		return self._id, self._full, self._caret

	def update(self, para, now, composing=False, enter=False, erase=False, nav=False, paste=False,
			chars=True, sentences=True, symbols=False, letters=False, tones=True, tone=None, roots=False,
			spaceAt=0.0, enterAt=0.0):
		"""para：(哪個輸入框, 游標前面的字, 游標後面的字)。composing：在組字、而且組字中的字讀不到。
		enter、erase、nav、paste：剛剛按過 Enter、Backspace／Delete、方向鍵或滑鼠、貼上或復原。
		symbols：念組字中的注音（要讀得到組字的程式：Word、Edge）；letters：英文逐字母念；
		tones：念注音時也念聲調；
		tone：剛剛按的聲調鍵 1～5，沒按是 None。
		roots：現在用倉頡打中文。spaceAt、enterAt：最近一次按空白、Enter 的時間（跟 now 同一個時鐘），沒按是 0。"""
		oldRoots = self._roots
		other = nav or paste or composing or para[0] != self._id
		if composing:
			pass  # 讀不到組字：等送出
		elif roots and not other and not self._held:  # _held：剛送出來的是打好的字，不是字根
			para = self._splitRoots(para, now, spaceAt)
		else:
			self._roots, self._raw = "", (clean(para[1]), clean(para[2]))
		if roots:
			enterAt = 0.0  # 倉頡按空白就送出了，Enter 一定是換行
		if not tones:
			tone = None
		old, moved = self._symbols, nav or paste or composing or para[0] != self._id
		m = _COMPOSING.search(para[1] or "")
		if m or not _BOPOMOFO.search(para[2] or ""):  # 注音跑到後面：游標還沒跟上，等下一次
			self._symbols = m.group(0) if m else ""
		now_ = self._symbols
		self._letters = letters
		out = self._text(para, now, composing, enter, erase, nav, paste, chars, sentences, enterAt)
		if roots:
			self._batch = None
		if not symbols or moved:
			return out
		if self._roots != oldRoots:
			if self._roots.startswith(oldRoots) and not out:
				out.append((SYMBOL, " ".join(self._roots[len(oldRoots):])))
			elif not oldRoots.startswith(self._roots) or out and self._roots:
				out.append((SYMBOL, " ".join(self._roots)))
			elif erase and not out:
				out.append((SYMBOL, "刪除 " + " ".join(oldRoots[len(self._roots):])))
			return out
		if old and tone and any(k == CHAR for k, _t in out) and not _TONE_MARKS.keys() & set(old):
			out = [(TONE, TONES[tone])] + out  # 按了聲調就直接成字，看不到聲調符號
		elif old and tone and not chars and not now_ and not erase and not out:
			out = [(TONE, TONES[tone])]
		if not tones:
			old, now_ = ("".join(c for c in s if c not in _TONE_MARKS) for s in (old, now_))
		gone = [c for c in old if c not in now_]
		new = [c for c in now_ if c not in old] if not out else list(now_)
		if new:
			out.append((SYMBOL, " ".join(TONES[_TONE_MARKS[c]] if c in _TONE_MARKS else c for c in new)))
		elif gone and erase and not out:
			out.append((SYMBOL, "刪除 " + " ".join(TONES[_TONE_MARKS[c]] if c in _TONE_MARKS else c for c in gone)))
		return out

	def _splitRoots(self, para, now, spaceAt):
		"""把游標前面組字中的倉頡字根拿掉（記在 _roots），剩下的才是打好的字。"""
		before, after = clean(para[1]), clean(para[2])
		old, oldAfter = self._raw
		grown = len(after) - len(oldAfter)
		if grown > 0 and after.endswith(oldAfter):
			if before != old:
				return para  # 游標跳到前面去了：還沒跟上，等下一次
			before, after = before + after[:grown], oldAfter  # 字出來了，游標慢一步
		held = self._roots
		base = old[: len(old) - len(held)]
		if base.endswith("\n") and not before.startswith(base):
			base = ""  # 網頁：換行之後打第一個字，才換到新的一段
		space = spaceAt > self._spaceDone
		if before == old:
			if space and len(held) == 1 and now - spaceAt >= COMMIT:
				held = ""  # 只有一個字根的字（日、月）：按了空白，看起來沒變
		elif not before.startswith(base):
			held = ""
		else:
			x = before[len(base):]
			if (space and now - spaceAt >= 0.08 and len(held) == 1 and x.startswith(held) and len(x) > 1
					and ROOTS.issuperset(x[1:])):
				held = x[1:]  # 上一個字送出了，又開始打下一個字
			elif len(x) <= 5 and ROOTS.issuperset(x) and (x.startswith(held) or held.startswith(x)):
				held = x
			elif held and 1 < len(x) <= 6 and ROOTS.issuperset(x[1:]):
				held = x[1:]  # 打得快：成字和下一個字根同一次讀到
			else:
				held = ""
		if before != old or not held:
			self._spaceDone = max(self._spaceDone, spaceAt)
		self._roots, self._raw = held, (before, after)
		return para[0], before[: len(before) - len(held)], after

	def _text(self, para, now, composing, enter, erase, nav, paste, chars, sentences, enterAt=0.0):
		"""打進去的字（不管組字中的注音）。"""
		rid, before, after = para[0], clean(para[1]), clean(para[2]).rstrip("\n")
		full = before + after
		newline, self._newline = self._newline, clean(para[2]).startswith("\n")
		if rid != self._id:
			fresh = self._newline, self._symbols, self._raw, self._letters
			self.reset()
			self._id, self._full = rid, full
			self._newline, self._symbols, self._raw, self._letters = fresh
			self._enterDone = enterAt
			return []
		self._enterAt = enterAt
		if composing:
			self._held = True
			return []
		if full == self._full:
			self._oddAt = None
			self._caret = len(before)
			if nav:
				self._said = ""
			elif enter and self._newline and not newline and not after and before.strip():
				out = self._enter(before, chars, sentences)
				self._said = lastSentence(before)  # Word 接著會換到新的一段，不要再念一次
				return out
			if nav and self._batch and not self._batch[0] <= len(before) <= len(full) - self._batch[1]:
				self._batch = None  # 離開剛剛打的字了（選字時游標會在裡面移動）
			if enterAt > self._enterDone and now - enterAt >= COMMIT and not self._symbols:
				self._enterDone = enterAt
				return self._commit(full, chars, sentences)
			return []
		old = self._full
		if nav and not paste and self._batch:
			# 還沒送出時用方向鍵、滑鼠選字：換掉的是剛剛打的字，按 Enter 送出時照樣要念
			start, tail = self._batch
			if (len(full) > start + tail and full[:start] == old[:start]
					and full[len(full) - tail :] == old[len(old) - tail :]):
				return self._settle(full, keep=True)
		if nav or paste:
			return self._settle(full)
		if enter and not before.strip() and old.endswith(after):
			done = old[: len(old) - len(after)]
			self._settle(full, keep=True)
			if done.endswith("\n"):
				return []  # 網頁：換行時已經念過，現在只是換到新的一段
			return self._enter(done, chars, sentences)
		if not old.endswith(after):
			# 游標還沒跟上（Word 常這樣）：等下一次
			if self._oddAt is None:
				self._oddAt = now
			if now - self._oddAt < SETTLE:
				return []
			return self._settle(full)
		oldBefore = old[: len(old) - len(after)]
		held = self._held
		self._settle(full, keep=True)
		p = 0
		while p < len(before) and p < len(oldBefore) and before[p] == oldBefore[p]:
			p += 1
		if self._batch:
			self._batch = (self._batch[0], len(after)) if len(before) > self._batch[0] else None
		if erase and len(before) < len(oldBefore):
			gone = oldBefore[p:] if p == len(before) else oldBefore[len(before):]
			self._said = ""
			if not chars and not (self._letters and _bare(gone).isascii()):
				return []
			return [(DELETE, "刪除 " + (spell(gone) if len(gone) <= 5 else f"{len(gone)} 個字"))]
		grown = len(before) - len(oldBefore)
		if grown > 0 and p < len(oldBefore):
			ins = before[-grown:]  # 前面的字被輸入法或自動校正改了：只念新打的
		else:
			ins = before[p:]
			if grown == 0:
				# 換掉中間幾個字（選字）：只念換掉的
				s = 0
				while s < len(ins) and ins[-1 - s] == oldBefore[-1 - s]:
					s += 1
				ins = ins[: len(ins) - s]
		if not ins or (len(ins) > PASTE_LIMIT and not held):
			self._said = ""
			self._batch = None
			return []
		if held or ins.isascii():
			self._batch = None  # 記事本送出時已經整段念了；英文不用送出
		elif not self._batch and _HAN.search(ins):
			self._batch = (len(before) - len(ins), len(after))
		if grown <= 0:
			return [(CHAR, spell(ins))] if chars and (self._letters or not ins.isascii()) else []
		return self._typed(before, ins, chars, sentences, held)

	def _settle(self, full, keep=False):
		self._full = full
		self._oddAt = None
		self._held = False
		if not keep:
			self._said = ""
			self._batch = None
		return []

	def _commit(self, full, chars, sentences):
		"""按 Enter 把組好的字送出：再念一次送出的字（用句號結尾、剛剛整句念過的不重念）。"""
		batch, self._batch = self._batch, None
		text = full[batch[0] : len(full) - batch[1]].strip() if batch else ""
		if not _bare(text) or not (chars or sentences):
			return []
		if sentences and text.rstrip(_CLOSE)[-1:] in _END:
			return []
		self._said = text
		return [(SENTENCE, text)]

	def _enter(self, done, chars, sentences):
		"""換行、送出訊息：念還沒念過的最後一句（已經用句號結尾的念過了）。"""
		said, self._said = self._said, ""
		self._batch = None
		self._enterDone = max(self._enterDone, self._enterAt)  # 這次的 Enter 是換行，不是送出組字
		tail = lastSentence(done)
		if not tail:
			return []
		if _bare(tail) == _bare(said):
			return []
		if sentences:
			last = tail.rstrip(_CLOSE)[-1:]
			if last in _END or last in _NEED_SPACE and done.rstrip("\n")[-1:] == " ":
				return []  # 打標點（英文：接著打空白）時念過了
			return [(SENTENCE, tail)] if _bare(tail) else []
		return self._word(done) if chars else []

	def _word(self, before):
		m = _WORD_AT_END.search(before)
		return [(WORD, m.group(0))] if m and len(_bare(m.group(0))) > (1 if self._letters else 0) else []

	def _typed(self, before, ins, chars, sentences, held=False):
		if ins.strip(" ") == "\n":
			return self._enter(before.rstrip(" ")[:-1], chars, sentences)
		said, self._said = self._said, ""
		new = len(before) - len(ins)  # 這次打的從這裡開始
		if sentences and ins.strip(_CLOSE):  # 只打了下引號、右括號：念名稱就好，那一段念過了
			end = start = 0
			for m in _SENTENCE_END.finditer(before):
				# 英文標點要等後面的空白打出來才算
				if m.end() + (m.group(0)[0] in _NEED_SPACE) > new:
					end = m.end()
				else:
					start = m.end()
			if end:
				# 一次送出好幾段（記事本）：全部念，後面還沒打完的也接著念
				s = before[start:].strip() if held else lastSentence(before[:end] + " ")
				bare = _bare(s)
				if bare and bare != _bare(said):
					return [(SENTENCE, s + self._endName(s) if chars else s)]
				if not chars:
					return []
		return self._pieces(before, new, chars, held)

	@staticmethod
	def _endName(s):
		"""這一段最後打的標點念什麼（語音自己不念標點）。英文的句點、逗點打出來時已經念過了。"""
		names = [NAMES[c] for c in s[len(s.rstrip(_END + _CLOSE)) :] if c in NAMES]
		return " " + " ".join(names) if names else ""

	def _pieces(self, before, new, chars, held):
		"""before[new:] 是剛打的：國字、標點念出來；英文、數字打完（後面有空白、標點、國字）念整個單字，
		還沒打完的逐字母念（有開「念英文字母」才念）。"""
		letters, ins = self._letters, before[new:]
		whole = held or len(ins) > 4  # 一次出來很多字（記事本送出組字）：英文直接念單字
		out, said, silent = [], "", False  # silent：有還沒打完、沒念的單字
		for m in _RUN.finditer(before):
			run, start = m.group(0), max(m.start(), new)
			if m.end() <= new:
				continue
			if m.group(1) and _bare(run):
				if m.end() == len(before) and not whole:
					if letters:
						out.append((CHAR, spell(before[start:])))
					else:
						silent = True
				elif chars and (len(_bare(run)) > 1 or not letters or whole):
					out.append((WORD, run))
					said = run
				elif letters and start < m.end():
					out.append((CHAR, spell(before[start : m.end()])))
			elif chars:
				text = before[start : m.end()]
				if start and (_LATIN.match(before[start - 1]) or before[start - 1] in ".,;:?!") or len(text) > 1:
					text = text.strip(" ")  # 單字、英文標點後面的空白不用念
				if text:
					out.append((CHAR, spell(text)))
		# 剛打的第一個字緊接在單字後面：那個單字現在才算打完
		prev = _WORD_AT_END.search(before[:new])
		if prev and chars and _bare(prev.group(0)) and not _WORD_CHAR.match(ins[0]):
			if len(_bare(prev.group(0))) > 1 or not letters:
				out.insert(0, (WORD, prev.group(0)))
				said = prev.group(0)
		out = [(k, t) for k, t in out if t]
		if whole and out:
			out = [(CHAR, " ".join(t for _k, t in out))] if any(k == WORD for k, _t in out) else out
		if (len(ins) > 1 or said) and not silent:
			self._said = said if said and len(ins) <= 1 else ins
		return out
