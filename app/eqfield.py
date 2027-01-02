# Word 的 EQ 欄位（舊考卷常用：\f 分數、\r 根號、\x\to 線段、\b\lc\{(\a\al(…)) 聯立方程式…）→ LaTeX
# 改寫自 vi-tools shared.js 的 evalWordEq（版面整理的寫法，wordEqMath 開著），兩邊要一起改：
#   \f(a,b) → \frac、\r(,x)／\r(3,x) → \sqrt、\x\to(AB) 與 \o(¯,AB) → \overline、\o(︵,AB) → 弧、
#   \o\ac(　,X) → X、\b\lc\{(\a\al(…)) → cases、其他括號 → \left…matrix…\right、\a → matrix、
#   \s\up／\s\do → ^{}、_{}（\o 裡的 \s\up 是注音，丟掉）、欄位碼裡用 Word 上標／下標排的字 → ^{}、_{}
# 不是算式的（注音 \o(\s\up(ㄅ),字)、圈號 \o\ac(○,1)）回傳 None。
#
# Copyright (C) 2026 hurt
# This file is covered by the GNU General Public License version 2.
import re

# 欄位碼裡用 Word 上標／下標排的字：呼叫的人用這兩組記號包起來（codeWithScripts）
SUP, SUB, SCRIPT_END = "\x0e", "\x0f", "\x07"
_UP, _UP_END, _DN, _DN_END = "\x01", "\x02", "\x05", "\x06"
_ROW, _COL, _ARR_END = "\x10", "\x11", "\x12"
_MATH, _MATH_END = "\x03", "\x04"
_BAR = re.compile(r"^[¯‾￣＿_－―─]+$")
_ARC = re.compile(r"^[︵⌒⁀]+$")
_ARROW = re.compile(r"^[－\-−―─]*[→⇀]$")
_LINE = re.compile(r"^(?:↔|←[－\-−―─]*→)$")  # 直線 AB；vi-tools 還沒有（2027-01-01）
_BLANK = re.compile(r"^[\s\u3000]*$")
_DELIM = {"{": "\\{", "}": "\\}", "｛": "\\{", "｝": "\\}", "(": "(", ")": ")", "[": "[", "]": "]",
	"|": "|", "<": "\\langle", ">": "\\rangle"}
_PAIR = {"(": ")", "[": "]", "{": "}", "<": ">", "|": "|"}


def _unmark(s):
	return s.replace(_MATH, "").replace(_MATH_END, "").strip()


def _noScript(a):
	"""原本的做法：只丟 \\s\\up（注音）"""
	return re.sub(_UP + "[^" + _UP_END + "]*" + _UP_END, "", a)


class _Eq:
	def __init__(self, s):
		self.s = s
		self.i = 0
		self.tex = False

	def seq(self, stops):
		s, out = self.s, []
		while self.i < len(s):
			c = s[self.i]
			if c in stops:
				break
			if c == "\\":
				nxt = s[self.i + 1] if self.i + 1 < len(s) else ""
				if nxt.isascii() and nxt.isalpha():
					out.append(self.cmd())
					continue
				out.append(nxt)  # \, \( \) 等跳脫字元
				self.i += 2
				continue
			if c == "(":
				self.i += 1
				out.append("(" + self.seq(")") + ")")
				self.i += 1
				continue
			if c == _MATH:
				e = s.find(_MATH_END, self.i)
				end = len(s) if e < 0 else e + 1
				out.append(s[self.i:end])
				self.i = end
				continue
			out.append(c)
			self.i += 1
		return "".join(out)

	def cmd(self):
		s = self.s
		name = re.match(r"\\([a-zA-Z]+)", s[self.i:])
		self.i += len(name.group(0))
		opts, brk, num = [], {}, {}
		while True:
			om = re.match(r"\s*\\([a-zA-Z]+)\s*(-?\d+)?", s[self.i:])
			if not om:
				break
			o = om.group(1).lower()
			opts.append(o)
			if om.group(2):
				num[o] = int(om.group(2))
			self.i += len(om.group(0))
			if re.match(r"^[lrb]c$", o):  # \lc\{ 括號字元（可能有反斜線）
				c0 = s[self.i] if self.i < len(s) else ""
				c1 = s[self.i + 1] if self.i + 1 < len(s) else ""
				if c0 == "\\" and c1 and not (c1.isascii() and c1.isalpha()):
					brk[o] = c1
					self.i += 2
				elif c0 and not re.match(r"[\s(\\]", c0):
					brk[o] = c0
					self.i += 1
		while self.i < len(s) and s[self.i] == " ":
			self.i += 1
		args = []
		if self.i < len(s) and s[self.i] == "(":
			self.i += 1
			while True:
				args.append(self.seq(",)"))
				if self.i < len(s) and s[self.i] == ",":
					self.i += 1
					continue
				self.i += 1
				break
		n = name.group(1).lower()
		if n == "o":
			# 用 \s\up 把 ︵、¯、－→ 往上移疊在字母上（弧、線段、射線）：不是注音，取出符號。vi-tools 還沒有（2026-12-20）
			args = [_lifted(a) for a in args]
			plain = [a for a in (_noScript(a).strip() for a in args) if a]
			shape = next((k for k, a in enumerate(plain) if re.match(r"^[○◯]$", a)), -1)
			if len(plain) == 2 and shape >= 0 and re.match(r"^\d+$", plain[1 - shape]):
				k = int(plain[1 - shape])
				if 1 <= k <= 20:
					return chr(0x245F + k)
			alls = [_noScript(a) for a in args]
			keep = [a for a in alls if not _BLANK.match(a)]
			if len(keep) == 1 and len(alls) >= 2:  # \o\ac(　,\F(1,2))：空白疊字只是外框
				return keep[0].strip()
			if len(plain) == 2:
				k = next((j for j, a in enumerate(plain) if _BAR.match(a) or _ARC.match(a) or _ARROW.match(a) or _LINE.match(a)), -1)
				body = re.sub("[" + _DN + _DN_END + "]", "", plain[1 - k]) if k >= 0 else ""
				if k >= 0 and body and re.match(r"^[A-Za-z0-9′'\s\x03\x04\x0e\x0f\x07\\{}^_]+$", body) and re.search(r"[A-Za-z0-9]", body):
					self.tex = True
					b = re.sub(r"\s+", "", _unmark(body)).replace("′", "'")
					cmd = "\\overline{" if _BAR.match(plain[k]) else "\\overrightarrow{" if _ARROW.match(plain[k]) else "\\overleftrightarrow{" if _LINE.match(plain[k]) else "\\overset{\\frown}{"
					return cmd + b + "}"
			return "".join(plain)
		if n == "s":
			if "up" in opts:
				return _UP + "".join(args) + _UP_END
			if "do" in opts:
				return _DN + "".join(args) + _DN_END
			return "".join(args)
		if n == "f":
			if len(args) == 2:
				self.tex = True
				return "\\frac{" + _unmark(args[0]) + "}{" + _unmark(args[1]) + "}"
			return "".join(args)
		if n == "x":  # 框線：\to 上橫線＝線段 AB
			if "to" in opts and len(opts) == 1:
				self.tex = True
				return "\\overline{" + _unmark("".join(args)) + "}"
			return "".join(args)
		if n == "r":
			if 1 <= len(args) <= 2:
				self.tex = True
				rad = _unmark(args[-1])
				deg = _unmark(args[0]).strip() if len(args) == 2 else ""
				return ("\\sqrt[" + deg + "]{" if deg else "\\sqrt{") + rad + "}"
			return "".join(args)
		if n == "a":  # 陣列：一列一個參數（\co2 兩欄）；外面有 \b 時收成 cases，沒有就是 matrix
			if len(args) >= 2:
				cols = max(1, num.get("co", 1))
				rows = [_COL.join(a.strip() for a in args[k:k + cols]) for k in range(0, len(args), cols)]
				return _ROW + _ROW.join(rows) + _ARR_END
			return "，".join(args)
		if n == "b":
			inner = ",".join(args)
			anyBrk = any(re.match(r"^[lrb]c$", o) for o in opts)
			L = brk.get("bc") or brk.get("lc") or ("" if anyBrk else "(")
			if brk.get("bc"):
				R = _PAIR.get(brk["bc"], brk["bc"])
			else:
				R = brk.get("rc") or ("" if anyBrk else ")")
			arr = re.match(r"^\s*" + _ROW + "([\\s\\S]*)" + _ARR_END + r"\s*$", inner)
			if arr:
				self.tex = True
				rows = [" & ".join(_unmark(c) for c in r.split(_COL)) for r in arr.group(1).split(_ROW)]
				if re.search("[{｛]", L) and not R:
					return "\\begin{cases}" + "\\\\".join(rows) + "\\end{cases}"
				return _delim(L, "left") + "\\begin{matrix}" + "\\\\".join(rows) + "\\end{matrix}" + _delim(R, "right")
			return L + inner + R
		return "".join(args)


def _lifted(a):
	"""整個參數只是 \\s\\up 包著弧、橫線、箭頭符號 → 符號本身"""
	m = re.fullmatch(r"\s*" + _UP + "([^" + _UP_END + "]*)" + _UP_END + r"\s*", a)
	if m:
		t = m.group(1).strip()
		if _BAR.match(t) or _ARC.match(t) or _ARROW.match(t) or _LINE.match(t):
			return t
	return a


def _delim(c, side):
	return "\\" + side + (_DELIM.get(c, c) if c else ".")


def toLatex(code):
	"""EQ 欄位碼（可以含 SUP／SUB…SCRIPT_END 記號）→ LaTeX；不是算式（注音、圈號、只有字）回傳 None"""
	out, isMath = _evaluate(code)
	if not isMath:
		return None
	# 全形英數、運算符號換半形（＋ 留著；LaTeX 特殊字元 ＃＄％＆＼＾＿｛｜｝～ 不換）
	return re.sub("[\uFF01\uFF02\uFF07-\uFF3B\uFF3D\uFF40-\uFF5A]", lambda m: chr(ord(m.group(0)) - 0xFEE0), _unmark(out))


def toText(code):
	"""不是算式的 EQ 欄位 → 看得到的字：題號 \\o(　,１.)、圈號 \\o\\ac(○,1) → ①；注音只留國字。算式回傳 None"""
	out, isMath = _evaluate(code)
	return None if isMath else _unmark(out).strip("\u3000 ")


def _evaluate(code):
	"""欄位碼 → (LaTeX 或文字, 是不是算式)"""
	# Word 的欄位碼連裡面的欄位一起給（分子、分母各是一個 EQ 欄位）：\x13 欄位碼 \x14 結果 \x15；
	# 結果丟掉、裡面的「EQ」拿掉，裡面的分數、根號就接在外層裡（vi-tools 讀 docx 是另外算好再放進去，結果一樣）
	code = re.sub("\x14[^\x13\x14\x15]*(?=\x15)", "", code)
	code = re.sub(r"\x13\s*eq\b", "", code, flags=re.I).replace("\x13", "").replace("\x15", "")
	s = re.sub(r"^\s*eq\b", "", code, flags=re.I)
	s = re.sub(r'\\\*\s*("[^"]*"|\S+)', "", s)
	e = _Eq(s)
	out = e.seq("")
	# 10⁻³ 常分成「－」「3」兩個上標 run：接起來
	same = re.compile("([" + SUP + SUB + "])([^" + SCRIPT_END + "]*)" + SCRIPT_END + r"\1")
	while same.search(out):
		out = same.sub(r"\1\2", out)

	def script(m):
		if m.group(1):
			k, a = (_UP if m.group(1) == _UP else _DN), m.group(2)
		else:
			k, a = (_UP if m.group(3) == SUP else _DN), m.group(4)
		if _BLANK.match(a):  # 空白的只是排版
			return ""
		e.tex = True
		return ("^{" if k == _UP else "_{") + _unmark(a).strip() + "}"
	out = re.sub("([" + _UP + _DN + "])([^" + _UP_END + _DN_END + "]*)[" + _UP_END + _DN_END + "]|([" + SUP + SUB + "])([^"
		+ SCRIPT_END + "]*)" + SCRIPT_END, script, out)

	def matrix(m):  # 外面沒有 \b 的 \a
		e.tex = True
		return "\\begin{matrix}" + "\\\\".join(" & ".join(_unmark(c) for c in r.split(_COL)) for r in m.group(1).split(_ROW)) + "\\end{matrix}"
	out = re.sub(_ROW + "([^" + _ARR_END + "]*)" + _ARR_END, matrix, out)
	out = re.sub("[\x01\x02\x05-\x07\x0e-\x12]", "", out).strip()
	return out, e.tex


def toMathMl(latex):
	"""LaTeX → MathML（NVDA 內附的 latex2mathml，nemethWord 的 LibreOffice 也用它）"""
	from latex2mathml.converter import convert

	return convert(latex)
