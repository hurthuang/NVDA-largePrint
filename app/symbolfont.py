# Word「插入符號」插進來的字（Symbol、Wingdings 字型的 ＝ − ＋ ≤ α ∠ ①…）
#
# 舊考卷常用 Symbol 字型打負號、等號。這種字在 Word 檔裡是 <w:sym>，走 UIA 時 Word 一個字都不給
# （(−12,10) 變成 (12,10)），走物件模型時給的是左括號「(」。這裡從 WordOpenXML 查出原本是哪個字補回去。
# 說明見 docs/notes/symbolfont.md
#
# 這個檔案上半部（到 fillMissing 為止）不用 NVDA，大字顯示桌面版也用同一份：要改先改這裡再複製過去。
#
# Copyright (C) 2026-2027 hurt
# This file is covered by the GNU General Public License version 2.
import bisect
import re
import time
from xml.etree import ElementTree

# Symbol 字型 0x20～0xFE（Adobe Symbol encoding）；沒有對應的字放 \0
_SYMBOL = (
	" !∀#∃%&∋()∗+,−./0123456789:;<=>?"
	"≅ΑΒΧΔΕΦΓΗΙϑΚΛΜΝΟΠΘΡΣΤΥςΩΞΨΖ[∴]⊥_"
	"‾αβχδεφγηιϕκλμνοπθρστυϖωξψζ{|}∼\0"
	"\0\0\0\0\0\0\0\0\0\0\0\0\0\0\0\0\0\0\0\0\0\0\0\0\0\0\0\0\0\0\0\0"
	"€ϒ′≤⁄∞ƒ♣♦♥♠↔←↑→↓°±″≥×∝∂•÷≠≡≈…\0\0↵"
	"ℵℑℜ℘⊗⊕∅∩∪⊃⊇⊄⊂⊆∈∉∠∇®©™∏√⋅¬∧∨⇔⇐⇑⇒⇓"
	"◊〈®©™∑⎛⎜⎝⎡⎢⎣⎧⎨⎩⎪\0〉∫⌠⎮⌡⎞⎟⎠⎤⎥⎦⎫⎬⎭\0"
)
_FONTS = {"symbol": {0x20 + i: c for i, c in enumerate(_SYMBOL) if c != "\0"}}
# Wingdings 只收考卷會用到、意思確定的：圈號與方框、勾叉
_FONTS["wingdings"] = {
	0x6C: "●", 0x6E: "■", 0x6F: "□", 0xA1: "○", 0xA8: "□", 0xAB: "★", 0xDF: "←", 0xE0: "→", 0xE1: "↑",
	0xE2: "↓", 0xFB: "✗", 0xFC: "✓", 0xFD: "☒", 0xFE: "☑", 0x80: "⓪", 0x8B: "⓿",
}
_FONTS["wingdings"].update({0x81 + i: chr(0x2460 + i) for i in range(10)})  # ①～⑩
_FONTS["wingdings"].update({0x8C + i: chr(0x2776 + i) for i in range(10)})  # ❶～❿
_FONTS["wingdings 2"] = {0x69: "⓪", 0x50: "✓", 0x52: "☑", 0x53: "☒", 0xA3: "□"}
_FONTS["wingdings 2"].update({0x6A + i: chr(0x2460 + i) for i in range(10)})
_FONTS["wingdings 2"].update({0x75 + i: chr(0x2776 + i) for i in range(10)})

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
# 這些裡面的字不在 Range.Text 裡：圖形與文字方塊、刪除的字、物件
_SKIP = {_W + "pict", _W + "drawing", _W + "object", _W + "delText", _W + "instrText", _W + "rPr", _W + "pPr"}
_ALTERNATE = "{http://schemas.openxmlformats.org/markup-compatibility/2006}AlternateContent"
CACHE_SECONDS = 30


def symbolChar(font, code):
	"""<w:sym> 的字型與代碼 → 一般字元；不認得回空字串"""
	n = int(code, 16)
	table = _FONTS.get(font.strip().lower())
	if table and (0xF000 <= n <= 0xF0FF or n < 0x100):
		return table.get(n & 0xFF, "")
	if 0xE000 <= n <= 0xF8FF or n < 0x20:
		return ""
	return chr(n)


def parens(xml):
	"""WordOpenXML → 依序列出 Range.Text 裡每個「(」原本是什麼：真的左括號是 None，符號是那個字（不認得是空字串）"""
	m = re.search(r"<w:document[ >].*?</w:document>", xml, re.S)
	if not m or "<w:sym " not in m.group():
		return []
	out, depth = [], []  # depth：巢狀欄位，True＝還在欄位碼裡

	def walk(e):
		if e.tag in _SKIP or e.tag == _ALTERNATE:
			return
		if e.tag == _W + "fldChar":
			kind = e.get(_W + "fldCharType")
			if kind == "begin":
				depth.append(True)
			elif kind == "separate" and depth:
				depth[-1] = False
			elif kind == "end" and depth:
				depth.pop()
		elif any(depth):
			pass
		elif e.tag == _W + "sym":
			out.append(symbolChar(e.get(_W + "font", ""), e.get(_W + "char", "0")))
		elif e.tag in (_W + "t", _M + "t"):
			out.extend([None] * (e.text or "").count("("))
		for child in e:
			walk(child)

	walk(ElementTree.fromstring(m.group()))
	return out


def _plain(text):
	"""比對用：(字, 在 text 裡的位置)；控制字元不算，不斷行連字號當連字號"""
	out = []
	for i, c in enumerate(text):
		if c in "\x1e\u2011":
			c = "-"
		if c >= " " and c != "\xad":
			out.append((c, i))
	return out


def fillMissing(text, wordText, marks, extra=()):
	"""text：Word 走 UIA 給的字（少了符號）。wordText：同一段的 Range.Text。marks：這一段每個「(」的 parens()。
	extra：[(在 wordText 的第幾個字前面, 字)]，兩邊都沒有、要加進去的（EQ 欄位排的題號）。
	回傳補好的字；兩邊對不起來（文字方塊、註腳、隱藏字…）就照原樣回 text"""
	if text.strip() and not _plain(wordText):  # 範圍裡只有欄位，UIA 自己給了字（圈號「○1」）
		return text
	if not any(marks):
		marks = [None] * wordText.count("(")
	if wordText.count("(") != len(marks) or not any(marks) and not extra:
		return text
	have = _plain(text)
	# 符號的位置上可能什麼都沒有，也可能是錯的字（「＝」給成「>」「@」）；其他的字要一模一樣。
	# 項目編號只在 UIA 的字裡有，所以前面可以多
	pattern, groups, n, last = [], [], 0, False  # groups：[[(字, 是不是符號)]]

	def put(mark, isSymbol):
		nonlocal last
		if not last:
			pattern.append(None)
			groups.append([])
			last = True
		groups[-1].append((mark, isSymbol))

	todo = list(extra)
	for c, i in _plain(wordText) + [(None, len(wordText))]:
		while todo and todo[0][0] <= i:
			put(todo.pop(0)[1], False)
		if c is None:
			break
		mark = None
		if c == "(":
			mark = marks[n]
			n += 1
		if mark is None:
			pattern.append(re.escape(c))
			last = False
		else:
			put(mark, True)
	sizes = iter(groups)
	# 有的符號 UIA 給好幾個字（⇒ 給「==>」、≥ 給「(,)」）
	body = "".join("(.{0,%d}?)" % (3 * sum(s for _m, s in next(sizes))) if p is None else p for p in pattern)
	m = re.search("(?:%s)$" % body, "".join(c for c, _i in have), re.S)
	if not m:
		return text
	where = [i for _c, i in have] + [have[-1][1] + 1 if have else 0]
	out, pos = [], 0
	for k, group in enumerate(groups, 1):
		got = m.group(k)
		if got and len(got) == sum(s for _m, s in group):
			# 一個符號對一個字：不認得的符號留著原本的字
			chars = iter(got)
			new = "".join((mark or c) if s else mark for mark, s in group for c in [next(chars) if s else ""])
		else:
			new = "".join(mark for mark, _s in group) or got
		out.append(text[pos:where[m.start(k)]])
		out.append(new)
		pos = where[m.end(k)] if got else where[m.start(k)]
	out.append(text[pos:])
	return "".join(out)


_cache = {}


def marksFor(rng):
	"""Word 的 Range → 這個範圍裡每個「(」的 parens()。整段一起查（約 30 毫秒），記 30 秒"""
	if "(" not in (rng.Text or ""):
		return []
	para = rng.Duplicate
	para.Expand(4)  # wdParagraph
	text = para.Text
	key = (rng.Document.FullName, para.Start, text)
	now = time.monotonic()
	hit = _cache.get(key)
	if hit and now - hit[0] < CACHE_SECONDS:
		marks = hit[1]
	else:
		marks = parens(para.WordOpenXML)
		if marks and len(marks) != text.count("("):
			marks = []
		if len(_cache) > 500:
			_cache.clear()
		_cache[key] = (now, marks)
	if not any(marks):
		return []
	before = para.Duplicate
	before.SetRange(para.Start, rng.Start)
	skip = (before.Text or "").count("(") if rng.Start > para.Start else 0
	return marks[skip:skip + rng.Text.count("(")]


class Field:
	def __init__(self, start, parent):
		self.start, self.end, self.parent, self.code = start, None, parent, ""


class Paragraph:
	"""一段的字和欄位碼，一次問 Word（連 226 個欄位的課文也只要 27 毫秒）。欄位在字串裡是 \x13 欄位碼 \x14 結果 \x15，
	字串的第幾個字就是 Word 的第幾個位置。exact=False：有浮動圖，欄位的位置是對的，其他的字可能差一兩個"""

	def __init__(self, start, text, exact=True):
		self.start, self.text, self.end, self.exact = start, text, start + len(text), exact
		self.fields, stack, self.seen = [], [], []  # seen：不是欄位碼的字（Range.Text 給的那些）
		for i, c in enumerate(text):
			if c == "\x13":
				stack.append(Field(start + i, stack[-1] if stack else None))
				self.fields.append(stack[-1])
				stack[-1].inCode = True
			elif c == "\x14" and stack:
				stack[-1].inCode = False
			elif c == "\x15" and stack:
				f = stack.pop()
				f.end = start + i + 1
				f.code = text[f.start - start + 1:i].split("\x14")[0] if "\x13" not in text[f.start - start + 1:i] else text[f.start - start + 1:i]
			elif not any(f.inCode for f in stack):
				self.seen.append(start + i)
		self.byStart = {f.start: f for f in self.fields if f.end}

	def fieldAt(self, pos):
		return self.byStart.get(pos)

	@staticmethod
	def outer(field):
		while field.parent:
			field = field.parent
		return field

	def part(self, begin, end, resolve=None):
		"""這個範圍的字（不含欄位碼），和裡面不是算式的 EQ 欄位：[(在第幾個字前面, 看得到的字)]。
		resolve：欄位碼看不出來的（算式、欄位裡用「插入符號」的字）交給它，回傳字或 None"""
		a, b = bisect.bisect_left(self.seen, begin), bisect.bisect_left(self.seen, end)
		extra = []
		for f in self.fields:
			if f.end and not f.parent and begin <= f.start < end and isEq(f.code):  # 欄位裡再包欄位的會分好幾小段來問
				said = _toText(f.code)
				if resolve and (said is None or f.code.count("(") != f.code.count(")")):
					said = resolve(f)
				if said:
					extra.append((bisect.bisect_left(self.seen, f.start) - a, said))
		return "".join(self.text[i - self.start] for i in self.seen[a:b]), extra


def isEq(code):
	return bool(re.match(r"\s*eq\b", code, re.I))


def isZhuyin(code):
	return bool(re.search("[\u3105-\u3129\u02ca\u02c7\u02cb\u02d9]", code))


_EMBED = re.compile("\x13([^\x13-\x15]*)\x15")


def _align(text, start, end, rng):
	"""字數跟位置對不起來的段落：補上少掉的位置。回傳 (字, 是不是每個字都對得上)；補不起來字是空的"""
	# 物件（EMBED）的結果 Word 沒給：\x14 和物件本身，兩個位置
	fixed = _EMBED.sub(lambda m: m[0] if isEq(m[1]) else "\x13" + m[1] + "\x14\x01\x15", text)
	if len(fixed) == end - start:
		return fixed, True
	# 錨定在這一段的浮動圖占一個位置，不知道在哪裡：看每個欄位真正的位置，少的補在欄位前面
	n = text.count("\x13")
	fields = rng.Fields
	if not n or len(text) > end - start or fields.Count != n:
		return "", False
	out, pos = [], 0
	parts = text.split("\x13")
	for i, part in enumerate(parts):
		out.append(part)
		pos += len(part)
		want = (fields.Item(i + 1).Code.Start - 1 if i < n else end) - start
		if want < pos:
			return "", False
		out.append("\0" * (want - pos))
		pos = want
		if i < n:
			out.append("\x13")
			pos += 1
	return "".join(out), False


_para = [None, 0, None]  # 視窗, 什麼時候問的, Paragraph


def paragraphAt(docObj, pos):
	"""pos 所在的 Paragraph；位置對不起來回 None。記半秒：念一行會連續問幾十次"""
	now = time.monotonic()
	window, when, para = _para
	if para and window == docObj.windowHandle and now - when < 0.5 and para.start <= pos < para.end:
		return para if para.text else None
	rng = docObj.WinwordWindowObject.Document.Range(pos, pos)
	rng.Expand(4)  # wdParagraph
	rng.TextRetrievalMode.IncludeFieldCodes = True
	start, end, text = rng.Start, rng.End, rng.Text or ""
	if text.endswith("\r\x07"):  # 表格一格的結尾是一個位置
		text = text[:-1]
	exact = len(text) == end - start
	if not exact:
		text, exact = _align(text, start, end, rng)
	para = Paragraph(start, text, exact) if text else Paragraph(start, "")
	para.end = end
	_para[:] = [docObj.windowHandle, now, para]
	return para if para.text else None


def _toText(code):
	try:
		from . import eqfield
	except ImportError:  # 桌面版
		import eqfield
	return eqfield.toText(code)


# ---- 以下是掛進 NVDA 的部分 ----
_orig = []
_failed = False


def _logFailure():
	global _failed
	if not _failed:
		_failed = True
		from logHandler import log

		log.warning("nemethWord: cannot read Word symbols", exc_info=True)


def fieldSymbols(xml):
	"""欄位碼裡用「插入符號」插進來的字（\\o\\ac(≥,　)），依序接起來"""
	m = re.search(r"<w:document[ >].*?</w:document>", xml, re.S)
	out = []
	for t in re.findall(r"<w:sym [^>]*>", m.group() if m else ""):
		font, code = re.search(r'w:font="([^"]*)"', t), re.search(r'w:char="([^"]*)"', t)
		out.append(symbolChar(font[1], code[1]) if font and code else "")
	return "".join(out)


sayMath = None  # 欄位碼 → 算式的念法；install() 設定


def _uiaFill(info, textRange, text, start, end):
	"""UIA：範圍的開頭、長度（差值就是 Word 的字元位置）→ 同一個範圍的 Range.Text；「(」變少了才往下查"""
	length = -textRange.CompareEndpoints(start, textRange, end)
	if length < 1:
		return text
	text = text or ""
	word = getattr(info.obj, "WinwordWindowObject", None)
	if word is None:  # Word 裡的小元件，不是文件本身
		return text
	tp = info.obj.UIATextPattern
	begin = textRange.CompareEndpoints(start, tp.DocumentRange, start)
	stop, paras = begin + length, [paragraphAt(info.obj, begin)]
	# 表格裡的一格有好幾段、又跨頁時，UIA 一次給好幾段
	while paras[-1] and paras[-1].end < stop and len(paras) < 40:
		paras.append(paragraphAt(info.obj, paras[-1].end))
	if all(paras) and paras[-1].end >= stop:
		f = paras[0].fieldAt(begin)
		if f and not text.strip() and getattr(info, "_withFields", False) and (begin, stop) == (f.start, f.end) and isEq(f.code) and _toText(f.code) is None:
			info._fields.append(f.code)
			return _MARK
		def resolve(f):
			if _toText(f.code) is not None:
				return fieldSymbols(word.Document.Range(f.start, f.end).WordOpenXML) or _toText(f.code)
			# 算式 NVDA 會當數學式念；只有表格跨頁時 UIA 不給這個欄位，整個在字的中間：把念法寫進去，不要漏掉
			if sayMath and getattr(info, "_withFields", False) and begin <= f.start and f.end <= stop and (begin, stop) != (f.start, f.end):
				return sayMath(f.code)
			return None
		rng, wordText, extra = None, "", []
		for para in paras:
			a, z = max(begin, para.start), min(stop, para.end)
			some, more = para.part(a, z, resolve)
			if not para.exact:
				rng = word.Document.Range(a, z)
				some = rng.Text or ""
				if more and len(more) == 1 and para.fieldAt(a):
					more = [(0, more[0][1])]
			extra += [(len(wordText) + n, t) for n, t in more]
			wordText += some
		if len(paras) > 1:
			rng = None
	else:
		rng, extra = word.Document.Range(begin, stop), []
		wordText = rng.Text or ""
	marks = []
	# 自動編號「(　)19.」只在 UIA 的字裡有，它的括號不算
	number = text.lstrip()[:1] == "(" and wordText.lstrip()[:1] != "("
	if wordText.count("(") > text.count("(") - number or "(,)" in text:  # UIA 把 Symbol 的 ≥ 給成「(,)」
		marks = marksFor(rng or word.Document.Range(begin, begin + length))
	return fillMissing(text, wordText, marks, extra) if extra or marks else text


def _omFill(info, items):
	"""物件模型：符號給的是「(」，照順序換掉；items 是文字與欄位混在一起的清單"""
	if any(getattr(i, "command", "") == "controlStart" and _isObject(i) for i in items):
		items = addLost(realObjects(info, items), info._rangeObj.Text or "")
	items = _omFields(info, items)
	total = sum(i.count("(") for i in items if isinstance(i, str) and not isinstance(i, _Added))
	if not total:
		return items
	marks = marksFor(info._rangeObj)
	if not any(marks) or len(marks) != total:
		return items
	it = iter(marks)
	return [re.sub(r"\(", lambda m: next(it) or "(", i) if isinstance(i, str) and not isinstance(i, _Added) else i for i in items]


def realObjects(info, items):
	"""兩個數學式中間只夾一個字（「=」）時，NVDA 把那個字也當成數學式，同一個念兩次：那裡沒有欄位，拿掉，字由 addLost 補"""
	maths = [int(i.field["shapeoffset"]) for i in items if _isEquation(i)]
	if len(maths) < 2:
		return items
	para = paragraphAt(info.obj, info._rangeObj.Start)
	if not para:
		return items
	# 只給一次、位置記在前一個字上的是真的；後面緊接著真正的位置又給一次，前面那個才是假的
	false = {a for a, b in zip(maths, maths[1:]) if 0 < b - a <= 3 and not para.fieldAt(a) and para.fieldAt(b)}
	if not false:
		return items
	out, depth = [], 0
	for i in items:
		command = getattr(i, "command", "")
		if depth:
			depth += {"controlStart": 1, "controlEnd": -1}.get(command, 0)
		elif _isEquation(i) and int(i.field["shapeoffset"]) in false:
			depth = 1
		else:
			out.append(i)
	return out


def _isEquation(i):
	return getattr(i, "command", "") == "controlStart" and str(i.field.get("progid", "")).startswith("Equation.") and str(i.field.get("shapeoffset", "")).isdigit()


def addLost(items, wordText):
	"""NVDA 的物件模型會吃掉緊鄰物件（數學式、圖片，Range.Text 裡是 \x01）的一兩個字：照 Range.Text 補回來。
	對不起來就停，後面照原樣"""
	word = [c for c, _i in _plain(wordText.replace("\x01", OBJECT))]
	# 先把 items 排成一串字，物件當一個字；記住每個字在哪一項、第幾個字
	chars, depth = [], 0
	for k, i in enumerate(items):
		command = getattr(i, "command", "")
		if depth:
			depth += {"controlStart": 1, "controlEnd": -1}.get(command, 0)
		elif isinstance(i, str):
			chars.extend((c, k, n) for c, n in _plain(i))
		elif command == "controlStart" and _isObject(i):
			chars.append((OBJECT, k, 0))
			depth = 1

	pictures = sum(c == OBJECT for c, _k, _n in chars) > word.count(OBJECT)

	def same(p, want):
		# 圖片在 Range.Text 裡是「/」；物件數剛好的話沒有圖片，「/」就是字（AB // CD）
		got = word[p:p + len(want)]
		return len(got) == len(want) and all(a == b or pictures and a == "/" and b == OBJECT for a, b in zip(got, want))

	insert, p = {}, 0  # {(第幾項, 第幾個字): 補在它前面的字}
	for n, (ch, k, at) in enumerate(chars + [(None, None, 0)]):
		# 後面幾個字照現在的位置對不上、跳過一兩個字就對得上：那一兩個字被吃掉了
		if not same(p, [ch]) or n and chars[n - 1][0] == OBJECT:
			ahead = [c for c, _k, _n in chars[n:n + 8]]
			tries = [ahead]
			if OBJECT in ahead:  # 下一個物件的前後也可能少字
				m = ahead.index(OBJECT)
				tries = [ahead[:m + 1]] + [ahead[:m]] * (m > 0)
			lost = next((lost for a in tries for lost in range(40) if OBJECT not in word[p:p + lost] and len("".join(word[p:p + lost]).split()) < 3 and sum(not c.isspace() for c in word[p:p + lost]) < 4
				and same(p + lost, a) and (a or p + lost == len(word))), 0)
			if lost:
				# 緊接在物件後面的補在物件結束的地方；最後少的補在最後一個字後面
				insert[(chars[n - 1][1], "end") if n and chars[n - 1][0] == OBJECT else (k, at) if n < len(chars) else (chars[-1][1], chars[-1][2] + 1)] = "".join(word[p:p + lost])
				p += lost
		if ch is None or not same(p, [ch]):
			break
		p += 1
	if not insert:
		return items
	out, depth, text = [], 0, ""
	for k, i in enumerate(items):
		if depth:
			out.append(i)
			depth += {"controlStart": 1, "controlEnd": -1}.get(getattr(i, "command", ""), 0)
			if not depth and text:
				out.append(text)
		elif isinstance(i, str):
			for n in sorted((n for m, n in insert if m == k), reverse=True):
				i = i[:n] + insert[k, n] + i[n:]
			out.append(i)
		else:
			if (k, 0) in insert:
				out.append(insert[k, 0])
			out.append(i)
			if getattr(i, "command", "") == "controlStart" and _isObject(i):
				text, depth = insert.get((k, "end"), ""), 1
	return out


OBJECT = "\ufffc"


def _isObject(command):
	import controlTypes

	return command.field.get("role") in (controlTypes.Role.MATH, controlTypes.Role.GRAPHIC, controlTypes.Role.EMBEDDEDOBJECT, controlTypes.Role.CHART)


_MARK = "\uf8f0"  # 整個範圍剛好是一個 EQ 算式，UIA 給空的字：先放記號，fieldsLeft 換掉


def fieldsLeft(items, codes):
	"""平常 EQ 算式是數學式欄位，NVDA 自己會念：記號拿掉。表格跨頁時 UIA 不給欄位，只剩空的字：記號換成念法"""
	if not codes:
		return items
	import controlTypes

	out, stack, codes = [], [], iter(codes)
	for i in items:
		command = getattr(i, "command", "")
		if command == "controlStart":
			stack.append(i.field.get("role") == controlTypes.Role.MATH)
		elif command == "controlEnd" and stack:
			stack.pop()
		elif isinstance(i, str) and _MARK in i:
			code = next(codes, None)
			i = i.replace(_MARK, "" if any(stack) or not code or not sayMath else sayMath(code) or "")
		out.append(i)
	return out


class _Added(str):
	"""補進去的欄位文字：裡面的括號是真的括號"""


def _omFields(info, items):
	"""物件模型：EQ 欄位只給一個 \x15（NVDA 什麼都不念），換成題號、圈號，或算式的念法"""
	n = sum(i.count("\x15") for i in items if isinstance(i, str))
	if not n:
		return items
	rng = info._rangeObj
	start, end = rng.Start, rng.End
	para = paragraphAt(info.obj, start)
	if not para or end > para.end:
		return items
	fields = [f for f in para.fields if f.end and not f.parent and isEq(f.code) and start <= f.start < end]
	if len(fields) != n:
		return items

	def said(f):
		text = _toText(f.code)
		if text is None:
			return sayMath(f.code) if sayMath else None
		if f.code.count("(") != f.code.count(")"):
			text = fieldSymbols(rng.Document.Range(f.start, f.end).WordOpenXML) or text
		return text
	out, it = [], iter(fields)
	for i in items:
		if not isinstance(i, str) or "\x15" not in i:
			out.append(i)
			continue
		parts = i.split("\x15")
		for k, s in enumerate(parts):
			if s:
				out.append(s)
			if k < len(parts) - 1:
				out.append(_Added(said(next(it)) or ""))
	return [i for i in out if i != ""]


def _sayMath(code):
	import mathPres

	from . import eqfield

	latex = eqfield.toLatex(code)
	if not latex or not mathPres.speechProvider:
		return None
	said = "".join(x if isinstance(x, str) else " " for x in mathPres.speechProvider.getSpeechForMathMl(eqfield.toMathMl(latex)))
	return " " + re.sub("[\u2061-\u2064]|\\s+", " ", said).strip() + " "


def install():
	if _orig:
		return
	import UIAHandler
	from NVDAObjects.UIA import wordDocument
	from NVDAObjects.window import winword

	global sayMath
	sayMath = _sayMath
	start = UIAHandler.TextPatternRangeEndpoint_Start
	end = UIAHandler.TextPatternRangeEndpoint_End
	uia, om = wordDocument.WordDocumentTextInfo, winword.WordDocumentTextInfo
	origText, origFields, origPlain = uia._getTextFromUIARange, om.getTextWithFields, om.text

	def _getTextFromUIARange(self, textRange):
		text = origText(self, textRange)
		try:
			return _uiaFill(self, textRange, text, start, end)
		except Exception:
			_logFailure()
			return text

	origUia = uia.getTextWithFields

	def uiaTextWithFields(self, formatConfig=None):
		self._withFields, self._fields = True, []
		try:
			items = origUia(self, formatConfig)
		finally:
			self._withFields = False
		try:
			return fieldsLeft(items, self._fields)
		except Exception:
			_logFailure()
			return [i.replace(_MARK, "") if isinstance(i, str) else i for i in items]

	def getTextWithFields(self, formatConfig=None):
		items = origFields(self, formatConfig)
		try:
			return _omFill(self, items)
		except Exception:
			_logFailure()
			return items

	def plainText(self):
		text = origPlain.__get__(self, type(self))
		try:
			return "".join(_omFill(self, [text])) if text else text
		except Exception:
			_logFailure()
			return text

	# text 是 NVDA 建類別時就綁好函式的屬性，換掉 _get_text 沒有用，要換屬性本身
	for cls, name, new in (
		(uia, "_getTextFromUIARange", _getTextFromUIARange),
		(uia, "getTextWithFields", uiaTextWithFields),
		(om, "getTextWithFields", getTextWithFields),
		(om, "text", property(plainText)),
	):
		_orig.append((cls, name, name in cls.__dict__, cls.__dict__.get(name)))
		setattr(cls, name, new)


def uninstall():
	for cls, name, own, value in _orig:
		if own:
			setattr(cls, name, value)
		else:
			delattr(cls, name)
	_orig.clear()
	_cache.clear()
