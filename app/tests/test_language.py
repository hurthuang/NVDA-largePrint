# 中文的符號規則只在中文裡作用：.venv\Scripts\python.exe tests\test_language.py

import os
import sys
import unittest

APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [APP, os.path.join(APP, "..", "globalPlugins", "largePrint")]
import language  # noqa: E402
import superscript  # noqa: E402
import wordmath  # noqa: E402
from voice import parts, sayable  # noqa: E402

SAID = [
	# 中文，和只有算式的一行：照中文規則
	("若 x＜3，求 x－y", "若 x小於3，求 x減y"), ("x＜3", "x小於3"), ("ac＝bc－3", "ac＝bc減3"), ("sin x－cos x", "sin x減cos x"),
	("pH＞7", "pH大於7"), ("10 kgw－3 kgw", "10 kgw減3 kgw"), ("用 Word 算 5－3", "用 Word 算 5減3"),
	("(A) 5－3　(B) apple", "(A) 5減3　(B) apple"), ("の味 5－3", "の味 5減3"), ("3ax＋by＝2", "3ax加by＝2"), ("yKCl＋zSO", "yKCl加zSO"), ("△ABC－△DEF", "三角形ABC減三角形DEF"),
	# 英文：不動
	("Find x if x－y＝3.", None), ("If x < 3, find y.", None), ("The price is 5－3.", None), ("Is x＋2＝5?", None), ("It is 5－3", None),
	# 中文夾一段英文：英文那一段不動，中文的照樣換
	("請翻譯 If x < 3, find x. 這句", None), ("計算 5－3，再翻譯 If x < 3, find x－y.", "計算 5減3，再翻譯 If x < 3, find x－y."),
	("「Solve x－3＝5」的答案是－8", "「Solve x－3＝5」的答案是負8"),
	# 別的語言：那一句不動
	("5－3を計算します", None), ("計算 5－3。山田さんは5－3を計算します。共 7－2 個", "計算 5減3。山田さんは5－3を計算します。共 7減2 個"),
	("5－3을 계산", None), ("Вычислите 5－3", None),
]


class Language(unittest.TestCase):
	def test_said(self):
		for text, want in SAID:
			with self.subTest(text):
				said, where = sayable(text)
				self.assertEqual(said, want or text)
				if where is not None:
					self.assertEqual(len(where), len(said))
					self.assertEqual(where, sorted(where))

	def test_math_in_a_sentence(self):
		self.assertEqual(language.of("If  then find the value."), "en")
		for text in ("若  則", "", "  ＝  ", "(A)  (B)", "AB ="):
			self.assertEqual(language.of(text), "zh")
		self.assertEqual(wordmath._langOf("If \x13EMBED Equation.DSMT4\x14/\x15 then"), "en")
		self.assertEqual(wordmath._langOf("\x13EMBED Equation.DSMT4\x14/\x15"), "zh")
		# 英文句子裡的數學式念英文：整句同一個英文語音；中文句子裡的還是中文語音
		text = "If x is less than 3, then stop"
		self.assertEqual(parts(text, language.mask(text, [(3, 19)])), [(True, 0, len(text))])
		text = "The value x stays"
		self.assertEqual(parts(text, language.mask(text, [(10, 11)])), [(True, 0, len(text))])
		text = "若 x 則"
		self.assertEqual(parts(text, language.mask(text, [(2, 3)])), [(False, 0, len(text))])

	def test_scripts(self):
		def said(text, marks):
			return wordmath._foreignScripts(text, [], superscript.rewrite(text, marks))

		text = "If x2－1＝0, find x"
		got, spans, where = said(text, [0] * 4 + [1] + [0] * (len(text) - 5))
		self.assertEqual(got, text)
		self.assertEqual(spans, [(4, 5, (("2", 1),))])
		self.assertEqual(where, list(range(len(text))))
		text = "若 x2－1＝0"
		self.assertIn("的平方", said(text, [0] * 3 + [1] + [0] * (len(text) - 4))[0])


if __name__ == "__main__":
	unittest.main()
