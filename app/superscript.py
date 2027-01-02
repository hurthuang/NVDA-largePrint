# Word 用「上標」「下標」格式打的次方、單位、化學式：檔案裡是一般的字，只有格式不同，
# NVDA、UI Automation 給的都是「22×32」。這裡從 WordOpenXML 找出哪幾個字是上標、下標，換成念得懂的話，
# 並記下原本的樣子，大字顯示照排版畫（縮小、抬高）。
# 大字顯示桌面版的 app/superscript.py 是同一份：要改先改這裡再複製過去。這裡不能在最上面 import NVDA 的東西。

import difflib
import re
import time
import unicodedata
from xml.etree import ElementTree

try:
	from . import symbolfont
except ImportError:  # 桌面版
	import symbolfont

SUPER, SUB = 1, -1
_W, _M = symbolfont._W, symbolfont._M
_LEVEL = {"superscript": SUPER, "subscript": SUB}

_MINUS = "-\u2212\uff0d\u2013\u2010\u2011"
_DEGREE = set("oO\u25cb\u3007\u3002\u00b0\u00ba\u2218")
_UNITS = {"mm": "公釐", "cm": "公分", "dm": "公寸", "km": "公里"}
_UNIT = re.compile(r"(?<![A-Za-zＡ-Ｚａ-ｚ])(mm|cm|dm|km)$")
_POWER = re.compile(r"[□△○◇☆?？]$|[+\-]?[0-9A-Za-z\u03b1-\u03c9](?:[0-9A-Za-z\u03b1-\u03c9.+\-×/() ]*[0-9A-Za-z\u03b1-\u03c9)])?$")
_FUNCTIONS = {"sin", "cos", "tan", "cot", "sec", "csc", "log"}
_ELEMENTS = set(
	"H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Ti V Cr Mn Fe Co Ni Cu Zn Ga Ge As Se Br Kr Rb Sr Ag Cd Sn Sb I Xe Cs Ba W Pt Au Hg Pb Bi U".split()
)
_COMMON = {"H", "C", "N", "O", "F", "S", "Cl", "Br"}  # 化學式至少有一個；P₂V₂ 這種物理量不算
_SINGLE = {"H2", "O2", "N2", "F2", "Cl2", "Br2", "O3"}


def levels(xml):
	"""WordOpenXML → [(字, 1 上標／-1 下標／0)]，照順序；欄位碼、圖、物件裡的不算"""
	m = re.search(r"<w:document[ >].*?</w:document>", xml or "", re.S)
	if not m or "<w:vertAlign " not in m.group():
		return []
	out, depth = [], []

	def walk(e, level):
		tag = e.tag
		if tag in symbolfont._SKIP or tag == symbolfont._ALTERNATE or tag == _M + "oMath":
			return
		if tag == _W + "r":
			v = e.find(_W + "rPr/" + _W + "vertAlign")
			level = _LEVEL.get(v.get(_W + "val"), 0) if v is not None else 0
		if tag == _W + "fldChar":
			kind = e.get(_W + "fldCharType")
			if kind == "begin":
				depth.append(True)
			elif kind == "separate" and depth:
				depth[-1] = False
			elif kind == "end" and depth:
				depth.pop()
		elif any(depth):
			pass
		elif tag == _W + "sym":
			out.append((symbolfont.symbolChar(e.get(_W + "font", ""), e.get(_W + "char", "0")) or "(", level))
		elif tag == _W + "noBreakHyphen":
			out.append(("-", level))
		elif tag == _W + "t":
			out.extend((c, level) for c in e.text or "")
		for child in e:
			walk(child, level)

	walk(ElementTree.fromstring(m.group()), 0)
	return out if any(v for _c, v in out) else []


def _same(c):
	return "-" if c in _MINUS else c


def align(text, got, spans=()):
	"""levels() 對到 text 的每個字：[0、1、-1]。數學式的念法（spans）不算。對不上的字當成一般的字"""
	marks = [0] * len(text)
	inMath = [False] * len(text)
	for a, b, _p in spans:
		inMath[a:b] = [True] * (b - a)
	mine = [(_same(c), i) for i, c in enumerate(text) if not inMath[i] and not c.isspace() and c >= " "]
	theirs = [(_same(c), v) for c, v in got if not c.isspace() and c >= " "]
	a, b = "".join(c for c, _i in mine), "".join(c for c, _v in theirs)
	if a == b:
		blocks = [(0, 0, len(a))]
	else:
		blocks = difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks()
	matched = [None] * len(b)
	for i, j, n in blocks:
		for k in range(n):
			matched[j + k] = mine[i + k][1]
	j = 0
	while j < len(theirs):
		v, k = theirs[j][1], j
		while k < len(theirs) and theirs[k][1] == v:
			k += 1
		at = matched[j:k]
		# 整串都對得上、前面那個字也對得上才算：對錯了會把別的數字念成次方
		if v and None not in at and (j == 0 or matched[j - 1] is not None):
			for i in at:
				marks[i] = v
		j = k
	return marks


def _plain(s):
	s = "".join(chr(ord(c) - 0xF000) if "\uf020" <= c <= "\uf07e" else c for c in s)  # Symbol 字型的私用區代碼
	return "".join("-" if c in _MINUS else c for c in unicodedata.normalize("NFKC", s)).strip()


def _read(s):
	"""次方、下標裡的算式：正負號念出來"""
	s = re.sub(r"^-", "負 ", s)
	s = re.sub(r"^\+", "正 ", s)
	return re.sub(r"\s+", " ", s.replace("+", " 加 ").replace("-", " 減 ")).strip()


def _spaced(s):
	return s if s[0] in "正負" else " " + s


def _sup(before, s, mathBefore):
	"""上標怎麼念：(從前面幾個字開始換掉, 念法)。看不出意思的照實念「上標」"""
	t = _plain(s)
	base = before[:-1] if before[-1:] == " " else before
	c = "" if before[-2:].isspace() else base[-1:]
	if c.isdigit() and t.lower() in ("st", "nd", "rd", "th"):
		return 0, s.strip()
	if c.isdigit() and t in _DEGREE:
		return 0, "度"
	m = _UNIT.search(base)
	if m and t in ("2", "3"):
		return len(before) - m.start(), ("平方" if t == "2" else "立方") + _UNITS[m[1]]
	m = re.match(r"(\d*) ?([+-])$", t)
	if m:  # 離子的電荷
		return 0, " 上標 %s%s" % (m[1] + " " if m[1] else "", "正" if m[2] == "+" else "負")
	word = re.search(r"[A-Za-z]{3,}$", base)
	ok = mathBefore or c.isascii() and c.isalnum() or c in ")]}）］｝〕｜|" and c or "\uff10" <= c <= "\uff5a" or "\u0370" <= c <= "\u03ff"
	if word and not (word[0].lower() in _FUNCTIONS or word[0].isupper()):
		ok = False  # 英文字後面的是註解的編號
	if ok and _POWER.match(t):
		return 0, " 的平方" if t == "2" else " 的%s 次方" % _spaced(_read(t))
	return 0, " 上標 " + _read(t)


def _chemistry(text, marks, i):
	"""第 i 個字（下標）是不是在化學式裡：(開頭, 結尾, 念法)；不是就 None"""
	def part(k):
		return text[k].isascii() and (text[k].isalnum() or text[k] in "()") and marks[k] != SUPER
	a = b = i
	while a > 0 and part(a - 1) and not (text[a].isdigit() and not marks[a] and marks[a - 1]):
		a -= 1
	while b < len(text) and part(b) and not (text[b].isdigit() and not marks[b] and marks[b - 1]):
		b += 1
	while a < i and (text[a].isdigit() or text[a] == ")" or text[a] == "(" and ")" not in text[a:b]):
		a += 1  # 前面的係數、選項的括號
	m = re.match(r"\([A-Za-z0-9]+\)(?!\d)", text[a:b])
	if m and a + m.end() <= i:
		a += m.end()
	while text[a:b].count(")") > text[a:b].count("(") and ")" in text[i:b]:
		b = text.rindex(")", i, b)
	f = text[a:b]
	tokens = re.findall(r"[A-Z][a-z]?|\d+|[()]", f)
	names = [t for t in tokens if t[0].isalpha()]
	if "".join(tokens) != f or not names or "1" in tokens or any(n not in _ELEMENTS for n in names):
		return None
	if f.strip("()") not in _SINGLE and (len(set(names)) < 2 or not _COMMON & set(names)):
		return None
	return a, b, re.sub(r"\( | (?=\))", lambda m: m[0].strip(), " ".join(tokens))


def rewrite(text, marks, spans=()):
	"""上標、下標換成念法。回傳 (字, spans, where)；沒有上下標是 None。
	spans：[(從第幾個字, 到第幾個字, 內容)]，內容是 MathML（原本就有的），或 ((字, 高低), …)：原本的樣子，大字照這個畫。
	where：新的每個字在原本的第幾個字"""
	edits, i = [], 0  # (開頭, 結尾, 念法, 樣子)
	ends = {b for _a, b, _p in spans}
	while i < len(text):
		v, j = marks[i], i
		while j < len(text) and marks[j] == v:
			j += 1
		# 「10」「－」「3」中間夾著空白，兩邊都是上標：算同一個
		while v and j < len(text) and text[j] == " " and marks[j + 1 : j + 2] == [v]:
			j += 1
			while j < len(text) and marks[j] == v:
				j += 1
		if not v or not text[i:j].strip():
			i = j
			continue
		a, b = i, j
		if v == SUB:
			got = _chemistry(text, marks, i)
			if got and not (edits and got[0] < edits[-1][1]):
				a, b, said = got
			else:
				said = " 下標 " + _read(_plain(text[i:j]))
		else:
			start = edits[-1][1] if edits else 0
			back, said = _sup(text[start:i] if start < i else text[max(0, i - 1):i], text[i:j], i in ends or i - 1 in ends and text[i - 1] == " ")
			a = i - back
		if a and text[a - 1].isspace():
			said = said.lstrip()
		if b < len(text) and text[b].isalnum():
			said += " "
		pieces, k = [], a
		while k < b:
			n = k
			while n < b and marks[n] == marks[k]:
				n += 1
			pieces.append((text[k:n], marks[k]))
			k = n
		edits.append((a, b, said, tuple(pieces)))
		i = b
	if not edits:
		return None
	out, where, new, p, moved = [], [], [], 0, []
	for a, b, said, pieces in edits + [(len(text), len(text), "", None)]:
		out.extend(text[p:a])
		where.extend(range(p, a))
		if pieces:
			if out and out[-1].isspace():
				said = said.lstrip()
			new.append((len(out), len(out) + len(said), pieces))
			out.extend(said)
			where.extend([a] * len(said))
		p = b
	for a, b, payload in spans:
		ia, ib = offset(where, a), offset(where, b - 1) + 1
		moved.append((ia, ib, payload))
	return "".join(out), sorted(moved + new, key=lambda s: s[0]), where


def offset(where, at):
	"""原本第 at 個字在新的字裡是第幾個；在上下標裡面的算它的開頭"""
	import bisect

	n = bisect.bisect_left(where, at)
	if n < len(where) and where[n] != at and n:
		n = bisect.bisect_left(where, where[n - 1])  # 單位、化學式中間的字
	return n


# ---- 問 Word ----
_cache = {}
CACHE_SECONDS = 30


def forRange(rng, text, spans=()):
	"""Word 的範圍，NVDA 或 UI Automation 給的字是 text → rewrite() 的結果；沒有上下標是 None"""
	if len(text) > 20000:
		return None
	font = rng.Font
	if not font.Superscript and not font.Subscript:  # 有一部分是 9999999
		return None
	key, now = (rng.Start, rng.End, rng.Text), time.monotonic()
	hit = _cache.get(key)
	if not hit or now - hit[0] > CACHE_SECONDS:
		if len(_cache) > 200:
			_cache.clear()
		hit = _cache[key] = now, levels(rng.WordOpenXML)
	if not hit[1]:
		return None
	return rewrite(text, align(text, hit[1], spans), spans)
