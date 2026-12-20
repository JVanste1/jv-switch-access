# PyInstaller spec for JV Switch Access (one folder, so every part can be replaced)
from PyInstaller.utils.hooks import collect_data_files
words = [d for d in collect_data_files("spellchecker") if d[0].endswith("en.json.gz")]
a = Analysis(["switch_keyboard.pyw"], datas=words,
             hiddenimports=["spellchecker", "mouse_icons", "pystray._win32"],
             excludes=["numpy", "ssl", "_ssl", "unittest", "pydoc"], noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="JV Switch Access", console=False,
          icon="switch_keyboard.ico", upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name="JV Switch Access", upx=False)
