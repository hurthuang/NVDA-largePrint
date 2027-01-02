# 一般文字裡的數學符號換成念法（不含數學式：那個用 MathCAT 念）。只管字，不碰語音（測試：tests/test_saymath.py）。
#
# 為什麼要換（2027-01-02 實測，雅婷、Hanhan、志威三個語音都一樣）：
# * 5－3 念「五橫線三」，x－y、a＜b 的符號不出聲，x＜3 念「表情符號 愛心」，3：10 念「三點十分」，5×3 念「五三」
# * ①②③、ⅠⅡ、⁴、′、｜ 完全不出聲
# 只有中文的規則，只在中文裡作用：哪些是別的語言由 language.py 判斷。
# 同一個符號在日期、電話、題號、名稱裡不是算式，所以看前後的字決定；看不出來的照原文，讓語音自己處理。

import re
import unicodedata

from language import FORMULA as _FORMULA, MATH_WORDS

MINUS = "-－−﹣–"
PLUS = "＋+﹢"
COLON = ":：∶"
LESS, MORE = "<＜﹤", ">＞﹥"
TIMES, DIVIDE = "×✕", "÷"
DOT = "·‧•⋅∙・"
WAVE = "~～〜∼"
BAR = "|｜∣│︱"
OPEN, CLOSE = "([{（［｛〔", ")]}）］｝〕"
MATH = "\x01"  # 數學式的位置
BLANK = "□▢☐"
_SPACE = " \t\u3000\u00a0\u2002\u2003\u2005\u2009"

# 不管前後是什麼，念法都一樣的
ALWAYS = {
	"≤": "小於或等於", "≥": "大於或等於", "≦": "小於或等於", "≧": "大於或等於", "⩽": "小於或等於", "⩾": "大於或等於",  # 用語照課程手冊
	"≮": "不小於", "≯": "不大於",
	"≒": "約等於", "≈": "約等於", "≅": "全等於", "∽": "相似於", "∝": "正比於", "∠": "角", "⊥": "垂直", "∥": "平行",
	"∴": "所以", "∵": "因為", "√": "根號", "∞": "無限大", "∈": "屬於", "∉": "不屬於", "∩": "交集", "∪": "聯集",
	"⊂": "包含於", "⊆": "包含於", "⊃": "包含", "⊇": "包含", "∑": "總和", "∏": "連乘", "∫": "積分", "∬": "雙重積分", "∮": "環積分",
	"∂": "偏微分", "∇": "梯度", "∀": "對所有", "∃": "存在", "♂": "雄性", "♀": "雌性", "∅": "空集合", "⌒": "弧", "﹦": "等於",
}
GREEK = dict(zip("αβγδεθλμπρσφϕψω", "alpha beta gamma delta epsilon theta lambda mu pi rho sigma phi phi psi omega".split()))
GREEK.update(zip("ηντκχξζ", "eta nu tau kappa chi xi zeta".split()))
GREEK.update(zip("ΓΔΘΛΠΣΦΨΩ", "gamma delta theta lambda pi sigma phi psi omega".split()))
_UP = dict(zip("⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻ⁿᵃᵇᵏᵐᵖˣʸ", "0123456789+-nabkmpxy"))
_DOWN = dict(zip("₀₁₂₃₄₅₆₇₈₉ₐₑₒₓₖₘₙᵢⱼ", "0123456789aeoxkmnij"))
# cm² 念平方公分
_AREA = {"mm": "毫米", "cm": "公分", "dm": "公寸", "m": "公尺", "km": "公里"}
_MICRO = {"m": "微米", "g": "微克", "L": "微升", "s": "微秒"}

# 5 m/s、0.3公克／立方公分：斜線念「每」。公里／公尺這種並列的單位，前面沒有數字就不算
_PER_LEFT = re.compile(r"(?:\d\s*(?:[kmc]?m|[km]?g|k?gw|m?L|[kM]?J|N|k?cal|[mk]?V|C|mol|W|公[克斤分尺里升]|毫升|[卡克元度秒字]|大卡|焦耳|牛頓|伏特|庫侖|莫耳)|[公毫][克斤分尺里升]|[卡克元]|大卡|焦耳|牛頓|公[克斤]重|k?gw)\s*$")
_PER_RIGHT = re.compile(r"\s*(?:(?:[平立]方)?(?:c|d|k)?m(?![A-Za-z])|(?:s|hr?|min|m?L|k?g|mol|[AC])(?![A-Za-z])|[平立]方公[分尺里寸]|秒|小時|分鐘?(?![之數])|時(?![間候])|公[升斤克]|毫升|[克人天日次個℃]|度|莫耳|安培|庫侖)")
_RANGE_END = re.compile("(?:[甲乙丙丁戊己庚辛一二三四五六七八九十]|[年月日點時分週周題頁章課]|年級|[A-Za-z]{1,3}\\d+|[(（][A-Z0-9][)）])$")
_RANGE_START = re.compile("(?:[甲乙丙丁戊己庚辛](?=[都的是中等為共各兩三四五]|[^\u3400-\u9fff]|$)|[一二三四五六七八九十]{1,3}(?:年級|[年月日題頁章課]|(?![\u3400-\u9fff]))|\\d|上午|下午|晚上|中午|凌晨|隔天|[週周]|星期|第|[A-Za-z]{1,3}\\d|[(（][A-Z0-9][)）])")
_ADDRESS = re.compile(r"網址|https?|www\.|路徑|資料夾|磁碟|帳號|密碼|[A-Za-z]:[\\/]")

_LATIN = "A-Za-z"
_OPERATOR = re.compile("[=＝+＋×÷<>＜＞≤≥≦≧≠√^±²³⁴]|的平方|次方|計算|化簡|是多少|等於")
_SEGMENT = re.compile("[，。；;？?！!、\n\r\v\f\x07\t]|[(（][A-Ea-e1-9甲乙丙丁戊][)）]")
_RANGE_UNIT = re.compile(r"\s*(?:題|頁|名|人|次|年|月|日|歲|元|天|週|周|小時|分鐘|秒|公分|公尺|公里|公斤|公克|分貝|樓|格|個|度|℃|°|%|％|cm|mm|km|kg|m\b|g\b)")
_SECTION = re.compile(r"\s*(?:節|章|課|單元|列|欄|冊|班|號|樓|圖|表|教室|附近|課本|習作|隨堂|習題|例題)")
_BEFORE_NO = re.compile(r"(?:第|圖|表|§|單元|章|節|課本|習題|例題|範圍[:：]|頁|[Pp]\.?)\s*$")
_TIME_WORD = re.compile("時間|時刻|上午|下午|早上|晚上|中午|凌晨|清晨|傍晚|出發|抵達|到達|開會|開始|結束|集合|班次|點鐘|[AaPp]\\.?[Mm]\\b")
_NOUN = re.compile("(?:面積|體積|周長|總和|成本|售價|定價|底邊|邊長|半徑|直徑|總量|總數|[長寬高])$")
_UNIT_BEFORE = re.compile(r"\d\s*(?:[十百千萬億兆]|題|顆|本|枝|支|隻|張|頁|件|名|次|層|瓶|杯|元|角|分|公分|公尺|公里|公斤|公克|克|度|秒|小時|分鐘|個|人|天|歲|倍|公升|毫升|平方公分|平方公尺)$")
_POWER_END = re.compile(r"(?:平方|立方|次方)$")
_NAMES = "甲乙丙丁戊"
_POSITIVE = "是為成到於約作記達與和或及在從由有得溫拔示用答"  # 氣溫＋3 度、記為＋5：正，不是加
_MARK = "打畫劃寫填標答選塗"  # 打×
# 箭頭：照實念，不替學生解讀；前後都有字才念（行首、行尾的是裝飾）
ARROWS = {"→": "箭頭", "⟶": "箭頭", "←": "左箭頭", "⟵": "左箭頭", "↔": "雙向箭頭", "⟷": "雙向箭頭", "⇌": "可逆箭頭", "⇄": "可逆箭頭",
	"⇒": "推得", "⟹": "推得", "⇔": "等價於", "⟺": "等價於", "↑": "向上箭頭", "↓": "向下箭頭"}
_LINES = "\r\n\v\f\x07"


def _cjk(c):
	return "\u3400" <= c <= "\u9fff"


def _latin(c):
	return c.isascii() and c.isalpha()


class _Line:
	"""看前後文用的：t 是原文，數學式的位置換成 MATH。"""

	def __init__(self, text, spans):
		for a, b in spans:
			text = text[:a] + MATH * (b - a) + text[b:]
		self.t = text.replace("\uf02d", "−").replace("\uf02b", "＋")  # Symbol 字型的減、加
		self.ends = ()  # 絕對值結束的位置

	def prev(self, i):
		"""i 前面第一個不是空白的位置（-1＝行首）。"""
		i -= 1
		while i >= 0 and self.t[i] in _SPACE:
			i -= 1
		return i if i >= 0 and self.t[i] not in _LINES else -1

	def next(self, i):
		i += 1
		while i < len(self.t) and self.t[i] in _SPACE:
			i += 1
		return i if i < len(self.t) and self.t[i] not in _LINES else -1

	def run(self, i):
		"""i 所在的那一串英文字母。"""
		a = b = i
		while a > 0 and _latin(self.t[a - 1]):
			a -= 1
		while b < len(self.t) and _latin(self.t[b]):
			b += 1
		return self.t[a:b]

	def number(self, i, step):
		"""從 i 往左（-1）或往右（1）的那一串數字的開頭或結尾位置（不含）。"""
		while 0 <= i < len(self.t) and (self.t[i].isdigit() or self.t[i] in ".,"):
			i += step
		return i

	def marker(self, j):
		"""t[j] 是選項、小題記號 (A)、（1）的右括號。"""
		return bool(re.search(r"(?:^|[^A-Za-z0-9\u03b1-\u03c9])[(（][A-E1-9甲乙丙丁戊][)）]$", self.t[max(0, j - 4):j + 1]))

	def left(self, i):
		"""i 前面是算式的一部分（可以被減、被乘）。"""
		j = self.prev(i)
		if j < 0:
			return False
		c = self.t[j]
		if c in CLOSE:
			return not self.marker(j)
		if c.isdigit() or _latin(c) or c in MATH + "°℃′″'%％π∞!" + BLANK + "△○" or c in GREEK or c in _UP or c in _DOWN:
			return True
		if _cjk(c):
			s = self.t[max(0, j - 7):j + 1]
			return bool(_POWER_END.search(s) or _UNIT_BEFORE.search(s) or _NOUN.search(s))
		return j in self.ends

	def right(self, i):
		"""i 後面是算式的一部分。"""
		j = self.next(i)
		if j < 0:
			return False
		c = self.t[j]
		if c in "(（" and re.match("[(（][A-E甲乙丙丁戊][)）]", self.t[j:j + 3]):
			return False  # 下一個選項
		if re.match("根號|分數|絕對值", self.t[j:j + 3]):
			return True
		return (c.isdigit() or _latin(c) or c in OPEN + MATH + "√∠△○π∞±" + BLANK + BAR or c in GREEK
			or c == "." and self.t[j + 1:j + 2].isdigit())

	def segment(self, i):
		"""i 所在的那一小句（標點、選項記號之間）。"""
		a, b = 0, len(self.t)
		for m in _SEGMENT.finditer(self.t):
			if m.end() <= i:
				a = m.end()
			elif m.start() > i:
				b = m.start()
				break
		return self.t[a:b]


def _hyphen(ln, i):
	"""這個 - 不是減號：日期、電話、編號、題號、英文複合字。"""
	t, j, k = ln.t, ln.prev(i), ln.next(i)
	a, b = t[j], t[k]
	half = t[i] in "-–"
	if any(m.start() < i < m.end() for m in re.finditer(r"(?<!\d)(?:19|20)\d\d[%s]\d{1,2}[%s]\d{1,2}(?!\d)" % (re.escape(MINUS), re.escape(MINUS)), t)):
		return True  # 2021－11－12
	if a.isdigit() and b.isdigit():
		x, y = ln.number(j, -1) + 1, ln.number(k, 1)
		left, right = t[x:j + 1], t[k:y]
		around = (x > 0 and t[x - 1] in MINUS and x > 1 and t[x - 2].isdigit()) or (t[y:y + 1] in tuple(MINUS) and t[y + 1:y + 2].isdigit())
		if around and half:
			return True  # 2021-03-01、0912-345-678
		if len(left) > 1 and left[0] == "0" and "." not in left or len(right) > 1 and right[0] == "0" and "." not in right:
			return True  # 07-1234567、101-00133
		if _BEFORE_NO.search(t[:x]) or _SECTION.match(t, y):
			return True  # 第1-2節、圖3-1
		if half and re.match(r"[ \t\u3000]*[\u3400-\u9fff]", t[y:]) and not re.match(r"\s*(?:的|等於|分之|是|為|之值)", t[y:]):
			return True  # 2-4 分數的乘除
	elif half and a.isdigit() and re.match(r"[(（]\d{1,2}[)）]", t[k:]) and not (
			t[max(0, ln.prev(ln.number(j, -1) + 1))] in "+＋×÷" + MINUS):
		return True  # 3-(1)：題號
	elif _latin(a) or _latin(b):
		runs = [ln.run(p) for p in (j, k) if _latin(t[p])]
		if any(len(r) > 2 and r.lower() not in MATH_WORDS and not r.isupper() for r in runs):
			return True  # E-mail、X-ray
		if half and any(len(r) > 1 and not r.isupper() and r.lower() not in MATH_WORDS for r in runs):
			return True  # cm-Hg
		if any(r.isupper() and len(r) > 3 for r in runs) or any(r.isupper() for r in runs) and _SECTION.match(t, ln.number(k, 1)):
			return True  # COVID－19、B－2 教室
		if half and any(r.isupper() for r in runs):
			return not _OPERATOR.search(ln.segment(i))  # B-2 教室
		return False
	return half and not _OPERATOR.search(ln.segment(i))  # 半形的 5-3：同一句有別的運算符號才算減


def _per(t, i):
	"""t[:i] 最後是「卡／公克」這種單位。"""
	m = re.search("[/／]([^/／]{1,5})$", t[:i])
	return bool(m and _PER_LEFT.search(t[:m.start()]) and _PER_RIGHT.fullmatch(m[1]))


def _minus(ln, i):
	t = ln.t
	m = re.match(r"-(\d{1,2})(?![\d.])", t[i:])
	if m and re.search(r"(?<![\d.])[1-9](?:\.\d+)?\s*[×x]\s*10$", t[:i]):
		if re.search(r"\.\d+\s*[×x]\s*10$", t[:i]) or "科學記號" in ln.segment(i) or re.match(r"\s*(?:[A-Za-z]|公[分尺里斤克升])", t[i + len(m[0]):]):
			return "^"  # 8.87×10-3：沒標上標的科學記號
		return "減"
	if t[i + 1:i + 2] in (">", "＞") or t[i - 1:i] in tuple(MINUS) or t[i + 1:i + 2] in tuple(MINUS):
		return None  # ->、--
	left, right = ln.left(i), ln.right(i)
	j, k = ln.prev(i), ln.next(i)
	if k >= 0 and t[k] in "℃°" and _per(t, j + 1):
		return " "  # 卡／公克－℃
	if not right:
		if t[i] in "－−" and i and (_latin(t[i - 1]) or t[i - 1].isdigit()) and re.search("[A-Z][a-z]?[0-9]*$", t[:i]):
			return "負"  # 離子：Cl－、NO3－
		if j >= 0 and k >= 0 and t[j] in _NAMES and t[k] in _NAMES and not _cjk(t[k + 1:k + 2] or " ") or (
				j >= 0 and k >= 0 and t[j] in _NAMES and t[k] in _NAMES and t[k + 1] in "的之是為等"):
			return "減"  # 甲－乙
		if j < 0 or k < 0 or not _cjk(t[j]) or not _cjk(t[k]):
			return None
		if "的" not in t[i:i + 9] and re.match(r"[\u3400-\u9fff]{1,8}\s*[=＝+＋×÷)）]", t[k:]) and re.search("[=＝+＋×÷]", ln.segment(i)):
			return "減"  # 收入－支出＝5；台北－高雄的距離＝300 公里不算
		return None
	if not left:
		if j >= 0 and _cjk(t[j]) and t[i] in "-–" and not (t[i - 1].isspace() and t[k].isdigit() or t[i + 1:i + 2].isdigit() or _latin(t[i + 1:i + 2])):
			return None
		return "負"
	if t[j].isdigit() and t[k].isdigit():
		x, y = ln.number(j, -1) + 1, ln.number(k, 1)
		before = t[max(0, x - 6):x]
		if _RANGE_UNIT.match(t, y) and not _OPERATOR.search(ln.segment(i)):
			p, q = t[x:j + 1], t[k:y]
			if p.isdecimal() and q.isdecimal() and int(p) < int(q) and p[0] != "0":
				return "到"  # 第1－3題、5-8公分
	return None if _hyphen(ln, i) else "減"


def _plus(ln, i):
	"""加、正。語音把國字後面的「＋2」念成「正2」（2 的 7 次方＋2 的 8 次方），所以加號也要寫出來。"""
	t, j, k = ln.t, ln.prev(i), ln.next(i)
	before, after = t[i - 1:i] if i else "", t[i + 1:i + 2]
	ion = re.search(r"([A-Z][A-Za-z]*)\d*$", t[max(0, i - 12):i])
	ion = ion and _FORMULA.match(ion[1]) and ion[1] not in ("C", "I") and (t[i] == "＋" or _FORMULA.fullmatch(ion[1]))
	if after in tuple(PLUS):
		return "正" if ion and t[i] == "＋" and t[i + 2:i + 3] not in tuple(PLUS) and ln.right(i + 1) else None  # Ba2＋＋2Cl－；C++
	if before in tuple(PLUS) and not (i > 1 and t[i] == "＋" and t[i - 2].isalnum() and ln.right(i)):
		return None
	if re.match(r"\d{2,3}[\-－ ]\d", t[i + 1:i + 6]) and (j < 0 or t[j] in ":：(（"):
		return None  # +886-7-…
	right = ln.right(i) or k >= 0 and (t[k] in "…⋯" + MINUS or _cjk(t[k]))
	if not right or ion and k >= 0 and _cjk(t[k]) and not re.search("[→=＝]", ln.segment(i)):
		return "正" if ion else None  # 離子：Na＋、Ba2＋與
	if j >= 0 and (ln.left(i) or t[j] in "…⋯" + PLUS or re.search("上標 [0-9 ]*[正負]$", t[:j + 1])):
		return "加"
	if j >= 0 and _cjk(t[j]) and (_cjk(t[k]) or j < i - 1 and k > i + 1 or t[j] not in _POSITIVE):
		return "加"  # 收入＋支出、2丙＋2丁
	return "正" if k == i + 1 and not _cjk(t[k]) else None


def _isTime(ln, i):
	t = ln.t
	seg = ln.segment(i)
	if _TIME_WORD.search(seg) and any(m.start() < i < m.end() for m in re.finditer(r"(?<!\d)\d{1,2}[:：][0-5]\d[:：][0-5]\d(?!\d)", t)):
		return True  # 12:30:45
	m = re.search(r"(?<![\d:：])([01]?\d|2[0-4])$", t[max(0, i - 3):i])
	n = re.match(r"[0-5]\d(?![\d:：.])", t[i + 1:i + 4])
	if not m or not n:
		return False
	if _TIME_WORD.search(seg):
		return True
	if re.search("[=＝]|比例|比值|[之的]比|比[是為]", seg):
		return False
	return t[i] == ":" or len(m[1]) == 2 and m[1][0] == "0" or bool(
		re.match(r"\d\d\s*[~～〜\-－–]\s*\d?\d[:：]\d\d(?!\d)", t[i + 1:]) or re.search(r"\d[:：]\d\d\s*[~～〜\-－–]\s*$", t[:i - len(m[1])]))


def _colon(ln, i):
	t = ln.t
	j, k = ln.prev(i), ln.next(i)
	if j < 0 or k < 0:
		return None
	if (_latin(t[j]) or _latin(t[k])) and _ADDRESS.search(t):
		return None
	if t[j] in _NAMES and t[k] in _NAMES and re.match(r"[" + _SPACE + "]*[=＝:：]", t[k + 1:]):
		return "比"  # 甲：乙＝3：2
	if not ln.left(i) or not ln.right(i) or _cjk(t[j]) and not _NOUN.search(t[max(0, j - 3):j + 1]):
		return None
	if t[j].isdigit() and t[k].isdigit() and _isTime(ln, i):
		return None
	if _latin(t[j]):
		r = ln.run(j)
		if len(r) > 1 and not r.isupper() and r.lower() not in MATH_WORDS or r == "Q":
			return None  # E-mail：、Q：
		if not re.search("[=＝]", ln.segment(i)) and not (_latin(t[k]) and len(ln.run(k)) == 1) and t[i] != "∶":
			return None  # A：3 公分
	if _latin(t[k]) and len(ln.run(k)) > 1 and not ln.run(k).isupper() and ln.run(k).lower() not in MATH_WORDS:
		return None
	return "比"


def _compare(ln, i, said):
	"""小於、大於。回傳 (念法, 幾個字)。"""
	t = ln.t
	c, after = t[i], t[i + 1:i + 2]
	if after in ("=", "＝"):
		return said + "或等於", 2
	if after in tuple(LESS + MORE + MINUS) and not (after in tuple(MINUS) and ln.right(i + 1) and ln.prev(i) >= 0) or t[i - 1:i] in tuple(LESS + MORE + MINUS + "=＝"):
		return None, 1  # <-、<>、=>、>>
	j, k = ln.prev(i), ln.next(i)
	if j < 0 or k < 0:
		return None, 1
	# <課文>、＜選擇題＞、<br>：當括號用
	line = t[max(t.rfind(x, 0, i) for x in _LINES) + 1:]
	at = len(line) - (len(t) - i)
	for m in re.finditer("[<＜]([^<>＜＞]{1,20})[>＞]", line):
		if m.start() == at or m.end() - 1 == at:
			inside, before = m[1], line[:m.start()].rstrip(_SPACE)[-1:]
			if re.fullmatch("/?[A-Za-z]{1,10}/?", inside) and len(inside) > 1 or (
					re.match("[\u3400-\u9fff]", inside) and (len(inside) > 1 or inside not in _NAMES and not before) and not re.search("[=＝+＋×÷()（），。、； \t\u3000]", inside) and not (before and (before.isalnum() and not _cjk(before)))):
				return None, 1
	return said, 1


def _times(ln, i):
	j, k = ln.prev(i), ln.next(i)
	if j < 0 or k < 0:
		return False
	a, b = ln.t[j], ln.t[k]
	if a in _MARK:
		return False
	return (ln.left(i) or _cjk(a)) and (ln.right(i) or _cjk(b) or b in MINUS)


def _dot(ln, i):
	"""‧ 是乘：2‧x、(a)‧(b)。人名、小數、項目符號不算。"""
	j, k = ln.prev(i), ln.next(i)
	if j < 0 or k < 0 or not ln.left(i) or not ln.right(i):
		return False
	a, b = ln.t[j], ln.t[k]
	if re.search("[\u3400-\u9fff][%s]$" % DOT, ln.t[:j]) or re.match("[%s][\u3400-\u9fff]" % DOT, ln.t[k + 1:]):
		return False  # J‧K‧羅琳
	after = ln.number(k, 1)
	if a.isdigit() and b.isdigit() and not re.search("[=＝+＋×÷]", ln.segment(i)) and not (_latin(ln.t[after:after + 1]) or ln.t[after:after + 1] in tuple("(（〔[")) or any(_latin(ln.t[p]) and len(ln.run(p)) > 2 and ln.run(p).lower() not in MATH_WORDS for p in (j, k)):
		return False
	return True


def _wave(ln, i):
	t, j, k = ln.t, ln.prev(i), ln.next(i)
	if j < 0 or k < 0 or t[i - 1:i] in tuple(WAVE) or t[i + 1:i + 2] in tuple(WAVE):
		return None
	if t[k] == "△" and re.search(r"[A-Z]$", t[:j + 1]):
		return "相似於"
	if (t[j].isdigit() or t[j] in "%％℃°" or _UNIT_BEFORE.search(t[max(0, j - 7):j + 1])
			or re.search(r"\d\s*(?:cm|mm|km|kg|m|g)$", t[:j + 1])) and (t[k].isdigit() or t[k] in MINUS + "§"):
		return "到"
	if _RANGE_END.search(t[max(0, j - 5):j + 1]) and _RANGE_START.match(t, k):
		return "到"  # 甲~丁、12點～下午4點、CH1~CH3
	return None


def _wideDot(ln, i):
	"""2x．3x、kgw．m 的全形點是乘；1．△ABC、A．甲 是題號、選項。"""
	t = ln.t
	a, b = t[i - 1:i], t[i + 1:i + 2]
	if not a or not b or ln.marker(i - 1) or a in CLOSE and re.search("[,，][^()（）]*.$", t[max(0, i - 15):i]):  # (1,2)．(3,4) 是內積
		return False
	run = ln.run(i - 1) if _latin(a) else ""
	return (bool(run) and (run[-1].islower() and run != "p" or re.fullmatch("[A-Z]{2}", run) and re.match("[A-Z]{2}(?![A-Za-z])", t[i + 1:])) or a in CLOSE) and (_latin(b) or b.isdigit() or b in "(（")


def _star(ln, i):
	"""5*3、x*y：緊接在兩個數中間的。"""
	t = ln.t
	a, b = t[i - 1:i], t[i + 1:i + 2]
	return bool(a and b) and (a.isdigit() or _latin(a) and len(ln.run(i - 1)) == 1 or a in CLOSE) and (b.isdigit() or _latin(b) and len(ln.run(i + 1)) == 1 or b in "(（")


def _operatorNear(ln, a, b):
	"""│甲數│＋│乙數│＝9：裡面是中文，外面緊接著運算符號。"""
	op = "=＝+＋×÷<>＜＞≤≥≦≧" + MINUS
	j, k = ln.prev(a), ln.next(b)
	return b - a < 8 and (j >= 0 and ln.t[j] in op or k >= 0 and ln.t[k] in op)


def _blank(ln, i):
	"""□、△ 是要填的格子，不是勾選框、裝飾。"""
	t, j, k = ln.t, ln.prev(i), ln.next(i)
	op = "=＝+＋×÷<>＜＞≤≥≦≧≠" + MINUS
	return (j >= 0 and t[j] in op or k >= 0 and (t[k] in op or t[k:k + 2] == "次方" or t[k] in "可應內中")
		or t[i - 1:i].isdigit() or t[i + 1:i + 2].isdigit() or j >= 0 and t[j] in "則求" and k >= 0 and _cjk(t[k]))


def _between(ln, i, k):
	"""i 到 k 這個符號前後都有字，而且不是一排裝飾。"""
	a, b = ln.prev(i), ln.next(k)
	return a >= 0 and b >= 0 and ln.t[a] != ln.t[i] and ln.t[b] != ln.t[i]


def _bars(t):
	"""絕對值：{位置: 念法}。成對、裡面像算式的才算；可以一層包一層。"""
	out, stack, pairs = {}, [], []  # pairs：(開始, 結束, 裡面還有沒有)
	ln = _Line(t, ())
	for i, c in enumerate(t):
		if c in _LINES:
			stack = []
		elif c in BAR:
			stack = [x for x in stack if i - x < 40]
			j, k = ln.prev(i), ln.next(i)
			closed = j >= 0 and pairs and pairs[-1][1] == j  # 緊接在上一個絕對值後面
			operand = j >= 0 and not ln.marker(j) and (closed or t[j].isalnum() and not _cjk(t[j]) or t[j] in CLOSE + MATH + "²³°%％" + BLANK or _POWER_END.search(t[max(0, j - 3):j + 1]))
			if stack and t[stack[-1]] == c and (operand or _operatorNear(ln, stack[-1], i)):
				a = stack.pop()
				pairs.append((a, i, any(a < x for x, _y, _n in pairs)))
				continue
			if operand and not closed:
				continue  # 前面是算式又沒有開頭：不是絕對值
			if j >= 0 and _cjk(t[j]) and stack:
				stack.pop()  # 國文｜數學｜自然：不是一層包一層
			if ln.right(i) or _cjk(t[i + 1:i + 2] or " ") or k >= 0 and t[k] in MINUS:
				stack.append(i)
	ends = {b for _a, b, _n in pairs}
	for a, b, nested in pairs:
		# 課程手冊：|a| 唸為 a 的絕對值。裡面不只一個數的（｜a－b｜）、前面是負號或係數的，聽不出從哪裡開始，把頭尾念出來
		j = ln.prev(a)
		inside = t[a + 1:b].strip(_SPACE)
		long = re.search("[+＋=＝×÷%s%s%s%s]" % (re.escape(MINUS), LESS, MORE, BAR), inside[1:])
		if nested or long or j >= 0 and (t[j] in MINUS and ln.prev(j) not in ends or t[j].isalnum() and not _cjk(t[j])):
			out[a], out[b] = "絕對值開始 ", " 絕對值結束，"
		else:
			k = ln.next(b)
			out[a] = " " if a and t[a - 1].isalnum() and not _cjk(t[a - 1]) else ""
			out[b] = " 的絕對值" + ("，" if k >= 0 and (t[k] in BAR + OPEN or t[k].isalnum() and not _cjk(t[k]) and t[k] not in _UP) else "")
	return out


def _number(c):
	"""①、⑴、⒈、Ⅱ、㈠、Ⓐ 念成什麼。"""
	if not ("\u2460" <= c <= "\u24ff" or "\u2160" <= c <= "\u217b" or "\u2776" <= c <= "\u2793" or "\u3220" <= c <= "\u3229" or "\u3280" <= c <= "\u3289"):
		return None
	if "\u2160" <= c <= "\u217b":
		return str(int(unicodedata.numeric(c)))
	v = unicodedata.numeric(c, None)
	if v is not None and not "\u3220" <= c <= "\u3289":
		return str(int(v))
	return unicodedata.normalize("NFKC", c).strip("().")


def _power(s):
	"""⁴、⁻³、ⁿ 這一串。"""
	s = "".join(_UP[c] for c in s)
	if s == "2":
		return " 的平方"
	if s[-1] in "+-":  # 離子：Na⁺、SO₄²⁻
		return " " + s[:-1] + (" " if s[:-1] else "") + ("正" if s[-1] == "+" else "負")
	return " 的 " + s.replace("-", "負 ").replace("+", "") + " 次方"


def rewrite(text, spans=(), keep=()):
	"""回傳 (要念的字, 每個字對到原文第幾個字)；不用換是 (原文, None)。spans：數學式 [(開始, 結束)]，裡面不動。
	keep：不是中文的部分 [(開始, 結束)]，照原文。"""
	ln = _Line(text, spans)
	t = ln.t
	bars = _bars(t) if any(c in t for c in BAR) else {}
	ln.ends = {i for i, x in bars.items() if "的絕對值" in x or "結束" in x}
	got, i = [], 0  # [(開始, 結束, 念法)]
	skip = {a: b for a, b in keep}
	while i < len(t):
		if skip.get(i, i) > i:
			i = skip[i]
			continue
		c, n, said = t[i], 1, None
		if c == MATH or c.isspace() or _cjk(c) or c.isascii() and c.isalnum():
			i += 1
			continue
		if c in "±∓":
			said = ("加減" if c == "±" else "減加") if ln.left(i) and ln.right(i) else "正負" if c == "±" else "負正"
		elif c in ALWAYS:
			said = ALWAYS[c]
		elif c in ARROWS:
			if _between(ln, i, i) or c in "⇒⟹" and ln.next(i) >= 0 or c in "↑↓" and ln.prev(i) >= 0 and t[ln.prev(i)] not in "↑↓←→":
				said = ARROWS[c]
		elif c in "=＝" and t[i + 1:i + 2] in (">", "＞") and t[i - 1:i] not in tuple("=＝<＜") and t[i + 2:i + 3] not in tuple("=＞>") and ln.next(i + 1) >= 0:
			said, n = "推得", 2
		elif c in "=＝" and t[i + 1:i + 2] in tuple(WAVE) and re.match(r"\s*[△∆Δ∠]", t[i + 2:]):
			said, n = "全等於", 2
		elif c in "/／":
			said = "每" if _PER_LEFT.search(t[:i]) and _PER_RIGHT.match(t, i + 1) and not _ADDRESS.search(t) else None
			m = said and re.match(r"\s*(hr?|min|s)(²?)(?![A-Za-z])", t[i + 1:])
			if m:  # 5 m/s：每秒
				said, n = "每" + ("平方" if m[2] else "") + {"s": "秒", "m": "分鐘", "h": "小時"}[m[1][0]], 1 + len(m[0])
		elif c == "．":
			said = "乘" if _wideDot(ln, i) else None
		elif c in "*＊":
			said = "乘" if _star(ln, i) else None
		elif c == "^":
			m = re.match(r"\^(-?\d+|[a-z](?![A-Za-z]))", t[i:])
			if m and i and (t[i - 1].isdigit() or _latin(t[i - 1]) or t[i - 1] in CLOSE):
				said, n = " 的平方" if m[1] == "2" else " 的 " + m[1].replace("-", "負 ") + " 次方", len(m[0])
		elif c == "○" and re.match(r"\d{1,2}(?!\d)", t[i + 1:i + 4]) and not (i and (t[i - 1].isdigit() or t[i - 1] in "+＋×÷=＝" + MINUS)):
			said = ""  # ○1 是拆開打的 ①，語音會念成 01
		elif c == "≡" and _between(ln, i, i):
			j, k = ln.prev(i), ln.next(i)
			if re.search("[CN]$", t[:j + 1]) and re.match("[CNR]", t[k:]) and len(ln.run(k)) < 3:
				said = "三鍵"
			else:
				said = "全等於" if t[k] in "△∆Δ∠" else "恆等於"
		elif c in MINUS:
			said = _minus(ln, i)
			if said == "^":
				n = ln.number(i + 1, 1) - i
				said = " 的負 " + t[i + 1:i + n] + " 次方"
			elif c == "-" and t[i + 1:i + 2] == ">" and t[i - 1:i] not in tuple("-<") and t[i + 2:i + 3] != ">" and _between(ln, i, i + 1):
				said, n = "箭頭", 2
		elif c in PLUS:
			said = _plus(ln, i)
		elif c in COLON:
			said = _colon(ln, i)
		elif c in LESS:
			said, n = _compare(ln, i, "小於")
		elif c in MORE:
			said, n = _compare(ln, i, "大於")
		elif c in TIMES:
			said = "乘" if _times(ln, i) else None
		elif c in DIVIDE:
			said = "除以" if _times(ln, i) else None
		elif c in DOT:
			said = "乘" if _dot(ln, i) else None
		elif c in WAVE and t[i + 1:i + 2] in ("=", "＝"):
			said, n = "全等於", 2  # 用 ～＝ 拼出來的 ≅
		elif c in WAVE:
			said = _wave(ln, i)
		elif c in BAR:
			said = bars.get(i)
		elif c in BLANK:
			if _blank(ln, i) and not re.match("[A-Z]{4}(?![A-Za-z])", t[i + 1:]):
				said = "方框"
			elif re.match("[A-Z]{4}(?![A-Za-z])", t[i + 1:]):
				said = "四邊形"  # □ABCD
		elif c in "∆Δ" and re.match("[A-Z](?![A-Z])", t[i + 1:i + 3]):
			said = "delta"  # ΔH、ΔT
		elif c in "△∆Δ" and re.match(r"\s?[A-Z]", t[i + 1:i + 3]):
			said = "三角形"
		elif c == "△" and _blank(ln, i):
			said = "三角形"
		elif c in "'’′" and re.search("(?<![A-Za-z])[a-z]$", t[:i]) and t[i + 1:i + 2] in tuple("(（=＝"):
			said = "撇"  # f'(x)
		elif c in "µμ" and ln.run(i + 1) in _MICRO:
			said, n = _MICRO[ln.run(i + 1)], 1 + len(ln.run(i + 1))
		elif c == "ℓ":
			if t[i - 1:i] == "m" and ln.run(i - 1) == "m":
				got.append((i - 1, i + 1, "毫升"))
			else:
				said = "公升"
		elif c in "′″" or c in "'’" and re.search("(?<![A-Za-z])[A-Z]$", t[:i]) and not t[i + 1:i + 2].islower():
			if re.search(r"\d$", t[:i]):
				said = "分" if c == "′" else "秒" if "′" in t[max(0, i - 4):i] else None
			elif i and _latin(t[i - 1]):
				said = "雙撇" if c == "″" else "撇"
		elif c == "Ω" and re.search(r"\d\s?[kKM]?$", t[:i]) or c == "\u2126":
			said = "歐姆"
		elif c == "\uf0b0" and i and (t[i - 1].isdigit() or t[i - 1] in CLOSE):
			said = "度"  # Symbol 字型的 °
		elif c in GREEK:
			a = b = i
			while a and "\u0370" <= t[a - 1] <= "\u03ff":
				a -= 1
			while b < len(t) and "\u0370" <= t[b] <= "\u03ff":
				b += 1
			if b - a <= 2:  # αβ；更長的是希臘文
				said = GREEK[c]
		elif c in _UP:
			while i + n < len(t) and t[i + n] in _UP:
				n += 1
			run = ln.run(i - 1) if i and _latin(t[i - 1]) else ""
			if run in _AREA and t[i:i + n] in ("²", "³") and (run != "m" or re.search(r"[\d/／\s]$", t[:i - 1])):
				got.append((i - len(run), i + n, ("平方" if t[i] == "²" else "立方") + _AREA[run]))
			elif i and (t[i - 1].isalnum() or t[i - 1] in CLOSE + MATH + BAR + BLANK + "△"):
				said = _power(t[i:i + n])
		elif c in _DOWN:
			while i + n < len(t) and t[i + n] in _DOWN:
				n += 1
			digits = "".join(_DOWN[x] for x in t[i:i + n])
			run = ln.run(i - 1) if i and _latin(t[i - 1]) else ""
			chem = not run and i and t[i - 1] in CLOSE or _FORMULA.fullmatch(run) and digits.isdigit() and digits[0] not in "01" or (
				_FORMULA.fullmatch(run) and len(digits) > 1 and digits[0] == "1")
			said = (" " if chem else " 下標 ") + digits
		else:
			said = _number(c)
			if said and _number(t[i + 1:i + 2] or " "):
				said += "、"  # ①② 不要變成十二
		if said is not None:
			got.append((i, i + n, said))
		i += n
	if not got:
		return text, None
	out, where, pos = [], [], 0
	for a, b, said in got:
		out.append(text[pos:a])
		where.extend(range(pos, a))
		if said and said[0].isascii() and said[0].isalnum() and a and (text[a - 1].isascii() and text[a - 1].isalnum() or text[a - 1] in GREEK):
			said = " " + said  # alpha、1 前後不要跟別的字母、數字黏在一起
		if said and said[-1].isascii() and said[-1].isalnum() and text[b:b + 1].isascii() and text[b:b + 1].isalnum():
			said += " "
		out.append(said)
		where.extend([a] * len(said))
		pos = b
	out.append(text[pos:])
	where.extend(range(pos, len(text)))
	return "".join(out), where
