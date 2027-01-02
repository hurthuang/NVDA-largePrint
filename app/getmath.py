"""準備數學式用的檔案，放進 app\\math（不進版控；打包時一起帶著）。

用法（在 app 資料夾）：.venv\\Scripts\\python getmath.py <MathJax 3 的 es5 資料夾> [NVDA 的資料夾]
- MathJax 3（Apache 2.0）：tex-svg.js、input\\mml*
用語改了（WORDS）：python getmath.py --words
- MathCAT（MIT）：NVDA 內附的 libmathcat_py.pyd 和 Rules，只留中文、英文
"""

import os
import re
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "math")


# 中文念法裡跟台灣課本不一樣的用語
WORDS = {
	"±": "正負", "∓": "負正", "∔": "加減", "∸": "減加",  # 後兩個借來放 a±b（mathfix.py）
	 "∽": "相似於", "~": "波浪符", "⇒": "推得", "⇔": "等價於", "↔": "雙向箭頭", "⋯": "點點點", "□": "方框", "▢": "方框",
	"′": "撇", "″": "雙撇", "㎝": "公分", "㎠": "平方公分", "㎤": "立方公分",
}


def patchWords(rules):
	folder = os.path.join(rules, "Languages", "zh", "tw")
	left = set(WORDS)
	for name in ("unicode.yaml", "unicode-full.yaml"):
		path = os.path.join(folder, name)
		with open(path, encoding="utf-8", newline="") as f:
			text = f.read()
		for c, word in WORDS.items():
			text, n = re.subn(r'(?m)^( - "%s": *\[)[Tt]: *"[^"]*"' % re.escape(c), lambda m: m[1] + 'T: "%s"' % word, text)
			if n:
				left.discard(c)
		with open(path, "w", encoding="utf-8", newline="") as f:
			f.write(text)
	if left:
		raise SystemExit("not found in the rules: " + " ".join(left))
	for name, old, new in (
		("definitions.yaml", '"m": "米"', '"m": "公尺"'),
		(os.path.join("SharedRules", "general.yaml"), 'T: "項目"', 'T: "的"'),  # Σ、∫：從 1 到 n「的」k
	):
		path = os.path.join(folder, name)
		with open(path, encoding="utf-8", newline="") as f:
			text = f.read()
		if old not in text and new not in text:
			raise SystemExit("not found in " + name + ": " + old)
		with open(path, "w", encoding="utf-8", newline="") as f:
			f.write(text.replace(old, new))


def main():
	if sys.argv[1:] == ["--words"]:  # 只改現有念法檔的用語
		patchWords(os.path.join(OUT, "Rules"))
		return
	mj = sys.argv[1]
	nvda = sys.argv[2] if len(sys.argv) > 2 else r"C:\Program Files\NVDA"
	shutil.rmtree(OUT, ignore_errors=True)
	os.makedirs(os.path.join(OUT, "mathjax", "input"))
	shutil.copy(os.path.join(mj, "tex-svg.js"), os.path.join(OUT, "mathjax"))
	shutil.copy(os.path.join(mj, "input", "mml.js"), os.path.join(OUT, "mathjax", "input"))
	shutil.copytree(os.path.join(mj, "input", "mml"), os.path.join(OUT, "mathjax", "input", "mml"))
	shutil.copy(os.path.join(nvda, "libmathcat_py.pyd"), OUT)

	def skip(folder, names):
		# 其他語言、點字用不到
		base = os.path.basename(folder)
		if base == "Languages":
			return [n for n in names if n not in ("zh", "en")]
		return ()

	shutil.copytree(os.path.join(nvda, "include", "nvda-mathcat", "assets", "Rules"), os.path.join(OUT, "Rules"), ignore=skip)
	patchWords(os.path.join(OUT, "Rules"))
	shutil.copy(os.path.join(HERE, "mathdraw.html"), os.path.join(OUT, "draw.html"))
	size = sum(os.path.getsize(os.path.join(b, f)) for b, _d, fs in os.walk(OUT) for f in fs)
	print("done:", OUT, round(size / 1e6, 1), "MB")


if __name__ == "__main__":
	main()
