"""準備數學式用的檔案，放進 app\\math（不進版控；打包時一起帶著）。

用法（在 app 資料夾）：.venv\\Scripts\\python getmath.py <MathJax 3 的 es5 資料夾> [NVDA 的資料夾]
- MathJax 3（Apache 2.0）：tex-svg.js、input\\mml*
- MathCAT（MIT）：NVDA 內附的 libmathcat_py.pyd 和 Rules，只留中文、英文
"""

import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "math")


def main():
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
	shutil.copy(os.path.join(HERE, "mathdraw.html"), os.path.join(OUT, "draw.html"))
	size = sum(os.path.getsize(os.path.join(b, f)) for b, _d, fs in os.walk(OUT) for f in fs)
	print("done:", OUT, round(size / 1e6, 1), "MB")


if __name__ == "__main__":
	main()
