import argparse
import json
import os
from pathlib import Path
import queue
import shutil
import subprocess
import tempfile
import threading
import tkinter as tk
from tkinter import ttk


APP_DIR = Path(__file__).resolve().parent
NO_WINDOW = subprocess.CREATE_NO_WINDOW
TEXT = {
    'ko': {
        'title': '8비트 MP4로 변환', 'no_video': '영상 트랙이 없는 파일입니다.',
        'converting': 'H.264 8비트로 변환 중', 'verifying': '8비트 출력 확인 중…',
        'invalid': '8비트 출력 검증에 실패했습니다.', 'reading': '영상 정보를 확인하고 있습니다…',
        'cancelling': '변환을 취소하고 있습니다…', 'cancel': '취소', 'close': '닫기',
        'done': '완료: ', 'folder': '저장 폴더 열기', 'error': '변환 실패: ',
    },
    'en': {
        'title': 'Convert to 8-bit MP4', 'no_video': 'The file has no video track.',
        'converting': 'Converting to H.264 8-bit', 'verifying': 'Checking the 8-bit output…',
        'invalid': '8-bit output verification failed.', 'reading': 'Reading video information…',
        'cancelling': 'Cancelling conversion…', 'cancel': 'Cancel', 'close': 'Close',
        'done': 'Done: ', 'folder': 'Open output folder', 'error': 'Conversion failed: ',
    },
}


def binary(name):
    installed = shutil.which(name)
    if installed:
        return installed
    packages = Path(os.environ['LOCALAPPDATA']) / 'Microsoft/WinGet/Packages'
    matches = list(packages.glob(f'Gyan.FFmpeg.Essentials_*/**/bin/{name}.exe'))
    if not matches:
        raise RuntimeError('FFmpeg not found. Install FFmpeg Essentials or add FFmpeg to PATH.')
    return str(max(matches, key=lambda p: p.stat().st_mtime))


def probe(path):
    result = subprocess.run(
        [binary('ffprobe'), '-v', 'error', '-show_streams', '-show_format', '-of', 'json', str(path)],
        capture_output=True, creationflags=NO_WINDOW, timeout=30,
    )
    if result.returncode:
        raise RuntimeError(result.stderr.decode('utf-8', errors='replace'))
    return json.loads(result.stdout)


class Cancelled(Exception):
    pass


class Converter:
    def __init__(self, source, report, lang='ko'):
        self.source = Path(source).absolute()
        self.report = report
        self.cancelled = threading.Event()
        self.process = None
        self.text = TEXT[lang]

    def cancel(self):
        self.cancelled.set()
        if self.process is not None and self.process.poll() is None:
            self.process.terminate()

    def run(self):
        temporary = None
        try:
            metadata = probe(self.source)
            video = next((s for s in metadata['streams'] if s['codec_type'] == 'video'), None)
            if video is None:
                raise RuntimeError(self.text['no_video'])
            duration = float(video.get('duration') or metadata['format'].get('duration') or 0)
            audio = next((s for s in metadata['streams'] if s['codec_type'] == 'audio'), None)
            self.report('status', f"{video['width']} × {video['height']} · {self.text['converting']}")
            if self.cancelled.is_set():
                raise Cancelled()
            fd, temp_name = tempfile.mkstemp(prefix='.video8bit-', suffix='.mp4', dir=self.source.parent)
            os.close(fd)
            temporary = Path(temp_name)
            command = [
                binary('ffmpeg'), '-hide_banner', '-loglevel', 'error', '-nostdin', '-y',
                '-i', str(self.source), '-map', '0:v:0', '-map', '0:a:0?', '-map_metadata', '0',
                '-vf', 'scale=iw:ih:flags=lanczos+accurate_rnd:sws_dither=ed,format=yuv420p,pad=ceil(iw/2)*2:ceil(ih/2)*2',
                '-c:v', 'libx264', '-preset', 'medium', '-crf', '16', '-profile:v', 'high',
                '-pix_fmt', 'yuv420p', '-fps_mode', 'passthrough',
            ]
            if audio and audio['codec_name'] == 'aac':
                command += ['-c:a', 'copy']
            else:
                command += ['-c:a', 'aac', '-b:a', '192k']
            for key, option in [('color_range', '-color_range'), ('color_space', '-colorspace'),
                                ('color_transfer', '-color_trc'), ('color_primaries', '-color_primaries')]:
                if video.get(key) not in (None, 'unknown', 'unspecified', 'reserved'):
                    command += [option, video[key]]
            command += ['-movflags', '+faststart', '-progress', 'pipe:1', '-nostats', str(temporary)]
            with tempfile.TemporaryFile() as errors:
                self.process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=errors,
                                                creationflags=NO_WINDOW, text=True, encoding='utf-8')
                for line in self.process.stdout:
                    if self.cancelled.is_set():
                        self.cancel()
                        break
                    if line.startswith('out_time_us=') and duration:
                        value = line.strip().split('=', 1)[1]
                        if value.isdigit():
                            self.report('progress', min(99, int(value) / 1000000 / duration * 100))
                code = self.process.wait()
                if self.cancelled.is_set():
                    raise Cancelled()
                if code:
                    errors.seek(0)
                    raise RuntimeError(errors.read().decode('utf-8', errors='replace')[-4000:])
            self.report('status', self.text['verifying'])
            output_info = probe(temporary)
            stream = next(s for s in output_info['streams'] if s['codec_type'] == 'video')
            if stream['codec_name'] != 'h264' or stream['pix_fmt'] != 'yuv420p':
                raise RuntimeError(self.text['invalid'])
            if self.cancelled.is_set():
                raise Cancelled()
            number = 0
            while True:
                suffix = '' if number == 0 else f'_{number:02d}'
                destination = self.source.with_name(f'{self.source.stem}_8bit{suffix}.mp4')
                try:
                    temporary.rename(destination)
                    break
                except FileExistsError:
                    number += 1
            temporary = None
            self.report('done', str(destination))
            return destination
        finally:
            if self.process is not None and self.process.poll() is None:
                self.process.terminate()
                self.process.wait()
            if temporary is not None:
                temporary.unlink(missing_ok=True)


def show_window(source, lang='ko'):
    text = TEXT[lang]
    root = tk.Tk()
    root.title(text['title'])
    root.geometry('560x220')
    root.resizable(False, False)
    root.option_add('*Font', ('Malgun Gothic' if lang == 'ko' else 'Segoe UI', 10))
    frame = ttk.Frame(root, padding=20)
    frame.pack(fill='both', expand=True)
    ttk.Label(frame, text=Path(source).name, wraplength=510).pack(anchor='w')
    status = tk.StringVar(value=text['reading'])
    ttk.Label(frame, textvariable=status, wraplength=510).pack(anchor='w', pady=(12, 8))
    progress = ttk.Progressbar(frame, maximum=100)
    progress.pack(fill='x')
    buttons = ttk.Frame(frame)
    buttons.pack(fill='x', pady=14)
    events = queue.Queue()
    converter = Converter(source, lambda kind, value: events.put((kind, value)), lang)
    finished = False

    def close():
        if finished:
            root.destroy()
        else:
            converter.cancel()
            status.set(text['cancelling'])
            button.config(state='disabled')

    button = ttk.Button(buttons, text=text['cancel'], command=close)
    button.pack(side='right')
    root.protocol('WM_DELETE_WINDOW', close)

    def worker():
        try:
            converter.run()
        except Cancelled:
            events.put(('cancelled', None))
        except Exception as error:
            (APP_DIR / 'last_error.log').write_text(str(error), encoding='utf-8')
            events.put(('error', str(error)))

    def poll():
        nonlocal finished
        while not events.empty():
            kind, value = events.get_nowait()
            if kind == 'progress':
                progress['value'] = value
            elif kind == 'status':
                status.set(value)
            elif kind == 'done':
                finished = True
                progress['value'] = 100
                status.set(text['done'] + Path(value).name)
                button.config(text=text['close'], state='normal')
                ttk.Button(buttons, text=text['folder'], command=lambda p=value: os.startfile(str(Path(p).parent))).pack(side='left')
            elif kind == 'cancelled':
                root.destroy()
                return
            elif kind == 'error':
                finished = True
                status.set(text['error'] + value[:180])
                button.config(text=text['close'], state='normal')
        if not finished:
            root.after(150, poll)

    threading.Thread(target=worker, daemon=True).start()
    root.after(100, poll)
    root.mainloop()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('source')
    parser.add_argument('--headless', action='store_true')
    parser.add_argument('--lang', choices=['ko', 'en'], default='ko')
    args = parser.parse_args()
    if args.headless:
        print(Converter(args.source, lambda k, v: print(k, v) if k != 'progress' else None, args.lang).run())
    else:
        show_window(args.source, args.lang)
