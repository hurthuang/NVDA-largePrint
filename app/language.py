# 這段字是什麼語言：中文的符號規則（saymath.py）只在中文裡作用，其他語言的原樣交給語音。
#
# 分工（2027-01-02 使用者定）：
# * 中文：數學式物件用 MathCAT，直接打在字裡的算式用 saymath.py。
# * 英文、其他語言：數學式物件用 MathCAT，直接打在字裡的算式不處理（猜錯比不處理更糟）。
# 要加一種語言，先有懂那個語言、能試聽的人和一批真的文章、考卷，再照 saymath.py 另外寫那個語言的規則。
# 測試：tests/test_language.py

import re

_LATIN = "A-Za-z\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u024f"  # 不含夾在中間的 ×（D7）、÷（F7）
CJK = re.compile("[\u3040-\u30ff\u3100-\u312f\u3400-\u9fff\uf900-\ufaff\U00020000-\U0003ffff]")
# 兩個字母以上、沒有跟數字連在一起
WORD = re.compile(f"(?<![{_LATIN}0-9])[{_LATIN}]{{2,}}(?![{_LATIN}0-9])")
# 算式裡常見的字、單位，不算英文單字
MATH_WORDS = frozenset("sin cos tan cot sec csc log ln lim max min mod gcd lcm cm mm km nm kg mg ml cc dm hr sec min "
	"mol atm gw kgw mgw pa hpa kpa ph cal kcal hz khz mhz kw kwh ev mmhg rpm ppm ppb db aq gal bar rad abc xyz".split())
FORMULA = re.compile("(?:H|C|N|O|F|Na|Mg|Al|Si|P|S|Cl|K|Ca|Cr|Mn|Fe|Cu|Zn|Br|Ag|I|Ba|Hg|Pb)+")
# 兩個字母的只認這些，而且旁邊要隔一個空白有別的字；ab、3ax＋by 是算式
_SHORT = "am|an|as|at|be|by|do|go|he|hi|if|in|is|it|me|my|no|of|oh|ok|on|or|so|to|up|us|we"
# 中文字、全形標點、換行、選項記號：英文的一段到這裡為止
_BREAK = re.compile("[\u3001-\u301f\u3040-\u30ff\u3100-\u312f\u3400-\u9fff\uf900-\ufaff\U00020000-\U0003ffff，；：？！\r\n\v\f\t\x07]|[(（][A-Ea-e1-9][)）]")
_PHRASE = re.compile(rf"(?<![{_LATIN}0-9])(?:[{_LATIN}]+ (?:{_SHORT})|(?:{_SHORT}) [{_LATIN}]+)(?![{_LATIN}0-9])", re.I)
_SENTENCE = re.compile("[。！？!?\r\n\v\f\t\x07]")
# 中文以外的文字：假名（「の」招牌常用，不算）、韓文、俄文、泰文、阿拉伯文、希伯來文；希臘字母三個以上才是希臘文
_OTHER = re.compile("[\u3041-\u306d\u306f-\u3096\u30a1-\u30fa\uac00-\ud7af\u0400-\u04ff\u0e01-\u0e4f\u0590-\u06ff]|[\u0370-\u03ff]{3}")


def _isWord(w):
	low = w.lower()
	if low in MATH_WORDS or w.isupper() and len(w) <= 4 or FORMULA.fullmatch(w) or w[0].islower() and w[1].isupper():
		return False  # sin、cm、AB、NaCl、yKCl
	return len(w) > 2


def isEnglish(text):
	"""整段都是英文：沒有中文字，而且有真的英文單字。"""
	return not CJK.search(text) and (any(_isWord(w) for w in WORD.findall(text)) or bool(_PHRASE.search(text)))


def of(text):
	"""數學式要用哪一種語言念：看它前後的字。只有算式的時候用中文。"""
	return "en" if isEnglish(text) else "zh"


def mask(text, spans):
	"""數學式的念法換成一樣長的代用字，只看旁邊的字是什麼語言：用中文念的當國字（裡面的 x、y 不算英文），英文句子裡用英文念的當英文。"""
	rest = "".join(text[a:b] for a, b in zip([0] + [s[1] for s in spans], [s[0] for s in spans] + [len(text)]))
	for a, b in spans:
		english = not CJK.search(text[a:b]) and (isEnglish(rest) or isEnglish(text[a:b]))
		text = text[:a] + ("m" if english else "國") * (b - a) + text[b:]
	return text


def foreign(text):
	"""不是中文的部分 [(開始, 結束)]：中文句子裡夾的一段英文，或整句別的語言。"""
	out, pos = [], 0
	for m in list(_SENTENCE.finditer(text)) + [None]:
		end = m.start() if m else len(text)
		if _OTHER.search(text, pos, end):
			out.append((pos, end))
		pos = m.end() if m else end
	pos = 0
	for m in list(_BREAK.finditer(text)) + [None]:
		end = m.start() if m else len(text)
		if isEnglish(text[pos:end]):
			out.append((pos, end))
		pos = m.end() if m else end
	return sorted(out)
