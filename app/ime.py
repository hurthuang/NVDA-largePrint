# 現在用的輸入法：名稱（切換時念出來），和是不是倉頡。
# 倉頡：倉頡組字中的字根（日月金木…）讀起來就是普通的國字，要先知道輸入法才分得出來。

import ctypes
import ctypes.wintypes as wt
import threading
import time

import comtypes
from comtypes import COMMETHOD, GUID, HRESULT, IUnknown


class _Profile(ctypes.Structure):
	_fields_ = [("type", wt.DWORD), ("lang", wt.WORD), ("clsid", GUID), ("profile", GUID), ("category", GUID),
		("substitute", ctypes.c_void_p), ("caps", wt.DWORD), ("hkl", ctypes.c_void_p), ("flags", wt.DWORD)]


class _ProfileMgr(IUnknown):
	_iid_ = GUID("{71C6E74C-0F28-11D8-A82A-00065B84435C}")
	_methods_ = [COMMETHOD([], HRESULT, n) for n in (
		"ActivateProfile", "DeactivateProfile", "GetProfile", "EnumProfiles", "ReleaseInputProcessor",
		"RegisterProfile", "UnregisterProfile")] + [
		COMMETHOD([], HRESULT, "GetActiveProfile", (["in"], ctypes.POINTER(GUID)), (["in"], ctypes.POINTER(_Profile)))]


_PROFILES = GUID("{33C53A50-F456-4884-B049-85FD643ECFED}")
_KEYBOARD = GUID("{34745C63-B2F0-4784-8B67-5E12C8701A31}")
_CANGJIE = GUID("{4BDF9F03-C7D3-11D4-B2AB-0080C882687E}")  # 微軟倉頡
_names = None
KEEP = 0.1  # 這麼久以內問過就用上次的答案
_last, _askedAt = None, -1.0


class _Profiles(IUnknown):
	_iid_ = GUID("{1F02B6C5-7842-4EE6-8A0B-9A24183A95CA}")
	_methods_ = [COMMETHOD([], HRESULT, n) for n in (
		"Register", "Unregister", "AddLanguageProfile", "RemoveLanguageProfile", "EnumInputProcessorInfo",
		"GetDefaultLanguageProfile", "SetDefaultLanguageProfile", "ActivateLanguageProfile", "GetActiveLanguageProfile")] + [
		COMMETHOD([], HRESULT, "GetLanguageProfileDescription", (["in"], ctypes.POINTER(GUID)), (["in"], wt.WORD),
			(["in"], ctypes.POINTER(GUID)), (["out"], ctypes.POINTER(comtypes.BSTR)))]


def _ask(out):
	try:
		comtypes.CoInitialize()
		try:
			mgr = comtypes.CoCreateInstance(_PROFILES, interface=_ProfileMgr)
			p = _Profile()
			mgr.GetActiveProfile(ctypes.byref(_KEYBOARD), ctypes.byref(p))
			out.append(p)
			del mgr
		finally:
			comtypes.CoUninitialize()
	except (OSError, comtypes.COMError):
		pass


def _active():
	"""現在的輸入法（_Profile），問不到是 None。每次都要開新的執行緒問（約 3 毫秒）：
	實測用 Win+空白、Ctrl+Shift 切換後，問過的執行緒會一直回答舊的。"""
	global _last, _askedAt
	now = time.monotonic()
	if now - _askedAt >= KEEP:
		out = []
		t = threading.Thread(target=_ask, args=(out,), name="largePrint-ime", daemon=True)
		t.start()
		t.join(0.2)
		if out:
			_last = out[0]
		_askedAt = time.monotonic()
	return _last


def cangjie():
	"""現在的輸入法是微軟倉頡（不管中英文模式）。問不到當作不是。"""
	p = _active()
	return p is not None and p.profile == _CANGJIE


def current():
	"""現在的輸入法：(代號, 是不是輸入法)；只是鍵盤配置（英文鍵盤）時後面是 False。問不到是 None。"""
	p = _active()
	if p is None:
		return None
	if p.type == 1:
		return (p.lang, str(p.clsid), str(p.profile)), True
	return (p.lang, str(p.hkl), ""), False


def name(key):
	"""輸入法的名稱（微軟注音、微軟倉頡…）；鍵盤配置念「英文鍵盤」這樣。"""
	global _names
	lang, clsid, profile = key
	if profile:
		try:
			if _names is None:
				_names = comtypes.CoCreateInstance(_PROFILES, interface=_Profiles)
			s = _names.GetLanguageProfileDescription(ctypes.byref(GUID(clsid)), lang, ctypes.byref(GUID(profile)))
			if s:
				return s
		except (OSError, comtypes.COMError):
			pass
		return "輸入法"
	buf = ctypes.create_unicode_buffer(100)
	ctypes.windll.kernel32.GetLocaleInfoW(lang & 0x3FF, 0x6F, buf, 100)  # LOCALE_SLOCALIZEDLANGUAGENAME
	return (buf.value or "") + "鍵盤"
