# 大字顯示的核心：斷行、找游標位置、整理抓到的字。不能 import NVDA 的東西（獨立 app 也用）。

import re
import unicodedata

# 不放在行首的標點（放不下時掛在上一行尾）
NO_LINE_START = set("，。、；：！？）」』〉》】,.;:!?)]}…")
TOKEN_RE = re.compile(r"[A-Za-z0-9À-ɏ'’\-]+|\s+|.", re.S)
# 跟著語音自動翻頁：在這些標點後面切開回報念到哪裡（英文標點要後面接空白，3.14、1,000 不切）
PAGE_CUT_RE = re.compile(r"[，。、；：！？…]+[」』）〉》]*|[,;:!?.]+[\"')\]]*(?=\s)|\n")


def locateCaret(text, lines, offset):
	"""原文第 offset 個字在斷好的行裡是第幾行第幾個字 (li, ci)。
	wrapText 會把空白縮成一格、拿掉行首空白，所以逐字對回原文。游標在最後面時 ci＝那一行的長度。"""
	p = 0
	for li, line in enumerate(lines):
		for ci, ch in enumerate(line):
			if ch == " ":
				while p < len(text) and not text[p].isspace():
					p += 1
				idx = p
				p += 1
				# 斷行時縮成一格的空白：後面不是空白就把整串吃掉
				if not (ci + 1 < len(line) and line[ci + 1] == " "):
					while p < len(text) and text[p].isspace() and text[p] != "\n":
						p += 1
			else:
				idx = text.find(ch, p)
				if idx < 0:
					return None
				p = idx + 1
			if idx >= offset or (ch == " " and p > offset):
				return li, ci
		# 游標在這一行最後面（後面還有別行）：畫在行尾
		if li + 1 < len(lines):
			j = p
			while j < len(text) and text[j].isspace():
				j += 1
			if offset < j:
				return li, len(line)
	if not lines:
		return None
	return len(lines) - 1, len(lines[-1])


def wrapText(dc, text, maxWidth, keepSpaces=False):
	"""中文逐字、英文以字為單位斷行。keepSpaces：編輯區照原文保留每一個空白（游標才對得上）。"""
	lines = []
	for para in text.split("\n"):
		line, lineW = "", 0
		first = True
		for tok in TOKEN_RE.findall(para):
			if tok.isspace():
				if keepSpaces:
					if not line and not first:
						continue  # 斷行處的空白不放到下一行開頭
					tok = tok.replace("\t", " ")  # Tab 換成空白；全形空白照留（候選字之間）
				else:
					if not line:
						continue
					tok = " "
			first = False
			w = dc.GetTextExtent(tok)[0]
			if lineW + w <= maxWidth or not line:
				if w > maxWidth and len(tok) > 1:
					# 單一個很長的英文字：逐字拆
					for ch in tok:
						cw = dc.GetTextExtent(ch)[0]
						if lineW + cw > maxWidth and line:
							lines.append(line)
							line, lineW = "", 0
						line += ch
						lineW += cw
					continue
				line += tok
				lineW += w
			elif tok in NO_LINE_START:
				line += tok
				lines.append(line)
				line, lineW = "", 0
			else:
				lines.append(line.rstrip())
				if tok.isspace():
					line, lineW = "", 0
				else:
					line, lineW = tok, w
		lines.append(line if keepSpaces else line.rstrip())
	if keepSpaces:
		# 編輯區的空白行也要顯示（游標畫在那一行）
		return lines or [""]
	while lines and not lines[-1].strip():
		lines.pop()
	return lines


# PDF 抓出來的字常是長得一樣的部首字元（⼀⼤⾏⻑），注音、念法都會錯，換回一般國字。
# 康熙部首（U+2F00～2FD5）用 NFKC 換；部首補充（U+2E80～2EF3）NFKC 大多沒有，用這張表
# （只放確定的，照 Unicode EquivalentUnifiedIdeograph）。不能整段 NFKC：全形標點會變半形。
_RADICAL_SUPPLEMENT = {
	"⺟": "母", "⺠": "民", "⺩": "王", "⺮": "竹", "⺼": "肉", "⻁": "虎", "⻃": "西", "⻄": "西",
	"⻆": "角", "⻊": "足", "⻑": "長", "⻗": "雨", "⻘": "青", "⻝": "食", "⻣": "骨", "⻤": "鬼",
	"⻱": "龜", "⺜": "日", "⺝": "月", "⺗": "心", "⺧": "牛", "⺶": "羊", "⺹": "老", "⺻": "聿",
	"⻢": "马", "⻉": "贝", "⻋": "车", "⻅": "见", "⻔": "门", "⻚": "页", "⻛": "风", "⻜": "飞",
	"⻥": "鱼", "⻦": "鸟", "⻨": "麦", "⻩": "黄", "⻬": "齐", "⻮": "齿", "⻰": "龙", "⻳": "龟",
}
_RADICAL_RE = re.compile("[⺀-⻿⼀-⿟]")
# 圖片、內嵌物件的佔位字元（U+FFFC）、零寬字元
_INVISIBLE_RE = re.compile("[￼​‌‍﻿]")


def _radical(m):
	ch = m.group(0)
	if ch in _RADICAL_SUPPLEMENT:
		return _RADICAL_SUPPLEMENT[ch]
	n = unicodedata.normalize("NFKC", ch)
	return n if len(n) == 1 else ch


def cleanText(text):
	"""從畫面抓到的字整理成要顯示的字：部首字元換回國字、拿掉看不見的字元。"""
	if not text:
		return text
	text = _INVISIBLE_RE.sub("", text)
	return _RADICAL_RE.sub(_radical, text)
