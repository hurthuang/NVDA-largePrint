# MathCAT（0.7.2）念錯的地方。測試：tests/test_mathfix.py
#
# * prepare：意思會念錯的，先改 MathML 再給它（中文、英文都用）。只給念法用，畫面照原本的 MathML 畫。
# * wording：中文用語跟台灣課本不一樣的。依據：國教院《數學領域課程手冊（定稿版）》——「a 的絕對值」、「小於或等於」、
#   「C n 取 m」「P n 取 m」、「以 a 為底」、「全等於」、平方公分／公里／毫升。單一符號的用語改在念法檔裡（getmath.py 的 WORDS）。

import re
from xml.etree import ElementTree

NS = "http://www.w3.org/1998/Math/MathML"
ElementTree.register_namespace("", NS)
from language import FORMULA  # noqa: E402

_HALF = {c: c - 0xFEE0 for c in range(0xFF01, 0xFF5F) if chr(c) not in "，．"}
_HALF.update({ord("│"): "|", ord("︱"): "|"})
_ROMAN = "cdilmvxCDILMVX"
_SETS = tuple("∈∉⊂⊆⊄∪∩")
_RELATIONS = "=<>≤≥≦≧≠≈≅∽~→⇒⇔,，;:∶"


def _name(e):
	return e.tag.rpartition("}")[2]


_ACCENTS = {"\u20d7": "→", "\u20d1": "⇀", "\u20e1": "↔"}  # Word 疊在字上面的箭頭
_FENCES = {("(", ")"), ("[", "]"), ("(", "]"), ("[", ")"), ("{", "}"), ("|", "|"), ("∣", "∣")}


def _op(e):
	"""運算符號；不是的話是空字串。"""
	return (e.text or "").strip() if _name(e) == "mo" else ""


def prepare(mathml, lang="zh"):
	try:
		root = ElementTree.fromstring(mathml)
	except ElementTree.ParseError:
		return mathml
	for e in root.iter():
		if _name(e) in ("mo", "mi", "mn") and e.text:
			e.text = e.text.translate(_HALF)
			if _name(e) == "mo":
				e.text = _ACCENTS.get(e.text.strip(), e.text)
		# c＞d 整個算式都是羅馬數字的字母：會念成「100 大於 500」。說明它就叫 c；緊接在數字後面的不用（5 m 是單位）
		mixed = _mixedCase(e)
		for a, b in zip([None, *e], e):
			if _name(b) == "mi" and (b.text or "").strip() in tuple(_ROMAN) and "intent" not in b.attrib and (a is None or _name(a) != "mn") and b not in mixed:
				b.set("intent", b.text.strip())
	for e in root.iter():
		if _name(e) in ("mover", "munder", "munderover"):
			for i in range(1, len(e)):  # Word 的「上方放字」會把箭頭、弧多包一層 mrow
				while _name(e[i]) in ("mrow", "mstyle") and len(e[i]) == 1:
					e[i] = e[i][0]
	if lang == "zh":
		_marks(root)
	for e in list(root.iter()):
		_fence(e)
	for e in root.iter():
		for a, b in zip([None, *e], e):
			if _name(b) == "mfenced" and len(b) == 1 and _name(b[0]) == "mrow":
				b[0].set("open", b.get("open", "("))  # 括號裡的那一排：知道自己在哪種括號裡、前面是什麼
				b[0].set("before", "" if a is None else (a.text or "").strip())
	for e in list(root.iter()):
		if len(e) > 1 and _name(e) in ("mrow", "math", "mstyle", "mtd", "msqrt", "mfenced", "mpadded", "menclose"):
			_percent(e)
			_vertical(e)
			_bars(e)
			_ratio(e)
			_pair(e)
			if lang == "zh":
				_similar(e)
				_cases(e)
	for row in list(root.iter()):
		kids = list(row)
		single = {x for x in kids if _isAbs(x) and not _long(x)}
		for before2, before, e in zip([None, None, *kids], [None, *kids], kids):
			if before2 in single and e in single:
				continue  # ｜a｜－｜b｜
			if _isAbs(e) and (any(_isAbs(x) for x in e.iter() if x is not e) or lang == "zh" and (_long(e) or before is not None and (_op(before) in tuple("-−") or _name(before) in ("mn", "mi")))):
				_spellOut(e, lang)
	for e in root.iter():
		if _name(e) == "mrow":
			e.attrib.pop("open", None)
			e.attrib.pop("before", None)
	return ElementTree.tostring(root, encoding="unicode")


def _mixedCase(row):
	"""緊接在一起、大小寫都有的字母：化學式 NaCl、CaCO₃。MathCAT 會把它們併成元素，標了 intent 會少念一個字。"""
	out, run = set(), []
	for e in [*row, None]:
		c = (e.text or "").strip() if e is not None and _name(e) == "mi" else ""
		if len(c) == 1 and c.isascii() and c.isalpha():
			run.append(e)
			continue
		if len({x.text.strip().isupper() for x in run}) > 1:
			out.update(run)
		run = []
	return out


def _fence(e):
	"""Word 的括號是 <mrow>( <mrow>…</mrow> )</mrow>：整理成 mfenced，下面的規則只要認一種。"""
	if _name(e) != "mrow" or len(e) < 3 or (_op(e[0]), _op(e[-1])) not in _FENCES or any(_op(x) and _op(x) in "()[]{}|∣" for x in e[1:-1]):
		return
	inside = list(e[1] if len(e) == 3 and _name(e[1]) == "mrow" else e[1:-1])
	row = ElementTree.Element(e.tag)
	row.extend(inside)
	a, b = (_op(x).replace("∣", "|") for x in (e[0], e[-1]))
	e.tag = e.tag.replace("mrow", "mfenced")
	e[:] = [row]
	e.attrib.clear()
	e.attrib.update({"open": a, "close": b, "separators": ""})


def _percent(row):
	"""15%＋5%：% 跟前面的數字放在一起，不然後面的 ＋ 會念成「正」。"""
	for a, b in list(zip(row, row[1:])):
		if (b.text or "").strip() in ("%", "‰") and _name(b) in ("mo", "mi", "mtext") and _name(a) in ("mn", "mi") and not len(a):
			a.text = (a.text or "").strip() + b.text.strip()
			a.attrib.pop("intent", None)
			row.remove(b)


def _inSet(row, i):
	"""{ x ∣ x＞0 }"""
	return any(_op(x) == "{" for x in row[:i]) or row.get("open") == "{"


def _vertical(row):
	"""∣（整除的符號）拿來打絕對值、集合、條件機率的。單獨一個在中間的 a∣b 還是整除。"""
	at = [i for i, e in enumerate(row) if _op(e) == "∣"]
	if not at:
		return
	before = row[at[0] - 1] if at[0] else None
	opens = before is None or _op(before) and _op(before) not in tuple(")]}!")
	given = len(at) == 1 and row.get("open") == "(" and row.get("before") == "P" or len(at) == 1 and at[0] >= 3 and _op(row[at[0] - 2]) == "(" and (row[at[0] - 3].text or "").strip() == "P"
	if len(at) % 2 == 0 and opens or _inSet(row, at[0]) or given:
		for i in at:
			row[i].text = "|"


def _ratio(row):
	"""3：4＝x：8 的冒號是比。集合 {x：x＞0}、函數 f：A→B 的不是。"""
	if any("→" in _op(e) for e in row):
		return
	for i, e in enumerate(row):
		if _op(e) == ":" and 0 < i < len(row) - 1 and not _inSet(row, i) and not (_op(row[i + 1]) in tuple(_RELATIONS) and _op(row[i + 1])):
			e.text = "∶"


def _bars(row):
	"""直線一對一對包成絕對值：｜｜a｜－b｜ 一層包一層的，不然會念成「雙垂直線」。"""
	if sum(_op(e) == "|" for e in row) < 2 or _inSet(row, len(row)):
		return
	groups, kids = [[]], list(row)
	for i, e in enumerate(kids):
		if _op(e) != "|":
			groups[-1].append(e)
			continue
		before = groups[-1][-1] if groups[-1] else None
		opens = before is None or bool(_op(before)) and _op(before) not in tuple(")]}!%°′″")
		if opens or len(groups) == 1:
			groups.append([e])
			continue
		pair = ElementTree.Element(row.tag.replace(_name(row), "mfenced"), {"open": "|", "close": "|", "separators": ""})
		pair.append(ElementTree.Element(row.tag.replace(_name(row), "mrow")))
		pair[0].extend(groups.pop()[1:])
		groups[-1].append(pair)
	if len(groups) == 1:  # 配不成對就不動
		row[:] = groups[0]


def _isAbs(e):
	return _name(e) == "mfenced" and e.get("open") == "|" and e.get("close") == "|"


def _long(e):
	"""裡面不只一個數、一個字母（－3 算一個）：「5 加 a 減 b 的絕對值」聽不出絕對值從哪裡開始。"""
	ops = [x for x in e.iter() if _op(x) in tuple("+-−×÷=<>")]
	first = next((x for x in e.iter() if _name(x) in ("mo", "mi", "mn")), None)
	return any(x is not first or _op(x) not in tuple("-−") for x in ops)


def _spellOut(e, lang):
	"""把絕對值的頭尾念出來。只有一個數、一個字母的照課程手冊念「a 的絕對值」，其他的都用這個（跟 saymath 一樣）。"""
	e.tag = e.tag.replace("mfenced", "mrow")
	e.attrib.clear()
	for at, word in ((0, "絕對值開始" if lang == "zh" else "absolute value of"), (len(e) + 1, "絕對值結束" if lang == "zh" else "end absolute value")):
		t = ElementTree.Element(e.tag.replace("mrow", "mtext"))
		t.text = word
		e.insert(at, t)


def _marks(root):
	"""30°15′20″ 的分、秒；AB 上面的 ↔ 是直線、→ 是射線（向量是魚鉤 ⇀，跟大考、點字一樣；a 上面的 → 還是向量）；a±b 念加減。"""
	for row in root.iter():
		kids = list(row)
		for a, b in zip([None, *kids], kids):
			if a is not None and _name(a) == "mi" and _name(b) in ("mi", "mo") and (b.text or "").strip() in ("'", "’") and (a.text or "").strip().isalpha():
				b.tag, b.text = a.tag.replace("mi", "mo"), "′"  # A' 用直的引號打的
			if (b.text or "").strip() in ("Δ", "∆") and re.match("[A-Z]{3}", "".join((x.text or "").strip() for x in kids[kids.index(b) + 1:])):
				b.tag, b.text = b.tag.replace("}mi", "}mo") if "}" in b.tag else "mo", "△"  # ΔABC
		for a, b in zip(kids, kids[1:]):
			if _op(b) in ("±", "∓") and _name(row) != "mover" and (not _op(a) or _op(a) in tuple(")]}!%°′")):
				b.text = {"±": "∔", "∓": "∸"}[_op(b)]
		if any("°" in (x.text or "") or "∘" in (x.text or "") for x in row.iter()):
			for a, b in zip(kids, kids[1:]):
				if _name(a) == "mn" and _op(b) in ("′", "″", "'"):
					b.tag, b.text = b.tag.replace("mo", "mtext"), "秒" if _op(b) == "″" else "分"
			if _name(row) == "msup" and len(row) == 2 and _name(row[0]) == "mn" and _op(row[1]) in ("′", "″", "'"):
				row[1].tag, row[1].text = row[1].tag.replace("mo", "mtext"), "秒" if _op(row[1]) == "″" else "分"
				row.tag = row.tag.replace("msup", "mrow")
		over = _op(row[1]) if _name(row) == "mover" and len(row) == 2 else ""
		two = over and re.fullmatch("[A-Z]′?[A-Z]′?", re.sub(r"\s", "", "".join(row[0].itertext())))
		if over in ("↔", "⟷", "⇀") or two and over in ("→", "⟶"):
			word = ElementTree.Element(row.tag.replace("mover", "mtext"))
			word.text = {"↔": "直線", "⟷": "直線", "⇀": "向量"}.get(over, "射線")
			row.tag = row.tag.replace("mover", "mrow")
			row[:] = [word, row[0]]


def _cases(row):
	"""大括號後面的表：兩欄是分段函數，式子跟條件之間停一下。"""
	for a, b in zip([None, *row], row):
		t = b[0] if _name(b) == "mrow" and len(b) == 1 else b
		if _name(t) == "mtable" and (row.get("open") == "{" or a is not None and _op(a) == "{"):
			for r in t:
				if len(r) == 2:
					stop = ElementTree.Element(r[0].tag.replace("mtd", "mtext"))
					stop.text = "，"
					inner = r[0][0] if len(r[0]) == 1 and _name(r[0][0]) == "mrow" else r[0]
					inner.append(stop)


def _isInterval(before, after):
	return bool(before is not None and _op(before) in _SETS or after is not None and _op(after) in _SETS)


def _pair(row):
	"""(a,b)＝1：座標、最大公因數，不是開區間。前後有 ∈、∪ 這類符號的才是區間。"""
	kids = [None, *row, None]
	for i, e in enumerate(kids[1:-1], 1):
		inside = ()
		if _name(e) == "mfenced" and e.get("open", "(") in ("(", "[") and not _isInterval(kids[i - 1], kids[i + 1]):
			inside = e[0] if len(e) == 1 and _name(e[0]) == "mrow" else e
		elif _op(e) in ("(", "["):
			j = next((k for k in range(i + 1, len(kids) - 1) if _op(kids[k]) in (")", "]")), None)
			if j and not _isInterval(kids[i - 1], kids[j + 1]):
				inside = kids[i + 1:j]
		for x in inside:
			if _op(x) == ",":
				x.text = "，"


def _similar(row):
	"""△ABC～△DEF：相似。"""
	if any((e.text or "").strip()[:1] in ("△", "Δ", "∆") for e in row):
		for a, e, b in zip(row, row[1:], row[2:]):
			if _op(e) in ("~", "∼") and (b.text or "").strip()[:1] in ("△", "Δ", "∆"):
				e.text = "∽"


_UNITS = {"厘-公尺": "公分", "毫-公尺": "毫米", "分-公尺": "公寸", "千-公尺": "公里", "百-公尺": "百公尺", "微-公尺": "微米", "奈-公尺": "奈米", "千-克": "公斤", "毫-公升": "毫升"}
_AREA = {"cm": "公分", "mm": "毫米", "dm": "公寸", "km": "公里"}


def wording(s):
	"""MathCAT 中文念法裡跟台灣習慣不一樣的說法。"""
	s = re.sub("[厘毫分千百微奈]-(?:公尺|公升|克)", lambda m: _UNITS.get(m[0], m[0].replace("-", "")), s)
	s = re.sub("(?<=[昆羅佑皆艾拍兆吉萬千百十分厘毫微奈皮飛阿])-(?=[\u4e00-\u9fff])", "", s)
	s = re.sub(r"\b(cm|mm|dm|km)\s+(平方|立方)", lambda m: m[2] + _AREA[m[1]], s)
	s = s.replace("近似於或像", "約等於")
	# 離子：H⁺、SO₄²⁻
	s = re.sub(r"上標 加(?= *(?:，|$|箭頭|右箭頭|加|等於))", "上標 正", s)
	s = re.sub(r"上標 減(?= *(?:，|$|箭頭|右箭頭|加|等於))", "上標 負", s)
	s = re.sub(r"的 (\d) ?(加|減) 次方", lambda m: "上標 %s %s" % (m[1], "正" if m[2] == "加" else "負"), s)
	# 對數：真數只有一個數、一個字母的才念得出「以 2 為底 8 的對數」，不然聽不出到哪裡為止
	s = re.sub(r"\blog 底 (\S+?)， ?((?:大寫 )?[0-9A-Za-z.]+)(?= *(?:[，；]|$|等於|大於|小於|加|減))", r"以 \1 為底 \2 的對數", s)
	s = re.sub(r"\blog 底 (\S+?)，", r"log 以 \1 為底，", s)
	s = re.sub(r"(\d+|\b[a-z]) 排列 (\d+|[a-z]\b)", r"P \1 取 \2", s)
	# 組合數、排列數：C 上面 5、下面 2
	s = re.sub(r"(大寫 [cp]) 下標 (\d+|[a-z]) 的 (\d+|[a-z]) 次方", r"\1 \3 取 \2", s)
	s = re.sub(r"(大寫 [cp]) 下標 ([012]) 平方", r"\1 2 取 \2", s)
	s = re.sub(r"(大寫 [cp]) 下標 ([0-3]) 立方", r"\1 3 取 \2", s)
	s = re.sub(r"大寫 ([cp]) (?=(?:\d+|[a-z]) 取 )", lambda m: m[1].upper() + " ", s)
	s = re.sub(r"repeating decimal (\S*?)[ ，]*逗號 ?(\S+)", lambda m: "%s%s，%s 循環" % (m[1], m[2], " ".join(m[2])), s)
	return s


_PAUSE = " ,;"
_TAIL = r"(?:[ ,;]*(?:雙?撇|下標 (?:\d+|[a-z])(?![a-z])))*"
_CAP = re.compile(r"大寫 ([a-z])(?![a-z])(?: +([a-z])(?![a-z]))?(" + _TAIL + ")")


def capitals(s, mode):
	"""「大寫」要不要念（設定 mathCaps）。s：MathCAT 給的，停頓是半形逗號，念出來的逗號已經換成全形。
	auto：連在一起的大寫字母（AB、ABC）和化學式不念；單獨一個、旁邊緊接小寫字母的照念，所以沒說大寫的單獨字母一定是小寫。"""
	if mode != "auto":
		return s
	runs = []
	for m in _CAP.finditer(s):
		if runs and not s[runs[-1][-1].end():m.start()].strip(_PAUSE):
			runs[-1].append(m)
		else:
			runs.append([m])
	chem = []
	for run in runs:
		name = "".join(m[1].upper() + (m[2] or "") for m in run)
		after = s[run[-1].end():]
		chem.append(bool(FORMULA.fullmatch(name)) and (
			any(m[2] for m in run) and (len(run) > 1 or "下標" in run[0][3] or re.match(r"[ ,;]*左小括[ ,;]*大寫", after))
			or bool(re.match(r"[ ,;]*(?:上標|的) *\d* ?(?:加|減|正|負)[ ,;]*(?:次方)?(?: *(?:[,;加]|$|反應|可逆))", after))))
	reaction = any(chem) or "反應形成" in s
	out, pos = [], 0
	for run, isChem in zip(runs, chem):
		single = len(run) == 1
		name = "".join(m[1].upper() + (m[2] or "") for m in run)
		near = re.search(r"(?<![a-z])[a-z][ ,;]*$", s[:run[0].start()]) or any(m[2] for m in run) or re.match(r"[ ,;]*[a-z](?![a-z])", s[run[-1].end():])
		if not (isChem or reaction and FORMULA.fullmatch(name) or not single and not near):
			continue
		for m in run:
			out.append(s[pos:m.start()] + m[1].upper() + (" " + m[2] if m[2] else "") + m[3])
			pos = m.end()
	return "".join(out) + s[pos:]


def noCapitals(s):
	"""一律不念「大寫」。"""
	return re.sub(r"大寫 ([a-z])(?![a-z])", lambda m: m[1].upper(), s).replace("大寫 ", "")
