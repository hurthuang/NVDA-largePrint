# 快速鍵：每個指令可以有好幾個按鍵，文字寫成「Ctrl+Alt+PageDown」這樣存在設定檔。
# 設定檔只存改過的指令（settings["hotkeys"] = {指令: [按鍵, …]}），沒改的照這裡的預設。

MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x8, 0x4000
MOD_NAMES = [(MOD_CONTROL, "Ctrl"), (MOD_ALT, "Alt"), (MOD_SHIFT, "Shift"), (MOD_WIN, "Win")]

# (指令, 說明, 預設按鍵)。筆電的 PageUp／PageDown 要按 Fn，所以上一行、下一行多一組 [ ]
COMMANDS = [
	("toggle", "開關大字顯示", ["Ctrl+Alt+Z"]),
	("lock", "鎖住大字／解除", ["Ctrl+Alt+L"]),
	("speak", "從這裡念下去／停止", ["Ctrl+Alt+S"]),
	("next", "下一頁／下一行", ["Ctrl+Alt+PageDown", "Ctrl+Alt+]"]),
	("previous", "上一頁／上一行", ["Ctrl+Alt+PageUp", "Ctrl+Alt+["]),
	("bigger", "字放大", ["Ctrl+Alt+="]),
	("smaller", "字縮小", ["Ctrl+Alt+-"]),
	("autoRead", "自動朗讀開／關", ["Ctrl+Alt+R"]),
	("capSpeak", "念出字幕開／關（YouTube、Netflix）", []),
	("typeEcho", "邊打邊念開／關", ["Ctrl+Alt+E"]),
	("echoSymbols", "念／不念組字（注音、倉頡字根）", []),
	("echoLetters", "念／不念英文字母", []),
	("mathCaps", "數學式的「大寫」：自動／一律念／一律不念", []),
	("caretChar", "上下左右鍵念游標所在的字：開／關", []),
	("unit", "一行／整段", ["Ctrl+Alt+P"]),
	("zhuyin", "注音開／關", ["Ctrl+Alt+B"]),
	("settings", "設定", ["Ctrl+Alt+O"]),
	("profile", "換下一組設定", []),
	("quit", "結束大字顯示", ["Ctrl+Alt+Q"]),
]
LABELS = {name: label for name, label, _k in COMMANDS}
DEFAULT_KEYS = {name: keys for name, _l, keys in COMMANDS}

# 虛擬鍵 ↔ 名稱（字母、數字另外算）
_VK_NAMES = {
	0x08: "Backspace", 0x09: "Tab", 0x0D: "Enter", 0x20: "Space",
	0x21: "PageUp", 0x22: "PageDown", 0x23: "End", 0x24: "Home",
	0x25: "Left", 0x26: "Up", 0x27: "Right", 0x28: "Down",
	0x2D: "Insert", 0x2E: "Delete",
	0xBA: ";", 0xBB: "=", 0xBC: ",", 0xBD: "-", 0xBE: ".", 0xBF: "/", 0xC0: "`",
	0xDB: "[", 0xDC: "\\", 0xDD: "]", 0xDE: "'",
	0x6A: "NumPad*", 0x6B: "NumPad+", 0x6D: "NumPad-", 0x6E: "NumPad.", 0x6F: "NumPad/",
}
for _i in range(10):
	_VK_NAMES[0x60 + _i] = f"NumPad{_i}"
for _i in range(1, 25):
	_VK_NAMES[0x6F + _i] = f"F{_i}"
for _c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789":
	_VK_NAMES[ord(_c)] = _c
_NAME_VKS = {n.lower(): vk for vk, n in _VK_NAMES.items()}
# 不能單獨當按鍵的（修飾鍵本身）
MODIFIER_VKS = {0x10, 0x11, 0x12, 0x5B, 0x5C, 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5, 0x14, 0x90, 0x91}


def keyName(vk):
	return _VK_NAMES.get(vk)


def fmt(mods, vk):
	"""(修飾鍵, 虛擬鍵) → 「Ctrl+Alt+]」。不認得的鍵回傳 None。"""
	name = keyName(vk)
	if name is None:
		return None
	return "+".join([n for m, n in MOD_NAMES if mods & m] + [name])


def parse(text):
	"""「Ctrl+Alt+]」→ (修飾鍵, 虛擬鍵)；看不懂回傳 None。最後一段是鍵（「Ctrl+Alt++」不會有，= 鍵寫成 =）。"""
	if not isinstance(text, str) or not text:
		return None
	parts = text.split("+")
	key = parts[-1]
	if key == "" and len(parts) >= 2:  # 「Ctrl+Alt+」後面接的是 + 號：不支援
		return None
	mods = 0
	names = {n.lower(): m for m, n in MOD_NAMES}
	names.update({"control": MOD_CONTROL, "windows": MOD_WIN})
	for p in parts[:-1]:
		m = names.get(p.strip().lower())
		if m is None:
			return None
		mods |= m
	vk = _NAME_VKS.get(key.strip().lower())
	if vk is None:
		return None
	return mods, vk


def usable(mods):
	"""至少兩個修飾鍵、其中一個是 Ctrl、Alt 或 Win（Ctrl+Alt+]、Ctrl+Shift+F5…）。
	只有一個（Alt+F4、Ctrl+C、Alt+字母）會搶走程式自己的快速鍵和選單，打字也會被吃掉。"""
	n = sum(1 for m, _n in MOD_NAMES if mods & m)
	return n >= 2 and bool(mods & (MOD_CONTROL | MOD_ALT | MOD_WIN))


def normalize(text):
	"""寫法統一（大小寫、修飾鍵順序），比對重複用。"""
	p = parse(text)
	return fmt(*p) if p else None


def keysFor(settings, name):
	"""這個指令現在的按鍵（設定改過就用設定的，沒改用預設）。"""
	got = (settings.get("hotkeys") or {}).get(name)
	if isinstance(got, list):
		return [k for k in got if isinstance(k, str)]
	return list(DEFAULT_KEYS.get(name, []))


def allKeys(settings):
	return {name: keysFor(settings, name) for name, _l, _k in COMMANDS}


def overrides(keys):
	"""{指令: [按鍵]} → 只留跟預設不一樣的（存設定檔用）。"""
	return {name: list(v) for name, v in keys.items() if v != DEFAULT_KEYS.get(name)}


def menuKey(settings, name):
	"""選單上顯示的第一個按鍵（沒有就空字串）。"""
	keys = keysFor(settings, name)
	return keys[0] if keys else ""


def describe(settings, name):
	keys = keysFor(settings, name)
	return "、".join(keys) if keys else "沒有"
