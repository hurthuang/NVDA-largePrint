# 邊打邊念的規則：python tests/test_typeecho.py
# recorded.json 是實機錄下來的（微軟注音打在 Word、傳統記事本裡，每 50 毫秒讀一次）。

import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from typeecho import TypeEcho  # noqa: E402


def run(steps, start=("", ""), **opts):
	"""steps：(前, 後, {旗標}) 或只有前面的字；回傳念出來的 [(種類, 字)]。"""
	e = TypeEcho()
	e.update(("x", *start), 0, **opts)
	out = []
	for i, s in enumerate(steps):
		if isinstance(s, str):
			s = (s, "", {})
		out += e.update(("x", s[0], s[1]), 1 + i * 0.05, **s[2], **opts)
	return out


def letters(text):
	return [text[: i + 1] for i in range(len(text))]


def texts(out):
	return [t for _k, t in out]


class Options(unittest.TestCase):
	def test_punctuation(self):
		"""標點一定要念：開頭就打、連著打、句子後面的下引號；一段的結尾接在那一段後面念。"""
		self.assertEqual(texts(run(["，", "，，", "，，。"])), ["逗號", "逗號", "句號"])
		self.assertEqual(texts(run(["好", "好。", "好。」"])), ["好", "好。 句號", "下引號"])
		self.assertEqual(texts(run(["好", "好。"], chars=False)), ["好。"])

	def test_no_tones(self):
		steps = ["ㄨ", "ㄨㄛ", ("ㄨㄛˇ", "", {"tone": 3}), ("我", "", {"tone": 3})]
		self.assertEqual(run(steps, symbols=True), [("symbol", "ㄨ"), ("symbol", "ㄛ"), ("symbol", "三聲"), ("char", "我")])
		self.assertEqual(run(steps, symbols=True, tones=False), [("symbol", "ㄨ"), ("symbol", "ㄛ"), ("char", "我")])
		direct = ["ㄨ", ("我", "", {"tone": 3})]
		self.assertEqual(run(direct, symbols=True), [("symbol", "ㄨ"), ("tone", "三聲"), ("char", "我")])
		self.assertEqual(run(direct, symbols=True, tones=False), [("symbol", "ㄨ"), ("char", "我")])

	def test_enter_after_choosing(self):
		"""用方向鍵選過候選字，按 Enter 送出照樣念。"""
		nav, enter = {"nav": True}, {"enter": True, "enterAt": 1.2}
		steps = ["前面", "前面我", "前面我門", ("前面我們", "", nav)] + [("前面我們", "", enter)] * 8
		self.assertIn(("sentence", "我們"), run(steps, start=("前面", "")))
		# 方向鍵離開、改的是別的地方：不算
		steps = ["前面", "前面我", ("後面我", "", nav)] + [("後面我", "", enter)] * 8
		self.assertNotIn("sentence", [k for k, _t in run(steps, start=("前面", ""))])


class Recorded(unittest.TestCase):
	def replay(self, name, **opts):
		with open(os.path.join(HERE, "recorded.json"), encoding="utf-8") as f:
			rows = json.load(f)[name]
		e, out, keys = TypeEcho(), [], {}
		for r in rows:
			if r[1] == "key":
				keys[r[2]] = r[0]
				continue
			t, before, after, comp = r
			flags = {k: t - at < 1 for k, at in keys.items()}
			out += e.update(("x", before, after), t, composing=comp, **flags, **opts)
		return out

	def test_word(self):
		out = self.replay("word")
		said = "".join(t for k, t in out if k == "char")
		# 逐字念，順序對、不重複；第一個音節剛打完時輸入法先給「金」
		self.assertEqual(said, "金天天氣很好我們一起去公園玩球然後在回家吃飯看書我了")
		self.assertEqual([t for k, t in out if k == "sentence"], ["今天天氣很好我們一起去公園玩球然後再回家吃飯看書我了。 句號"])
		self.assertEqual(texts(out)[-1], "刪除 句號")

	def test_notepad_overflow(self):
		"""打太長、前面的字被丟出組字區時不念，送出後念一次。"""
		s = "今天天氣很好我們一起去公園玩球然後再回家吃飯看書" * 2
		self.assertEqual(self.replay("notepad"), [
			("char", s), ("sentence", s + "我了。 句號"), ("delete", "刪除 句號")])
		self.assertEqual(self.replay("notepad", chars=False), [("sentence", s + "我了。")])


class Rules(unittest.TestCase):
	def test_letters_then_word(self):
		self.assertEqual(run(letters("a cat "), letters=True), [
			("char", "a"), ("char", "c"), ("char", "a"), ("char", "t"), ("word", "cat")])
		# 不念字母：遇到空白、標點、國字才念整個字
		self.assertEqual(run(letters("a cat ")), [("word", "a"), ("word", "cat")])
		self.assertEqual(run(letters("cat,"), sentences=False), [("word", "cat"), ("char", "逗點")])
		self.assertEqual(run(letters("don't ")), [("word", "don't")])
		self.assertEqual(run(letters("2026年")), [("word", "2026"), ("char", "年")])
		self.assertEqual(run(["o", "ok", "ok\n"], sentences=False), [("word", "ok")])
		self.assertEqual(run(letters("ab "), letters=True, chars=False, sentences=False), [("char", "a"), ("char", "b")])
		# 念注音符號、念字母是分開的兩個開關
		self.assertEqual(run(letters("ab "), symbols=True), [("word", "ab")])
		self.assertEqual(run(["ㄐ", "ㄐㄧ", "幾", "幾a"], letters=True), [("char", "幾"), ("char", "a")])

	def test_segments(self):
		"""逗號、分號、冒號也是一段的結尾；頓號、數字裡的不算。"""
		self.assertEqual([t for k, t in run(letters("今天，很好；對：好。")) if k == "sentence"], ["今天， 逗號", "很好； 分號", "對： 冒號", "好。 句號"])
		self.assertEqual([t for k, t in run(letters("一、二 1,000 12:30 a cat, and ")) if k == "sentence"], ["一、二 1,000 12:30 a cat,"])
		self.assertEqual(run(letters("Yes, ")), [("word", "Yes"), ("char", "逗點")])  # 只有一個字：不重念
		self.assertEqual(run(letters("今，"), sentences=False), [("char", "今"), ("char", "逗號")])
		# 打空白時念過的那一段，按 Enter 不重念；還沒打空白就按 Enter 才念
		ent = {"enter": True}
		self.assertEqual(run(["i am 12,", "i am 12, ", ("", "", ent)])[1:], run(["i am 12,", "i am 12, "])[1:])
		self.assertEqual(run(letters("it is big.") + [("", "", ent)])[-1], ("sentence", "it is big."))
		# 兩個字母一次讀到、還沒念過：按 Enter 或打標點要念
		self.assertEqual(run(["i am 12, ", "i am 12, ok", ("", "", ent)])[-1], ("sentence", "ok"))
		self.assertEqual(run(["ok", ("", "", ent)], sentences=False), [("word", "ok")])
		# 記事本一次送出好幾段：全部念
		held = [("", "", {"composing": True})]
		self.assertEqual(run(held + ["今天，很好。再"]), [("sentence", "今天，很好。再")])
		self.assertEqual(run(held + ["我說 hello 再見"], sentences=False), [("char", "我說 hello 再見")])

	def test_autocorrect_capital(self):
		self.assertEqual(run(["r", "ru", "rup", "Rup "])[-1], ("word", "Rup"))

	def test_english_sentence(self):
		out = run(letters("Pi is 3.14. ") )
		self.assertEqual([t for k, t in out if k == "sentence"], ["Pi is 3.14."])
		self.assertEqual(out[-1][0], "sentence")

	def test_fast_english(self):
		"""打得快：空白和下一個字母同一次讀到。"""
		self.assertEqual(run(["ca", "cat", "cat d"], letters=True)[-2:], [("word", "cat"), ("char", "d")])
		self.assertEqual(run(["it is big", "it is big.", "it is big. o"])[-1], ("sentence", "it is big."))

	def test_symbols(self):
		steps = ["ㄐ", "ㄐㄧ", "ㄐㄧㄣ", ("金", "", {"tone": 1}), ("", "金ㄊ", {}), ("金ㄊ", "", {"tone": 1}), "金ㄊㄧ",
			("金ㄊ", "", {"erase": True})]
		want = [("symbol", "ㄐ"), ("symbol", "ㄧ"), ("symbol", "ㄣ"), ("tone", "一聲"), ("char", "金"),
			("symbol", "ㄊ"), ("symbol", "ㄧ"), ("symbol", "刪除 ㄧ")]
		self.assertEqual(run(steps, symbols=True), want)
		self.assertEqual(run(steps), [("char", "金")])
		self.assertEqual(run(steps[:4], symbols=True, chars=False), want[:4])
		# 打得快：成字和下一個注音同一次讀到
		self.assertEqual(run(["ㄏㄠ", ("好ㄨ", "", {"tone": 3})], symbols=True)[-3:],
			[("tone", "三聲"), ("char", "好"), ("symbol", "ㄨ")])

	def test_cangjie(self):
		"""實機錄的順序：字根就是普通的國字，按空白才成字。時間：第 i 步是 1 + i * 0.05。"""
		seq = ["日", "日月", ("明", "", {"spaceAt": 1.08}), "明一", "明一大", ("明天", "", {"spaceAt": 1.23})]
		self.assertEqual(run(seq, roots=True, symbols=True), [("symbol", "日"), ("symbol", "月"), ("char", "明"),
			("symbol", "一"), ("symbol", "大"), ("char", "天")])
		self.assertEqual(run(seq, roots=True), [("char", "明"), ("char", "天")])
		# 只有一個字根的字：按空白後看起來沒變
		one = ["日"] + [("日", "", {"spaceAt": 1.03})] * 7
		self.assertEqual(run(one, roots=True, symbols=True), [("symbol", "日"), ("char", "日")])
		self.assertEqual(run(one, roots=True), [("char", "日")])
		# 沒等到就打下一個字
		self.assertEqual(run(["日"] * 3 + [("日一", "", {"spaceAt": 1.05})], roots=True, symbols=True),
			[("symbol", "日"), ("char", "日"), ("symbol", "一")])
		# 同一個字根按兩次；打得快，成字和下一個字根一起讀到
		self.assertEqual(run(["木", "木木", "林日"], roots=True, symbols=True),
			[("symbol", "木"), ("symbol", "木"), ("char", "林"), ("symbol", "日")])
		er = {"erase": True}
		self.assertEqual(run(["日", "日月", ("日", "", er), ("", "", er)], roots=True, symbols=True)[2:],
			[("symbol", "刪除 月"), ("symbol", "刪除 日")])
		self.assertEqual(run([("明天", "", er)], ("明天日", ""), roots=True), [("delete", "刪除 日")])
		# 網頁：字先出來、游標慢一步
		self.assertEqual(run([("明天", "日", {}), "明天日"], ("明天", ""), roots=True, symbols=True), [("symbol", "日")])
		# 記事本：組字中讀不到，送出來的「日」是打好的字
		self.assertEqual(run([("", "", {"composing": True}), "日"], roots=True, symbols=True), [("char", "日")])
		# 網頁：按 Enter 換行後打第一個字，才換到新的一段
		ent = {"enter": True}
		self.assertEqual(run([("明\n", "", ent), ("日", "", ent), ("日月", "", ent), "明"], ("明", ""), roots=True), [("sentence", "明"), ("char", "明")])
		# 拆錯了按 Esc：不念
		self.assertEqual(run(["Z", "ZZ", ""], roots=True), [])

	def test_commit(self):
		"""注音按 Enter 送出：字沒變，再念一次送出的字；接著的 Enter 才是換行。"""
		at = {"enter": True, "enterAt": 1.05}
		seq = ["今", "今天"] + [("今天", "", at)] * 12
		want = [("char", "今"), ("char", "天"), ("sentence", "今天")]
		self.assertEqual(run(seq), want)
		self.assertEqual(run(seq, sentences=False), want)
		self.assertEqual(run(seq + [("", "", {"enter": True, "enterAt": 1.7})]), want)  # 換行：不重念
		self.assertEqual(run([("他今", "好", {})] + [("他今", "好", at)] * 9, ("他", "好"))[-1], ("sentence", "今"))
		# 換行（字馬上變了）、已經用句號念過整句、英文、倉頡：不多念
		self.assertEqual(run(["今天", ("今天\n", "", at)] + [("今天\n", "", at)] * 9), [("char", "今天")])
		self.assertEqual(run(["今", "今。"] + [("今。", "", at)] * 9), [("char", "今"), ("sentence", "今。 句號")])
		self.assertEqual(run(["c", "ca"] + [("ca", "", at)] * 9, letters=True), [("char", "c"), ("char", "a")])
		self.assertEqual(run(["明"] + [("明", "", at)] * 9, roots=True), [("char", "明")])
		# 換行後馬上打字：那次 Enter 不能又當成送出
		nl = ["好", ("好\n", "", at), ("我", "", at)] + [("我", "", at)] * 9
		self.assertEqual(run(nl), [("char", "好"), ("sentence", "好"), ("char", "我")])
		# 沒打字就按 Enter、方向鍵離開之後才按
		self.assertEqual(run([("今天", "", at)] * 12, ("今天", "")), [])
		self.assertEqual(run(["昨今天", ("", "昨今天", {"nav": True})] + [("", "昨今天", at)] * 9, ("昨", "")), [("char", "今天")])

	def test_two_sentences(self):
		out = run(["你好", "你好。", "你好。再", "你好。再見", "你好。再見！"])
		self.assertEqual(texts(out), ["你好", "句號", "再", "見", "再見！ 驚嘆號"])  # 「你好」剛整段念過，不重念

	def test_enter(self):
		enter = {"enter": True}
		self.assertEqual(run(["你", "你好", ("", "", enter)])[-1], ("sentence", "你好"))
		self.assertEqual(run(["你", "你好", "你好\n"])[-1], ("sentence", "你好"))
		self.assertEqual(run(["你", "你好", ("", "", enter)], sentences=False), [("char", "你"), ("char", "好")])
		# 網頁編輯區：換到空的一段時還是回報在上一段；Word 會先這樣、再換到新的一段
		web = ["你", "你好", ("你好", "\r", enter)]
		self.assertEqual(run(web), [("char", "你"), ("char", "好"), ("sentence", "你好")])
		self.assertEqual(run(web + [("", "", enter)]), run(web))
		# 網頁換行後馬上用注音打字：上一句不重念
		self.assertEqual(run(["你", "你好", ("你好\n", "", enter), ("ㄐ", "", enter), ("金", "", enter)])[-2:],
			[("sentence", "你好"), ("char", "金")])
		# 在一段中間按 Enter：只念前面那一截
		self.assertEqual(run([("今天天", "下雨", {}), ("", "下雨", enter)], ("今天", "下雨"))[-1], ("sentence", "今天天"))

	def test_silent(self):
		self.assertEqual(run([("第二行", "", {"nav": True})], ("第一行", "")), [])
		self.assertEqual(run([("第", "一行", {"nav": True})], ("第一行", "")), [])
		self.assertEqual(run([("貼上的字", "", {"paste": True})]), [])
		self.assertEqual(run(["很" * 50]), [])
		self.assertEqual(run(["ㄐ", "ㄐㄧ", "ㄐ", "", "ˉ"]), [])
		self.assertEqual(run(letters("cat ") + ["cat 你好。"], chars=False, sentences=False), [])

	def test_other_field(self):
		e = TypeEcho()
		e.update(("a", "你", ""), 0)
		self.assertEqual(e.update(("b", "你好", ""), 1), [])
		self.assertEqual(e.update(("b", "你好嗎", ""), 2), [("char", "嗎")])

	def test_erase(self):
		er = {"erase": True}
		self.assertEqual(run([("你", "", er)], ("你好", "")), [("delete", "刪除 好")])
		self.assertEqual(run([("你", "", er)], ("你", "好")), [("delete", "刪除 好")])  # Delete 鍵
		self.assertEqual(run([("", "", er)], ("今天天氣很好", "")), [("delete", "刪除 6 個字")])

	def test_pick_candidate(self):
		self.assertEqual(run(["回佳"], ("回家", "")), [("char", "佳")])
		self.assertEqual(run(["他在家"], ("她在家", "")), [("char", "他")])

	def test_punctuation(self):
		self.assertEqual(run(["你，", "你， "], ("你", ""), sentences=False), [("char", "逗號"), ("char", "空白")])

	def test_caret_late(self):
		"""游標慢一步：等下一次，不會重念整段；一直對不上就照新的當基準。"""
		self.assertEqual(run([("", "今天天氣很", {}), "今天天氣很好"], ("今天天氣", "")), [("char", "很好")])
		self.assertEqual(run([("", "別的字", {})] * 9 + ["別的字"], ("今天", "")), [])


if __name__ == "__main__":
	unittest.main()
