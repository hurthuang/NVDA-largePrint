# 配色：只有顏色，名稱（要翻譯）放在用的那一邊。不能 import NVDA 的東西。

# (代號, 底色, 字色)
SCHEME_COLOURS = [
	("yellowOnBlack", (0, 0, 0), (255, 255, 0)),
	("whiteOnBlack", (0, 0, 0), (255, 255, 255)),
	("greenOnBlack", (0, 0, 0), (0, 255, 0)),
	("blackOnWhite", (255, 255, 255), (0, 0, 0)),
	("blackOnYellow", (255, 255, 0), (0, 0, 0)),
	("whiteOnBlue", (0, 0, 128), (255, 255, 255)),
]
# 自選顏色（字色、底色在 fgColor／bgColor）
CUSTOM_SCHEME = "custom"
# 對比低於這個值，存設定前先提醒（WCAG 大字的最低要求是 3:1）
MIN_CONTRAST = 3.0


def parseColour(s, default):
	"""「#RRGGBB」→ (r, g, b)，看不懂就用 default。"""
	s = (s or "").strip().lstrip("#")
	if len(s) == 6:
		try:
			return tuple(int(s[i : i + 2], 16) for i in (0, 2, 4))
		except ValueError:
			pass
	return default


def colourHex(rgb):
	return "#{:02X}{:02X}{:02X}".format(*rgb)


def contrastRatio(a, b):
	"""兩個顏色的對比（WCAG 2 的算法，1～21）。"""

	def lum(rgb):
		out = []
		for v in rgb:
			v /= 255
			out.append(v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4)
		return 0.2126 * out[0] + 0.7152 * out[1] + 0.0722 * out[2]

	hi, lo = sorted((lum(a), lum(b)), reverse=True)
	return (hi + 0.05) / (lo + 0.05)


def schemeColours(c):
	"""(底色, 字色)，都是 (r, g, b)。c 是設定。"""
	key = c["colors"]
	if key == CUSTOM_SCHEME:
		return parseColour(c["bgColor"], SCHEME_COLOURS[0][1]), parseColour(c["fgColor"], SCHEME_COLOURS[0][2])
	for k, bg, fg in SCHEME_COLOURS:
		if k == key:
			return bg, fg
	return SCHEME_COLOURS[0][1], SCHEME_COLOURS[0][2]
