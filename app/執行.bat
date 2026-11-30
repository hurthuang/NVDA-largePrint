@echo off
chcp 65001 >nul
rem 從原始碼執行大字顯示（獨立版）。第一次會建立 .venv、安裝 wxPython 和 comtypes（要連網路，約一分鐘）。
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
	echo 第一次執行：安裝需要的套件，請稍候……
	python -m venv .venv
	".venv\Scripts\python.exe" -m pip install -r requirements.txt
)
start "" ".venv\Scripts\pythonw.exe" largeprint_app.py
