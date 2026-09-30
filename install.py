import argparse
import ctypes
import os
from pathlib import Path
import shutil
import sys
import winreg


APP_DIR = Path(os.environ['LOCALAPPDATA']) / 'Video8BitTool'
EXTENSIONS = ('.mp4', '.mov', '.mkv', '.m4v', '.avi', '.webm', '.mxf', '.wmv')
VERB = 'Video8BitTool.Convert'


def main():
    parser = argparse.ArgumentParser(description='Install or remove the video context menu.')
    parser.add_argument('--lang', choices=['ko', 'en'], default='en')
    parser.add_argument('--uninstall', action='store_true')
    args = parser.parse_args()
    if not args.uninstall:
        pythonw = Path(sys.executable).with_name('pythonw.exe')
        if not pythonw.is_file():
            raise SystemExit('pythonw.exe not found. Install Python for Windows with Tkinter.')
        from convert_video import binary, TEXT
        binary('ffmpeg')
        binary('ffprobe')
        APP_DIR.mkdir(parents=True, exist_ok=True)
        source = Path(__file__).resolve().parent / 'convert_video.py'
        target = APP_DIR / source.name
        if source != target:
            shutil.copy2(source, target)
        command = f'"{pythonw}" "{target}" --lang {args.lang} "%1"'
    for extension in EXTENSIONS:
        path = f'Software\\Classes\\SystemFileAssociations\\{extension}\\shell\\{VERB}'
        if args.uninstall:
            for suffix in ('\\command', ''):
                try:
                    winreg.DeleteKey(winreg.HKEY_CURRENT_USER, path + suffix)
                except FileNotFoundError:
                    pass
        else:
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, path) as key:
                winreg.SetValueEx(key, '', 0, winreg.REG_SZ, TEXT[args.lang]['title'])
                winreg.SetValueEx(key, 'MUIVerb', 0, winreg.REG_SZ, TEXT[args.lang]['title'])
                winreg.SetValueEx(key, 'MultiSelectModel', 0, winreg.REG_SZ, 'Single')
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, path + '\\command') as key:
                winreg.SetValueEx(key, '', 0, winreg.REG_SZ, command)
    ctypes.windll.shell32.SHChangeNotify(0x08000000, 0, None, None)
    print('Context menu removed.' if args.uninstall else f'Context menu installed ({args.lang}).')


if __name__ == '__main__':
    main()
