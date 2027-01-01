# MTEF 記錄樹 → MathML（盡量跟 MathType 自己的 MathML 2.0 轉換結果一樣，交給 MathCAT 念、出點字）
import re
import unicodedata
from xml.sax.saxutils import escape

try:
	from . import mtef
except ImportError:  # 直接跑（tools 的比對程式）
	import mtef

# 字體（typeface）
fnTEXT, fnFUNCTION, fnVARIABLE, fnLCGREEK, fnUCGREEK, fnSYMBOL, fnVECTOR, fnNUMBER = range(1, 9)
fnUSER1, fnUSER2, fnMTEXTRA, fnTEXT_FE = 9, 10, 11, 12
fnEXPAND, fnMARKER, fnSPACE = 22, 23, 24

# 樣板選擇碼
tmANGLE, tmPAREN, tmBRACE, tmBRACK, tmBAR, tmDBAR, tmFLOOR, tmCEILING, tmOBRACK = range(9)
tmINTERVAL, tmROOT, tmFRACT, tmUBAR, tmOBAR, tmARROW, tmINTEG = range(9, 16)
tmSUM, tmPROD, tmCOPROD, tmUNION, tmINTER, tmINTOP, tmSUMOP, tmLIM = range(16, 24)
tmHBRACE, tmHBRACK, tmLDIV, tmSUB, tmSUP, tmSUBSUP, tmDIRAC, tmVEC = range(24, 32)
tmTILDE, tmHAT, tmARC, tmJSTATUS, tmSTRIKE, tmBOX = range(32, 38)

# MathType 的空白（MTCode 私用區）→ 字元（對照 MathType 的 MathML 轉換與 jure/mathtype_to_mathml char.xsl）
SPACES = {
	0xEF00: "", 0xEF01: "​", 0xEF02: " ", 0xEF03: " ", 0xEF04: " ",
	0xEF05: " ", 0xEF06: "  ", 0xEF07: "", 0xEF08: " ",
}

# MTCode 私用區的符號 → Unicode（同上 char.xsl）
PUA = {
	0xE901: "⩲", 0xE902: "⩱", 0xE903: "⨦", 0xE904: "⨤", 0xE90B: "⊇", 0xE90C: "⊆",
	0xE922: "⋚", 0xE924: "⩪", 0xE92D: "⋛", 0xE932: "≲", 0xE933: "≳", 0xE93A: "≾",
	0xE93B: "≿", 0xE98F: "·", 0xEA06: "≰", 0xEA07: "≱", 0xEA0B: "⊉", 0xEA0C: "⊈",
	0xEA32: "⪉", 0xEA33: "⪊", 0xEA34: "≨", 0xEA35: "≩", 0xEA3A: "⋨", 0xEA3B: "⋩",
	0xEA40: "⪵", 0xEA41: "⪶", 0xEA42: "⊈", 0xEA43: "⊉", 0xEA44: "⊊", 0xEA45: "⊋",
	0xEB01: "⥂", 0xEB02: "⥄", 0xEB05: "⤢", 0xEB06: "⤡", 0xEE04: "˜", 0xEE05: "˜",
	0xEE06: "˜", 0xEE07: "^", 0xEE08: "^", 0xEE09: "^", 0xEE0A: "⌢", 0xEE0B: "⌢",
	0xEE0C: "⌢", 0xEE19: "⁗", 0xED10: "ⅆ", 0xED11: "ⅇ", 0xED12: "ⅈ", 0xED13: "ⅉ",
	0xED16: "ⅅ",
}

# 花體、空心、手寫體字母（MTCode F000～F133）→ 數學字母
_STYLES = ((0xF000, "FRAKTUR", "BLACK-LETTER"), (0xF080, "DOUBLE-STRUCK", "DOUBLE-STRUCK"), (0xF100, "SCRIPT", "SCRIPT"))


def _styled(c):
	for base, style, old in _STYLES:
		k = c - base
		if 0 <= k < 52:
			ch = chr(ord("A") + k) if k < 26 else chr(ord("a") + k - 26)
			case = "CAPITAL" if k < 26 else "SMALL"
			for name in ("MATHEMATICAL %s %s %s" % (style, case, ch.upper()), "%s %s %s" % (old, case, ch.upper()),
					"%s %s %s" % ("SCRIPT", case, ch.upper())):
				try:
					return unicodedata.lookup(name)
				except KeyError:
					pass
			return ch
		if base == 0xF080 and 0xF0C0 <= c <= 0xF0C9:
			return unicodedata.lookup("MATHEMATICAL DOUBLE-STRUCK DIGIT " + ("ZERO", "ONE", "TWO", "THREE", "FOUR", "FIVE", "SIX", "SEVEN", "EIGHT", "NINE")[c - 0xF0C0])
	return None

EMBELL = {
	2: ("over", "˙"), 3: ("over", "¨"), 4: ("over", "⃛"), 5: ("sup", "′"), 6: ("sup", "″"),
	7: ("pre", "‵"), 8: ("over", "˜"), 9: ("over", "^"), 10: ("strike", "updiagonalstrike"),
	11: ("over", "→"), 12: ("over", "←"), 13: ("over", "↔"), 14: ("over", "⇀"), 15: ("over", "↼"),
	16: ("strike", "horizontalstrike"), 17: ("over", "¯"), 18: ("sup", "‴"), 19: ("over", "⌢"),
	20: ("over", "⌣"), 21: ("strike", "updiagonalstrike downdiagonalstrike"), 22: ("strike", "updiagonalstrike"),
	23: ("strike", "downdiagonalstrike"), 24: ("over", "⃜"), 25: ("under", "˙"), 26: ("under", "¨"),
	27: ("under", "⃛"), 28: ("under", "⃜"), 29: ("underacc", "_"), 30: ("underacc", "˜"),
	31: ("underacc", "⌢"), 32: ("underacc", "⌣"), 33: ("under", "→"), 34: ("under", "←"),
	35: ("under", "↔"), 36: ("under", "⇁"), 37: ("under", "↽"),
}

# 加在字上面的組合字元（MathType 的樣板常用）→ 一般字元
COMBINING = {"⃗": "→", "⃖": "←", "⃡": "↔", "̂": "^", "̃": "˜", "̅": "¯",
	"̇": "˙", "̈": "¨", "⃐": "↼", "⃑": "⇀"}

OPEN_FENCE ="([{〈⟨⌊⌈〚|‖"
CLOSE_FENCE = ")]}〉⟩⌋⌉〛|‖"
PAIRS = {"(": ")", "[": "]", "{": "}", "〈": "〉", "⟨": "⟩", "⌊": "⌋", "⌈": "⌉", "〚": "〛"}


class Item:
	"""轉出來的一個 MathML 元素；kind 給上下標找底數用（open／close 是一般字元的括號）"""
	__slots__ = ("xml", "kind", "text")

	def __init__(self, xml, kind="", text=""):
		self.xml = xml
		self.kind = kind
		self.text = text


def tok(tag, text, **attrs):
	a = "".join(" %s='%s'" % (k.replace("_", ""), v) for k, v in attrs.items())
	return "<%s%s>%s</%s>" % (tag, a, escape(text), tag)


def mrow(items):
	if len(items) == 1:
		return items[0].xml
	return "<mrow>" + "".join(i.xml for i in items) + "</mrow>"


def isLetter(ch):
	return unicodedata.category(ch).startswith("L")


class Converter:
	def line(self, node):
		"""一行（slot）→ Item 清單"""
		if node is None or node.attrs.get("null"):
			return []
		return self.objects(node.children)

	def slot(self, node):
		"""一個子物件（line 或 pile）→ MathML 字串"""
		if node is None:
			return "<mrow></mrow>"
		if node.kind == "pile":
			return self.pile(node).xml
		items = self.line(node)
		return mrow(items) if items else "<mrow></mrow>"

	def objects(self, nodes):
		out = []
		i = 0
		while i < len(nodes):
			n = nodes[i]
			if n.kind == "char":
				i = self.chars(nodes, i, out)
				continue
			if n.kind == "tmpl":
				self.template(n, out, nodes[i + 1:])
			elif n.kind == "pile":
				out.append(self.pile(n))
			elif n.kind == "matrix":
				out.append(self.matrix(n))
			elif n.kind == "line":
				out.extend(self.line(n))
			i += 1
		return self.prescripts(out)

	def prescripts(self, items):
		"""前置上下標的 {BASE} 換成後面那一個；後面沒有東西（方程式 3.0 的 √((−4)²) 有人這樣打）就套在前面那個"""
		out = []
		k = 0
		while k < len(items):
			it = items[k]
			if it.kind == "prescript" and k + 1 < len(items):
				out.append(Item(it.xml.replace("{BASE}", items[k + 1].xml, 1), "script"))
				k += 2
				continue
			if it.kind == "prescript" and out and isinstance(it.text, tuple):
				sel, lo, hi = it.text
				base = self.takeBase(out)
				if sel == tmSUB:
					xml = "<msub>%s%s</msub>" % (base, lo)
				elif sel == tmSUP:
					xml = "<msup>%s%s</msup>" % (base, hi)
				else:
					xml = "<msubsup>%s%s%s</msubsup>" % (base, lo, hi)
				out.append(Item(xml, "script"))
				k += 1
				continue
			if it.kind == "prescript":
				# 前後都沒有東西（同位素 ²⁴₁₂ 做成一個算式、元素符號打在外面）：空的底數
				it = Item(it.xml.replace("{BASE}", "<mrow></mrow>", 1), "script")
			out.append(it)
			k += 1
		return out

	# ── 字元 ──
	def text(self, n):
		c = n.attrs.get("mtcode")
		if c is None:
			return ""
		if c in SPACES:
			return SPACES[c]
		if c in PUA:
			return PUA[c]
		if 0xE000 <= c <= 0xF8FF:
			return _styled(c) or ""
		return chr(c)

	def digitAt(self, nodes, j):
		return j < len(nodes) and nodes[j].kind == "char" and self.text(nodes[j]).isdigit()

	def chars(self, nodes, i, out):
		"""從 nodes[i] 開始的一串字元；同類的接起來（數字、函數名稱、文字）。回傳下一個位置"""
		n = nodes[i]
		tf = n.attrs["typeface"]
		ch = self.text(n)
		j = i + 1

		def same(pred):
			nonlocal j
			s = ch
			while j < len(nodes) and nodes[j].kind == "char" and pred(nodes[j]):
				s += self.text(nodes[j])
				j += 1
			return s

		if tf == fnSPACE or (n.attrs.get("mtcode") in SPACES):
			if ch:
				out.append(Item(tok("mtext", ch), "space", ch))
			return j
		if tf in (fnTEXT, fnTEXT_FE):
			s = same(lambda m: m.attrs["typeface"] in (fnTEXT, fnTEXT_FE))
			out.append(Item(tok("mtext", s), "mtext", s))
			return j
		if ch.isdigit() or (ch == "." and self.digitAt(nodes, j)):
			# 數字：連著的數字、中間的小數點接成一個 mn（小數點在 MathType 常是別的字體）
			s = ch
			while j < len(nodes) and nodes[j].kind == "char":
				t = self.text(nodes[j])
				if t.isdigit() or (t == "." and self.digitAt(nodes, j + 1) and "." not in s):
					s += t
					j += 1
				else:
					break
			out.append(Item(tok("mn", s), "mn", s))
			return j
		if tf == fnFUNCTION and isLetter(ch):
			s = same(lambda m: m.attrs["typeface"] == fnFUNCTION and isLetter(self.text(m))
				and not m.options & mtef.OPT_CHAR_FUNC_START)
			out.append(Item(tok("mi", s), "func", s))
			return j
		out.append(self.single(n, ch))
		return j

	def single(self, n, ch):
		if not ch:
			return Item("", "empty")
		emb = n.attrs.get("embell") or []
		if isLetter(ch) or n.attrs["typeface"] in (fnVARIABLE, fnLCGREEK, fnUCGREEK, fnVECTOR):
			item = Item(tok("mi", ch), "mi", ch)
		elif ch.isdigit():
			item = Item(tok("mn", ch), "mn", ch)
		elif ch in "()[]{}":
			item = Item(tok("mo", ch, stretchy="false"), "open" if ch in "([{" else "close", ch)
		else:
			kind = "open" if ch in OPEN_FENCE else "close" if ch in CLOSE_FENCE else "mo"
			item = Item(tok("mo", ch), kind, ch)
		for e in emb:
			item = self.embellish(item, e)
		return item

	def embellish(self, item, e):
		"""字元的裝飾（MTEF EMBELL 2～37），照 MathType 自己的 MathML 寫法（12-17 每一種都比對過）"""
		x = item.xml
		kind = EMBELL.get(e)
		if kind is None:
			return item
		how, ch = kind
		if how == "sup":
			xml = "<msup>%s%s</msup>" % (x, tok("mo", ch))
		elif how == "pre":
			xml = "<mmultiscripts>%s<mprescripts/><none/>%s</mmultiscripts>" % (x, tok("mo", ch))
		elif how == "over":
			xml = "<mover accent='true'>%s%s</mover>" % (x, tok("mo", ch))
		elif how == "under":
			xml = "<munder>%s%s</munder>" % (x, tok("mo", ch))
		elif how == "underacc":
			xml = "<munder accentunder='true'>%s%s</munder>" % (x, tok("mo", ch))
		else:  # 劃掉
			xml = "<menclose notation='%s'>%s</menclose>" % (ch, x)
		return Item(xml, "script")

	# ── 樣板 ──
	def template(self, n, out, rest):
		sel = n.attrs["selector"]
		var = n.attrs["variation"]
		subs = [c for c in n.children if c.kind in ("line", "pile")]
		chars = [c for c in n.children if c.kind == "char"]

		def sub(k):
			return subs[k] if k < len(subs) else None

		if sel in (tmSUB, tmSUP, tmSUBSUP):
			lo = self.slot(sub(0)) if sel != tmSUP else None
			hi = self.slot(sub(1)) if sel != tmSUB else None
			if var & 1:  # 前置上下標：套在後面那個東西（後面沒有東西時當一般上下標，見 objects）
				out.append(Item("<mmultiscripts>%s<mprescripts/>%s%s</mmultiscripts>"
					% ("{BASE}", lo or "<none/>", hi or "<none/>"), "prescript", (sel, lo, hi)))
				return
			base = self.takeBase(out)
			if sel == tmSUB:
				xml = "<msub>%s%s</msub>" % (base, lo)
			elif sel == tmSUP:
				xml = "<msup>%s%s</msup>" % (base, hi)
			else:
				xml = "<msubsup>%s%s%s</msubsup>" % (base, lo, hi)
			out.append(Item(xml, "script"))
			return
		if sel <= tmOBRACK or sel == tmINTERVAL:
			cs = [self.text(c) for c in chars]
			if sel == tmINTERVAL:
				left, right = (cs + ["", ""])[:2]
			else:
				# 只有一邊的括號只帶那一邊的字元
				left = cs.pop(0) if var & 1 and cs else ""
				right = cs.pop(0) if var & 2 and cs else ""
			body = self.slot(sub(0))
			parts = (tok("mo", left) if left else "") + body + (tok("mo", right) if right else "")
			out.append(Item("<mrow>%s</mrow>" % parts, "fenced"))
			return
		if sel == tmROOT:
			if var & 1 and sub(1) is not None and not sub(1).attrs.get("null"):
				out.append(Item("<mroot>%s%s</mroot>" % (self.slot(sub(0)), self.slot(sub(1))), "root"))
			else:
				out.append(Item("<msqrt>%s</msqrt>" % self.slot(sub(0)), "root"))
			return
		if sel == tmFRACT:
			num, den = self.slot(sub(0)), self.slot(sub(1))
			if var & 2 and var & 4:
				out.append(Item("<mrow>%s<mo>/</mo>%s</mrow>" % (num, den), "frac"))
			elif var & 2:
				out.append(Item("<mfrac bevelled='true'>%s%s</mfrac>" % (num, den), "frac"))
			else:
				out.append(Item("<mfrac>%s%s</mfrac>" % (num, den), "frac"))
			return
		if sel in (tmUBAR, tmOBAR):
			bar = "¯" if sel == tmOBAR else "̲"
			body = self.slot(sub(0))
			if var & 1:
				body = "<%s>%s%s</%s>" % ("mover" if sel == tmOBAR else "munder", body, tok("mo", bar, stretchy="true"), "mover" if sel == tmOBAR else "munder")
			tag = "mover accent='true'" if sel == tmOBAR else "munder accentunder='true'"
			out.append(Item("<%s>%s%s</%s>" % (tag, body, tok("mo", bar, stretchy="true"), tag.split()[0]), "bar"))
			return
		if sel in (tmVEC, tmTILDE, tmHAT, tmARC):
			body = self.slot(sub(0))
			if sel == tmVEC:
				ch = "⇀" if var & 8 else ("↔" if var & 3 == 3 else "←" if var & 1 else "→")
				ch = "↼" if var & 8 and var & 1 and not var & 2 else ch
			else:
				ch = {tmTILDE: "˜", tmHAT: "^", tmARC: "⌢"}[sel]
			if chars:
				c = self.text(chars[0])
				ch = COMBINING.get(c, c) or ch
			if sel == tmVEC and var & 4:
				out.append(Item("<munder accentunder='true'>%s%s</munder>" % (body, tok("mo", ch, stretchy="true")), "accent"))
			else:
				out.append(Item("<mover accent='true'>%s%s</mover>" % (body, tok("mo", ch, stretchy="true")), "accent"))
			return
		if sel in (tmHBRACE, tmHBRACK):
			top = var & 1
			ch = {(tmHBRACE, 1): "︷", (tmHBRACE, 0): "︸", (tmHBRACK, 1): "⎴", (tmHBRACK, 0): "⎵"}[(sel, top)]
			body, label = self.slot(sub(0)), self.slot(sub(1))
			t = "mover" if top else "munder"
			out.append(Item("<%s><%s>%s%s</%s>%s</%s>" % (t, t, body, tok("mo", ch, stretchy="true"), t, label, t), "hbrace"))
			return
		if tmINTEG <= sel <= tmLIM:
			self.bigop(n, sel, var, subs, chars, out)
			return
		if sel == tmARROW:
			ch = self.text(chars[0]) if chars else "→"
			top, bot = self.slot(sub(0)), self.slot(sub(1))
			hasTop, hasBot = var & 4, var & 8
			if hasTop and hasBot:
				out.append(Item("<munderover>%s%s%s</munderover>" % (tok("mo", ch), bot, top), "mo"))
			elif hasTop:
				out.append(Item("<mover>%s%s</mover>" % (tok("mo", ch), top), "mo"))
			elif hasBot:
				out.append(Item("<munder>%s%s</munder>" % (tok("mo", ch), bot), "mo"))
			else:
				out.append(Item(tok("mo", ch), "mo"))
			return
		if sel == tmLDIV:
			body = "<menclose notation='longdiv'>%s</menclose>" % self.slot(sub(0))
			if var & 1 and sub(1) is not None and not sub(1).attrs.get("null"):
				body = ("<mtable><mtr><mtd columnalign='right'>%s</mtd></mtr><mtr><mtd columnalign='right'>%s</mtd></mtr></mtable>"
					% (self.slot(sub(1)), body))
			out.append(Item(body, "ldiv"))
			return
		if sel == tmDIRAC:
			l, r = self.slot(sub(0)), self.slot(sub(1))
			s = ""
			if var & 1:
				s += tok("mo", "〈") + l
			s += tok("mo", "|")
			if var & 2:
				s += r + tok("mo", "〉")
			out.append(Item("<mrow>%s</mrow>" % s, "fenced"))
			return
		if sel == tmSTRIKE:
			notes = []
			if var & 1:
				notes.append("horizontalstrike")
			if var & 2:
				notes.append("updiagonalstrike")
			if var & 4:
				notes.append("downdiagonalstrike")
			out.append(Item("<menclose notation='%s'>%s</menclose>" % (" ".join(notes) or "updiagonalstrike", self.slot(sub(0))), "strike"))
			return
		if sel == tmBOX:
			notes = ["roundedbox"] if var & 1 else []
			for bit, name in ((2, "left"), (4, "right"), (8, "top"), (16, "bottom")):
				if var & bit:
					notes.append(name)
			if not var & 1 and len(notes) == 4:
				notes = ["box"]
			out.append(Item("<menclose notation='%s'>%s</menclose>" % (" ".join(notes), self.slot(sub(0))), "box"))
			return
		# 不認得的樣板：照順序放
		out.append(Item(mrow([Item(self.slot(s)) for s in subs]) if subs else "", "unknown"))

	def bigop(self, n, sel, var, subs, chars, out):
		"""積分、Σ、∏、∪、∩、lim：子物件是 主體、下限、上限、運算符號字元"""
		body = self.slot(subs[0]) if subs else "<mrow></mrow>"
		# 有沒有下限、上限看樣板變化碼（0x10 下限、0x20 上限，MathType 6 實測；1999 年的規格寫 1、2）
		lower = self.slot(subs[1]) if var & 0x10 and len(subs) > 1 and not subs[1].attrs.get("null") else None
		upper = self.slot(subs[2]) if var & 0x20 and len(subs) > 2 and not subs[2].attrs.get("null") else None
		if sel == tmLIM:
			# 主體是 lim、max 這類字，下限、上限放正下方、正上方；後面的式子不在樣板裡
			# 有人用這個樣板做向量：上方（下方）只放一個組合字元 ⃑ → 換成一般字元、當重音（MathCAT 才認得）
			acc = {k: self.accentOf(v) for k, v in (("upper", upper), ("lower", lower)) if v}
			if acc.get("upper") and not lower:
				out.append(Item("<mover accent='true'>%s%s</mover>" % (body, acc["upper"]), "accent"))
				return
			if acc.get("lower") and not upper:
				out.append(Item("<munder accentunder='true'>%s%s</munder>" % (body, acc["lower"]), "accent"))
				return
			if lower and upper:
				out.append(Item("<munderover>%s%s%s</munderover>" % (body, lower, upper), "bigop"))
			elif lower:
				out.append(Item("<munder>%s%s</munder>" % (body, lower), "bigop"))
			elif upper:
				out.append(Item("<mover>%s%s</mover>" % (body, upper), "bigop"))
			else:
				out.append(Item(body, "bigop"))
			return
		ch = self.text(chars[0]) if chars else {tmINTEG: "∫", tmSUM: "∑", tmPROD: "∏", tmCOPROD: "∐",
			tmUNION: "⋃", tmINTER: "⋂"}.get(sel, "∫")
		if sel == tmINTEG:
			# 積分符號照變化碼：幾重、有沒有圈（MathType 不看樣板裡的字元）
			n = var & 3 or 1
			ch = ("∫∬∭" if not var & 0xC else "∮∯∰")[n - 1]
			if var & 0xC == 0x8:
				ch = "∲" if n == 1 else ch
			elif var & 0xC == 0xC:
				ch = "∳" if n == 1 else ch
		opx = tok("mo", ch)
		under = var & 0x40  # 上下限放正上下方（Σ 的樣式），否則放右邊（積分的樣式）
		if lower and upper:
			opx = "<%s>%s%s%s</%s>" % (("munderover", opx, lower, upper, "munderover") if under else ("msubsup", opx, lower, upper, "msubsup"))
		elif lower:
			opx = "<%s>%s%s</%s>" % (("munder", opx, lower, "munder") if under else ("msub", opx, lower, "msub"))
		elif upper:
			opx = "<%s>%s%s</%s>" % (("mover", opx, upper, "mover") if under else ("msup", opx, upper, "msup"))
		out.append(Item("<mrow>%s%s</mrow>" % (opx, body), "bigop"))

	def accentOf(self, xml):
		"""只有一個組合字元（⃑、̅ 這類）的上下限 → 一般字元的 <mo>；不是就 None"""
		m = re.fullmatch(r"<m[io][^>]*>(.)</m[io]>", xml)
		if m and m.group(1) in COMBINING:
			return tok("mo", COMBINING[m.group(1)], stretchy="true")
		return None

	def takeBase(self, out):
		"""上下標的底數：前一個東西；前一個是右括號字元就找回對應的左括號"""
		while out and out[-1].kind == "empty":
			out.pop()
		if not out:
			return "<mrow></mrow>"
		last = out[-1]
		if last.kind == "close" and last.text in PAIRS.values():
			want = [k for k, v in PAIRS.items() if v == last.text]
			depth = 0
			for k in range(len(out) - 1, -1, -1):
				it = out[k]
				if it.kind == "close" and it.text == last.text:
					depth += 1
				elif it.kind == "open" and it.text in want:
					depth -= 1
					if depth == 0:
						group = out[k:]
						del out[k:]
						return "<mrow>%s</mrow>" % "".join(i.xml for i in group)
		out.pop()
		if last.kind == "func":
			return "<mrow>%s</mrow>" % last.xml
		return last.xml

	# ── 疊放、矩陣 ──
	def pile(self, n):
		rows = [self.slot(c) for c in n.children if c.kind == "line"]
		return Item("<mtable>%s</mtable>" % "".join("<mtr><mtd>%s</mtd></mtr>" % r for r in rows), "pile")

	def matrix(self, n):
		rows, cols = n.attrs["rows"], n.attrs["cols"]
		cells = [self.slot(c) for c in n.children if c.kind in ("line", "pile")]
		trs = []
		for r in range(rows):
			tds = "".join("<mtd>%s</mtd>" % (cells[r * cols + c] if r * cols + c < len(cells) else "") for c in range(cols))
			trs.append("<mtr>%s</mtr>" % tds)
		return Item("<mtable>%s</mtable>" % "".join(trs), "matrix")


def fixPrescripts(xml_items):
	return xml_items


def convert(inline, records):
	c = Converter()
	items = []
	for r in records:
		if r.kind == "line":
			items.extend(c.line(r))
		elif r.kind == "pile":
			items.append(c.pile(r))
		elif r.kind == "matrix":
			items.append(c.matrix(r))
	# 前置上下標：{BASE} 換成後面那一個
	out = []
	k = 0
	while k < len(items):
		it = items[k]
		if it.kind == "prescript" and k + 1 < len(items):
			out.append(Item(it.xml.replace("{BASE}", items[k + 1].xml, 1), "script"))
			k += 2
			continue
		out.append(it)
		k += 1
	body = "".join(i.xml for i in out)
	disp = "" if inline else " display='block'"
	return "<math xmlns='http://www.w3.org/1998/Math/MathML'%s><mrow>%s</mrow></math>" % (disp, body)


def fromEquationNative(stream):
	inline, recs = mtef.fromEquationNative(stream)
	return convert(inline, recs)
