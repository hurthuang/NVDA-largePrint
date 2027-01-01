# MTEF 讀取：二進位 → 記錄樹
# MTEF 5（MathType 5 以後）：格式參考 Design Science 的 MTEF 5 說明，與 jure/mathtype（MIT）的讀法
# MTEF 3（Microsoft 方程式 3.0）：Reader3，讀完整理成 MTEF 5 的寫法（docs/notes/equation3.md）
import struct

END, LINE, CHAR, TMPL, PILE, MATRIX, EMBELL, RULER, FONT_STYLE_DEF, SIZE = range(10)
FULL, SUB, SUB2, SYM, SUBSYM, COLOR, COLOR_DEF, FONT_DEF, EQN_PREFS, ENCODING_DEF = range(10, 20)
FUTURE = 100

OPT_NUDGE = 0x08
OPT_CHAR_EMBELL = 0x01
OPT_CHAR_FUNC_START = 0x02
OPT_CHAR_ENC_CHAR_8 = 0x04
OPT_CHAR_ENC_CHAR_16 = 0x10
OPT_CHAR_ENC_NO_MTCODE = 0x20
OPT_LINE_NULL = 0x01
OPT_LINE_LSPACE = 0x04
OPT_LP_RULER = 0x02


class Node:
	__slots__ = ("kind", "options", "children", "attrs")

	def __init__(self, kind, options=0):
		self.kind = kind
		self.options = options
		self.children = []
		self.attrs = {}

	def __repr__(self):
		return "<%s %s %d>" % (self.kind, self.attrs, len(self.children))


class Reader:
	def __init__(self, data):
		self.d = data
		self.p = 0

	def u8(self):
		v = self.d[self.p]
		self.p += 1
		return v

	def u16(self):
		v = struct.unpack_from("<H", self.d, self.p)[0]
		self.p += 2
		return v

	def stringz(self):
		e = self.d.index(b"\0", self.p)
		s = self.d[self.p:e]
		self.p = e + 1
		return s.decode("latin-1")

	def mtuint(self):
		v = self.u8()
		if v == 0xFF:
			v = self.u16()
		return v

	def nudge(self):
		dx, dy = self.u8(), self.u8()
		if dx == 128 and dy == 128:
			dx, dy = self.u16(), self.u16()
		return dx, dy

	def ruler(self):
		n = self.u8()
		for _ in range(n):
			self.u8()
			self.u16()

	def records(self):
		"""讀一串記錄，直到 END；回傳 Node 清單（不含 END）"""
		out = []
		while self.p < len(self.d):
			r = self.record()
			if r is None:
				break
			if r is not False:
				out.append(r)
		return out

	def record(self):
		t = self.u8()
		if t == END:
			return None
		if t == LINE:
			o = self.u8()
			n = Node("line", o)
			if o & OPT_NUDGE:
				self.nudge()
			if o & OPT_LINE_LSPACE:
				self.u16()
			if o & OPT_LP_RULER:
				self.ruler()
			if not o & OPT_LINE_NULL:
				n.children = self.records()
			else:
				n.attrs["null"] = True
			return n
		if t == CHAR:
			o = self.u8()
			n = Node("char", o)
			if o & OPT_NUDGE:
				self.nudge()
			n.attrs["typeface"] = (self.u8() + 128) & 0xFF
			n.attrs["mtcode"] = None if o & OPT_CHAR_ENC_NO_MTCODE else self.u16()
			if o & OPT_CHAR_ENC_CHAR_8:
				n.attrs["fontpos"] = self.u8()
			elif o & OPT_CHAR_ENC_CHAR_16:
				n.attrs["fontpos"] = self.u16()
			if o & OPT_CHAR_EMBELL:
				n.attrs["embell"] = [e.attrs["embell"] for e in self.records() if e.kind == "embell"]
			return n
		if t == TMPL:
			o = self.u8()
			n = Node("tmpl", o)
			if o & OPT_NUDGE:
				self.nudge()
			n.attrs["selector"] = self.u8()
			v = self.u8()
			if v & 0x80:
				v = (v & 0x7F) | (self.u8() << 8)
			n.attrs["variation"] = v
			n.attrs["topt"] = self.u8()
			n.children = self.records()
			return n
		if t == PILE:
			o = self.u8()
			n = Node("pile", o)
			if o & OPT_NUDGE:
				self.nudge()
			n.attrs["halign"] = self.u8()
			n.attrs["valign"] = self.u8()
			if o & OPT_LP_RULER:
				self.ruler()
			n.children = self.records()
			return n
		if t == MATRIX:
			o = self.u8()
			n = Node("matrix", o)
			if o & OPT_NUDGE:
				self.nudge()
			n.attrs["valign"] = self.u8()
			n.attrs["h_just"] = self.u8()
			n.attrs["v_just"] = self.u8()
			rows, cols = self.u8(), self.u8()
			n.attrs["rows"], n.attrs["cols"] = rows, cols
			n.attrs["row_parts"] = [self.u8() for _ in range((rows + 4) // 4)]
			n.attrs["col_parts"] = [self.u8() for _ in range((cols + 4) // 4)]
			n.children = self.records()
			return n
		if t == EMBELL:
			o = self.u8()
			n = Node("embell", o)
			if o & OPT_NUDGE:
				self.nudge()
			n.attrs["embell"] = self.u8()
			return n
		if t == RULER:
			self.ruler()
			return False
		if t == FONT_STYLE_DEF:
			self.mtuint()
			self.u8()
			return False
		if t == SIZE:
			s = self.u8()
			if s == 101:
				self.u16()
			elif s == 100:
				self.u8()
				self.u16()
			else:
				self.u8()
			n = Node("size")
			n.attrs["lsize"] = s
			return n
		if t in (FULL, SUB, SUB2, SYM, SUBSYM):
			n = Node("size")
			n.attrs["lsize"] = t - FULL
			return n
		if t == COLOR:
			self.mtuint()
			return False
		if t == COLOR_DEF:
			o = self.u8()
			for _ in range(4 if o & 1 else 3):
				self.u16()
			if o & 4:
				self.stringz()
			return False
		if t == FONT_DEF:
			self.mtuint()
			self.stringz()
			return False
		if t == EQN_PREFS:
			self.eqnPrefs()
			return False
		if t == ENCODING_DEF:
			self.stringz()
			return False
		if t >= FUTURE:
			n = self.mtuint() if t == 102 else self.u8()
			if t == 102:
				self.stringz()
				self.stringz()
			else:
				self.p += n
			return False
		raise ValueError("unknown record %d at %d" % (t, self.p - 1))

	def eqnPrefs(self):
		self.u8()  # options

		def nibbles(count):
			# 每個值：單位 1 個 nibble，再一串 nibble 到 0xF 為止；高半位元組先讀，結束後對齊位元組
			half = None
			for _ in range(count):
				first = True
				while True:
					if half is None:
						b = self.u8()
						nib, half = b >> 4, b & 0xF
					else:
						nib, half = half, None
					if first:
						first = False
						continue
					if nib == 0xF:
						break
		nibbles(self.u8())
		nibbles(self.u8())
		for _ in range(self.u8()):
			if self.u8():
				self.u8()


class Reader3(Reader):
	"""MTEF 3（Microsoft 方程式 3.0、MathType 3）：記錄的第一個位元組低 4 位元是類型、高 4 位元是選項。
	格式參考 LibreOffice starmath/source/mathtype.cxx（MPL-2.0）的讀法，樣板與變化碼的意思用 3,200 個考卷裡的物件對過"""
	X_LMOVE, X_AUTO, X_EMBELL, X_NULL = 0x80, 0x10, 0x20, 0x10

	def record(self):
		tag = self.u8()
		t, o = tag & 0x0F, tag & 0xF0
		if t == END:
			return None
		if o & self.X_LMOVE and LINE <= t <= EMBELL:
			self.nudge()
		if t == LINE:
			n = Node("line")
			if o & self.X_NULL:
				n.attrs["null"] = True
			else:
				n.children = self.records()
			return n
		if t == CHAR:
			n = Node("char", OPT_CHAR_FUNC_START if o & self.X_AUTO else 0)
			n.attrs["typeface"] = (self.u8() + 128) & 0xFF
			n.attrs["mtcode"] = self.u16()
			if o & self.X_EMBELL:
				n.attrs["embell"] = [e.attrs["embell"] for e in self.records() if e.kind == "embell"]
			return n
		if t == TMPL:
			n = Node("tmpl")
			n.attrs["selector"] = self.u8()
			n.attrs["variation"] = self.u8()
			n.attrs["topt"] = self.u8()
			n.children = self.records()
			return n
		if t == PILE:
			n = Node("pile")
			n.attrs["halign"] = self.u8()
			n.attrs["valign"] = self.u8()
			n.children = self.records()
			return n
		if t == MATRIX:
			n = Node("matrix")
			n.attrs["valign"] = self.u8()
			n.attrs["h_just"] = self.u8()
			n.attrs["v_just"] = self.u8()
			rows, cols = self.u8(), self.u8()
			n.attrs["rows"], n.attrs["cols"] = rows, cols
			# 每列、每欄的格線：(個數＋1)×2 位元
			self.p += ((rows + 1) * 2 + 7) // 8 + ((cols + 1) * 2 + 7) // 8
			n.children = self.records()
			return n
		if t == EMBELL:
			n = Node("embell")
			n.attrs["embell"] = self.u8()
			return n
		if t == RULER:
			self.ruler()
			return False
		if t == 8:  # 字型：字體、樣式、名稱
			self.u8()
			self.u8()
			self.stringz()
			return False
		if t == SIZE or FULL <= t <= SUBSYM:
			self.p -= 1
			return Reader.record(self)
		raise ValueError("unknown record %d at %d" % (t, self.p - 1))


# MTEF 3 的樣板選擇碼（跟 MTEF 5 不一樣，多了 5 種區間括號）→ MTEF 5
(T3_ANGLE, T3_PAREN, T3_BRACE, T3_BRACK, T3_BAR, T3_DBAR, T3_FLOOR, T3_CEILING,
	T3_LBLB, T3_RBRB, T3_RBLB, T3_LBRP, T3_LPRB, T3_ROOT, T3_FRACT, T3_SCRIPT, T3_UBAR,
	T3_OBAR, T3_LARROW, T3_RARROW, T3_BARROW, T3_SINT, T3_DINT, T3_TINT, T3_SSINT,
	T3_DSINT, T3_TSINT, T3_UHBRACE, T3_LHBRACE, T3_SUM, T3_ISUM, T3_PROD, T3_IPROD,
	T3_COPROD, T3_ICOPROD, T3_UNION, T3_IUNION, T3_INTER, T3_IINTER, T3_LIM, T3_LDIV,
	T3_SLFRACT, T3_INTOP, T3_SUMOP, T3_LSCRIPT, T3_DIRAC, T3_UARROW, T3_OARROW, T3_OARC) = range(49)
# MTEF 5 的選擇碼（同 tomathml.py）
T5_INTERVAL, T5_ROOT, T5_FRACT, T5_UBAR, T5_OBAR, T5_ARROW, T5_INTEG = range(9, 16)
T5_SUM, T5_PROD, T5_COPROD, T5_UNION, T5_INTER, T5_INTOP, T5_SUMOP, T5_LIM = range(16, 24)
T5_HBRACE, T5_HBRACK, T5_LDIV, T5_SUB, T5_SUP, T5_SUBSUP, T5_DIRAC, T5_VEC = range(24, 32)
T5_ARC = 34
_INTERVAL3 = {T3_LBLB: "[[", T3_RBRB: "]]", T3_RBLB: "][", T3_LBRP: "[)", T3_LPRB: "(]"}
_BIGOP3 = {T3_SUM: (T5_SUM, True), T3_ISUM: (T5_SUM, False), T3_PROD: (T5_PROD, True), T3_IPROD: (T5_PROD, False),
	T3_COPROD: (T5_COPROD, True), T3_ICOPROD: (T5_COPROD, False), T3_UNION: (T5_UNION, True),
	T3_IUNION: (T5_UNION, False), T3_INTER: (T5_INTER, True), T3_IINTER: (T5_INTER, False)}
# MTEF 3 的空白（EB00～EB08）、可伸縮的直線（EC07、EC08）→ MTEF 5 的字元碼
_CODES3 = dict((0xEB00 + k, 0xEF00 + k) for k in range(9))
_CODES3.update({0xEC07: 0x7C, 0xEC08: 0x7C})
_FN_TEXT, _FN_SYMBOL, _FN_NUMBER, _FN_TEXT_FE = 1, 6, 8, 12


def _slots(n):
	return [c for c in n.children if c.kind in ("line", "pile")]


def _filled(s):
	return s is not None and not s.attrs.get("null") and bool(s.children)


def _nullLine():
	n = Node("line")
	n.attrs["null"] = True
	return n


def _fix3(nodes):
	"""MTEF 3 的記錄樹（就地）改成 MTEF 5 的寫法，tomathml 不用分版本"""
	for n in nodes:
		_fix3(n.children)
		if n.kind == "char":
			c = n.attrs["mtcode"]
			c = _CODES3.get(c, c)
			if 0xFF01 <= c <= 0xFF5E:
				# 用中文輸入法打的全形＋－＝（）１２：換成半形，不是字母的不當文字
				c = 0x2212 if c == 0xFF0D else c - 0xFEE0
				if n.attrs["typeface"] in (_FN_TEXT, _FN_TEXT_FE) or n.attrs["typeface"] > 24:
					n.attrs["typeface"] = _FN_NUMBER if chr(c).isdigit() else _FN_SYMBOL if not chr(c).isalpha() else _FN_TEXT
			elif c == 0x3000:
				c = 0xEF02
			n.attrs["mtcode"] = c
		elif n.kind == "tmpl":
			_fixTemplate3(n)


def _fixTemplate3(n):
	sel, var = n.attrs["selector"], n.attrs["variation"]
	subs = _slots(n)
	if sel <= T3_CEILING:
		# 括號：0 兩邊都有、1 只有左邊、2 只有右邊（MTEF 5 是位元 1 左、2 右）
		n.attrs["variation"] = {0: 3}.get(var, var & 3)
	elif sel in _INTERVAL3:
		n.attrs["selector"], n.attrs["variation"] = T5_INTERVAL, 3
		if not [c for c in n.children if c.kind == "char"]:
			for ch in _INTERVAL3[sel]:
				c = Node("char")
				c.attrs.update(typeface=22, mtcode=ord(ch))
				n.children.append(c)
	elif sel == T3_ROOT:
		# 幾次方根但根指數空著（考卷裡有）：當平方根
		n.attrs["selector"] = T5_ROOT
		n.attrs["variation"] = var & 1 if len(subs) > 1 and _filled(subs[1]) else 0
	elif sel == T3_FRACT:
		n.attrs["selector"], n.attrs["variation"] = T5_FRACT, 0
	elif sel == T3_SLFRACT:
		n.attrs["selector"], n.attrs["variation"] = T5_FRACT, 6
	elif sel in (T3_SCRIPT, T3_LSCRIPT):
		# 0 上標、1 下標、2 上下標；子物件都是 下標、上標。寫在左邊的（同位素）是 MTEF 5 的前置上下標
		n.attrs["selector"] = {0: T5_SUP, 1: T5_SUB}.get(var, T5_SUBSUP)
		n.attrs["variation"] = 1 if sel == T3_LSCRIPT else 0
	elif sel in (T3_UBAR, T3_OBAR):
		n.attrs["selector"] = T5_UBAR if sel == T3_UBAR else T5_OBAR
		n.attrs["variation"] = var & 1
		_charsIntoBody(n)
	elif sel in (T3_LARROW, T3_RARROW, T3_BARROW):
		# 箭頭上面（變化碼 1：下面）寫字，化學反應式常用
		n.attrs["selector"] = T5_ARROW
		if not [c for c in n.children if c.kind == "char"]:
			c = Node("char")
			c.attrs.update(typeface=22, mtcode=ord({T3_LARROW: "←", T3_RARROW: "→", T3_BARROW: "↔"}[sel]))
			n.children.append(c)
		if var & 1:
			n.children.insert(0, _nullLine())
			n.attrs["variation"] = 8
		else:
			n.attrs["variation"] = 4
	elif sel in (T3_OARROW, T3_UARROW):
		# 上方（下方）箭頭：變化碼 1 →（射線）、2 ↔（直線；考卷附的預覽圖兩頭都畫箭頭）。考卷裡沒有別的變化碼，當 →
		n.attrs["selector"] = T5_VEC
		n.attrs["variation"] = (3 if var == 2 else 0) | (4 if sel == T3_UARROW else 0)
	elif sel == T3_OARC:
		n.attrs["selector"], n.attrs["variation"] = T5_ARC, 0
	elif T3_SINT <= sel <= T3_TSINT:
		count = (sel - T3_SINT) % 3 + 1
		scripts = sel >= T3_SSINT
		n.attrs["selector"] = T5_INTEG
		n.attrs["variation"] = count | (_limits(subs) if scripts else 0)
	elif sel in _BIGOP3:
		sel5, under = _BIGOP3[sel]
		n.attrs["selector"] = sel5
		n.attrs["variation"] = _limits(subs) | (0x40 if under else 0)
	elif sel == T3_LIM:
		n.attrs["selector"], n.attrs["variation"] = T5_LIM, _limits(subs)
	elif sel in (T3_UHBRACE, T3_LHBRACE):
		n.attrs["selector"], n.attrs["variation"] = T5_HBRACE, 1 if sel == T3_UHBRACE else 0
	elif sel == T3_LDIV:
		n.attrs["selector"] = T5_LDIV
	elif sel == T3_DIRAC:
		n.attrs["selector"], n.attrs["variation"] = T5_DIRAC, 3
	else:
		n.attrs["selector"] = 0xFF  # 不認得：tomathml 照順序放子物件


def _limits(subs):
	"""主體、下限、上限 → MTEF 5 的變化碼位元（0x10 下限、0x20 上限）"""
	v = 0
	if len(subs) > 1 and _filled(subs[1]):
		v |= 0x10
	if len(subs) > 2 and _filled(subs[2]):
		v |= 0x20
	return v


def _charsIntoBody(n):
	"""底線、頂線樣板裡多出來的字元（考卷裡有 \\overline{A}B 這種寫法）放回第一個子物件"""
	subs = _slots(n)
	extra = [c for c in n.children if c.kind == "char"]
	if extra and subs:
		n.children = [c for c in n.children if c.kind != "char"]
		subs[0].attrs.pop("null", None)
		subs[0].children.extend(extra)


def parse3(mtef):
	"""MTEF 3 資料 → (是否行內, 最上層記錄清單)，記錄樹跟 MTEF 5 的寫法一樣"""
	r = Reader3(mtef)
	r.p = 5  # 版本、平台、產品、產品版本、子版本
	recs = r.records()
	_fix3(recs)
	# 沒有行內、獨立成行的旗標；方程式 3.0 在考卷裡都是跟文字排在一起
	return True, recs


def parse(mtef):
	"""MTEF 5 資料（不含 28 位元組 OLE 標頭）→ (是否行內, 最上層記錄清單)；MTEF 3 交給 parse3"""
	if mtef[0] == 3:
		return parse3(mtef)
	if mtef[0] != 5:
		raise ValueError("MTEF version %d" % mtef[0])
	r = Reader(mtef)
	r.p = 5
	r.stringz()  # application key
	inline = r.u8() == 1
	return inline, r.records()


def fromEquationNative(stream):
	hl = struct.unpack_from("<H", stream, 0)[0]
	return parse(stream[hl:])
