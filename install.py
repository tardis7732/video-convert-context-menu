"""Per-user Windows Explorer installation. No administrator rights required."""
import argparse
import ctypes
import os
from pathlib import Path
import shutil
import sys
import winreg

APP_DIR = Path(os.environ['LOCALAPPDATA']) / 'VideoConvertTool'
EXTENSIONS = ('.mp4', '.mov', '.mkv', '.m4v', '.avi', '.webm', '.mxf', '.wmv', 'video')
VERBS = {'prores': 'VideoConvertTool.ProRes', 'png': 'VideoConvertTool.PNG16'}
LEGACY_VERBS = ('Video8BitTool.Convert', 'VideoProResTool.Convert', 'VideoPNG16Tool.Convert')


def menu_path(extension, verb):
    return f'Software\\Classes\\SystemFileAssociations\\{extension}\\shell\\{verb}'


def remove_menu(path):
    for suffix in ('\\command', ''):
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, path + suffix)
        except FileNotFoundError:
            pass


def disable_legacy(extension):
    # Hide only the three old tool entries; do not touch other applications.
    for verb in LEGACY_VERBS:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, menu_path(extension, verb),
                                0, winreg.KEY_SET_VALUE) as key:
                winreg.SetValueEx(key, 'LegacyDisable', 0, winreg.REG_SZ, '')
        except FileNotFoundError:
            pass


def main():
    parser = argparse.ArgumentParser(description='Install ProRes HQ and PNG16 context menus.')
    parser.add_argument('--lang', choices=['ko', 'en'], default='ko')
    parser.add_argument('--uninstall', action='store_true')
    args = parser.parse_args()
    if not args.uninstall:
        pythonw = Path(sys.executable).with_name('pythonw.exe')
        if not pythonw.is_file():
            raise SystemExit('pythonw.exe not found. Install Windows Python with Tkinter.')
        from convert_video import binary, PROFILES
        binary('ffmpeg')
        binary('ffprobe')
        APP_DIR.mkdir(parents=True, exist_ok=True)
        source = Path(__file__).resolve().parent / 'convert_video.py'
        target = APP_DIR / source.name
        if source != target:
            shutil.copy2(source, target)
    for extension in EXTENSIONS:
        for profile, verb in VERBS.items():
            path = menu_path(extension, verb)
            if args.uninstall:
                remove_menu(path)
                continue
            title = PROFILES[profile][1][args.lang]['title']
            command = f'"{pythonw}" "{target}" --format {profile} --lang {args.lang} "%1"'
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, path) as key:
                for name, value in {'': title, 'MUIVerb': title,
                                    'MultiSelectModel': 'Player', 'NeverDefault': ''}.items():
                    winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, path + '\\command') as key:
                winreg.SetValueEx(key, '', 0, winreg.REG_SZ, command)
        if not args.uninstall:
            disable_legacy(extension)
    ctypes.windll.shell32.SHChangeNotify(0x08000000, 0, None, None)
    print('Context menus removed.' if args.uninstall else f'ProRes HQ + PNG16 installed ({args.lang}).')


if __name__ == '__main__':
    main()
