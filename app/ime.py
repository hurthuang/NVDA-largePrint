# 現在用的是不是倉頡：倉頡組字中的字根（日月金木…）讀起來就是普通的國字，要先知道輸入法才分得出來。
# 要在有訊息迴圈的執行緒（主執行緒）問，才看得到使用者切換輸入法。

import ctypes
import ctypes.wintypes as wt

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
_mgr = None


def cangjie():
	"""現在的輸入法是微軟倉頡（不管中英文模式）。問不到當作不是。"""
	global _mgr
	try:
		if _mgr is None:
			_mgr = comtypes.CoCreateInstance(_PROFILES, interface=_ProfileMgr)
		p = _Profile()
		_mgr.GetActiveProfile(ctypes.byref(_KEYBOARD), ctypes.byref(p))
		return p.profile == _CANGJIE
	except (OSError, comtypes.COMError):
		return False
