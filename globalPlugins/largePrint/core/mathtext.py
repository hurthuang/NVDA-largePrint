# 大字裡的數學式：一行字裡哪幾段是數學式（字是念法，另外記著 MathML），
# 排版時每個數學式當成一個很寬的字，跟其他的字一起斷行。不能 import NVDA 的東西。

import bisect

_FIRST = 0xF0000  # 排版用的代號：第幾個數學式（私用區第 15 平面，一般的字不會用到）
MAX = 60  # 一行最多畫幾個


class MathText(str):
	"""整段就是一個數學式：字是念法，mathml 是用來畫的。跟一般的一則字一樣放進紀錄。"""

	def __new__(cls, speech, mathml):
		self = super().__new__(cls, speech)
		self.mathml = mathml
		return self


class MathLine(str):
	"""文字夾數學式。spans：[(從第幾個字, 到第幾個字, MathML)]，照順序、不重疊。
	用「上標」「下標」格式打的字（x²）也放在這裡：念法是「的平方」，第三個是原本的樣子 ((字, 1 上標／-1 下標／0), …)。"""

	def __new__(cls, text, spans):
		self = super().__new__(cls, text)
		self.spans = list(spans)
		return self


def make(text, spans):
	"""spans 裡的數學式放進 text：整段只有一個數學式是 MathText，沒有就是原本的字。"""
	spans = [(a, b, m) for a, b, m in spans if m and a < b <= len(text)]
	if sum(not isScript(m) for _a, _b, m in spans) > MAX:
		spans = [s for s in spans if isScript(s[2])]
	if not spans:
		return str(text)
	if len(spans) == 1 and not isScript(spans[0][2]) and not (text[: spans[0][0]] + text[spans[0][1] :]).strip():
		return MathText(text, spans[0][2])
	return MathLine(text, spans)


def isScript(payload):
	return isinstance(payload, tuple)


def spansOf(text):
	if isinstance(text, MathLine):
		return text.spans
	if isinstance(text, MathText):
		a = len(text) - len(text.lstrip())
		return [(a, len(text.rstrip()), text.mathml)]
	return []


def insert(text, at, s):
	"""在第 at 個字插進 s（組字中的字）；插在數學式中間時，那個數學式改顯示念法。"""
	out = []
	for a, b, m in spansOf(text):
		if b <= at:
			out.append((a, b, m))
		elif a >= at:
			out.append((a + len(s), b + len(s), m))
	return make(text[:at] + s + text[at:], out)


class Flow:
	"""排版用：數學式換成代號的字串 disp，和原文位置的對照。pics：每個數學式的圖，None＝畫不出來，照念法的文字。"""

	def __init__(self, text, pics):
		self.pics = {}
		self._said = {}  # 代號 → 念法
		out, self._pos = [], []  # _pos：disp 每個字在原文的位置
		p = 0
		for i, ((a, b, m), pic) in enumerate(zip(spansOf(text), pics)):
			if pic is None:
				continue
			self._add(out, text, p, a)
			ch = chr(_FIRST + i)
			# 算式的圖兩邊自己有留空：跟中文、標點之間不用再空一格（念法要空，不然會黏在一起）
			while not isScript(m) and out and out[-1] == " " and (len(out) < 2 or not _latin(out[-2])):
				out.pop()
				self._pos.pop()
			out.append(ch)
			self._pos.append(a)
			self.pics[ch] = pic
			self._said[ch] = text[a:b].strip()
			p = b
			n = p
			while n < len(text) and text[n] == " ":
				n += 1
			if not isScript(m) and n < len(text) and not _latin(text[n]):
				p = n
		self._add(out, text, p, len(text))
		self.disp = "".join(out)
		self._len = len(text)

	def _add(self, out, text, a, b):
		for i in range(a, b):
			ch = text[i]
			# 算式旁邊的字常用一個全形空白隔開，Word 裡排得窄，放大後太寬：只佔半個字。連續好幾個的（作答的括號）照舊
			if ch == "\u3000" and not text[max(i - 1, 0) : i].isspace() and not text[i + 1 : i + 2].isspace():
				ch = "\u2002"
			out.append(ch)
		self._pos.extend(range(a, b))

	def spoken(self, line):
		"""排好的一行要怎麼念：數學式的代號換回念法，前後空一格才不會跟旁邊的字黏在一起。"""
		out = []
		for ch in line:
			said = self._said.get(ch)
			out.append(" %s " % said if said else " " if ch == "\u2002" else ch)
		return "".join(out)

	def toDisp(self, offset):
		"""原文第 offset 個字 → disp 的位置；在數學式裡面的算那個數學式。"""
		if offset >= self._len:
			return len(self.disp)
		i = bisect.bisect_right(self._pos, offset) - 1
		if i < 0:
			return 0
		if self._pos[i] != offset and self.disp[i] not in self.pics:
			return i + 1  # 拿掉的空白
		return i


def _latin(ch):
	return ch.isascii() and ch.isalnum()


class Measure:
	"""跟 dc 一樣量字，數學式量它的圖。"""

	def __init__(self, dc, pics):
		self.dc, self.pics = dc, pics

	def runs(self, s):
		"""切成 [(字, 圖或 None)]"""
		out, start = [], 0
		for i, ch in enumerate(s):
			if ch in self.pics:
				if i > start:
					out.append((s[start:i], None))
				out.append((ch, self.pics[ch]))
				start = i + 1
		if start < len(s):
			out.append((s[start:], None))
		return out

	def GetTextExtent(self, s):
		w, h = 0, self.dc.GetTextExtent("國")[1]
		for t, pic in self.runs(s):
			w += pic.GetWidth() if pic else self.dc.GetTextExtent(t)[0]
		return w, h


def lineMetrics(line, pics, textH, descent, lineH):
	"""這一行的 (高, 字的上緣在這一行裡多低)。圖的 depth：基線以下多高。"""
	up, down = textH - descent, descent
	for ch in line:
		pic = pics.get(ch)
		if pic:
			up = max(up, pic.GetHeight() - pic.depth)
			down = max(down, pic.depth)
	return max(lineH, up + down + lineH - textH), up - (textH - descent)


def paginate(heights, room):
	"""每一頁從第幾行開始。一行比一頁還高時自己一頁。"""
	starts, used = [0], 0
	for i, h in enumerate(heights):
		if i > starts[-1] and used + h > room:
			starts.append(i)
			used = 0
		used += h
	return starts
