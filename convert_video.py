import argparse
import time
import uuid
import msvcrt
import ctypes
from contextlib import contextmanager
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
PRORES_TEXT = {
    'ko': {
        'waiting': '다른 파일 변환이 끝나기를 기다리는 중…',
        'title': 'ProRes HQ 10비트 MOV로 변환', 'no_video': '영상 트랙이 없는 파일입니다.',
        'converting': 'ProRes 422 HQ 10비트로 변환 중', 'verifying': 'ProRes 출력 확인 중…',
        'invalid': 'ProRes 출력 검증에 실패했습니다.', 'reading': '영상 정보를 확인하고 있습니다…',
        'cancelling': '변환을 취소하고 있습니다…', 'cancel': '취소', 'close': '닫기',
        'done': '완료: ', 'folder': '저장 폴더 열기', 'error': '변환 실패: ',
    },
    'en': {
        'waiting': 'Waiting for the current conversion to finish…',
        'title': 'Convert to ProRes 422 HQ MOV', 'no_video': 'The file has no video track.',
        'converting': 'Converting to ProRes 422 HQ 10-bit', 'verifying': 'Checking the ProRes output…',
        'invalid': 'ProRes output verification failed.', 'reading': 'Reading video information…',
        'cancelling': 'Cancelling conversion…', 'cancel': 'Cancel', 'close': 'Close',
        'done': 'Done: ', 'folder': 'Open output folder', 'error': 'Conversion failed: ',
    },
}
PNG_TEXT = {
    'ko': {
        'waiting': '다른 파일 변환이 끝나기를 기다리는 중…',
        'title': 'PNG 16비트 시퀀스로 변환', 'no_video': '영상 트랙이 없는 파일입니다.',
        'converting': 'PNG 16비트 시퀀스로 변환 중', 'verifying': 'PNG 출력 확인 중…',
        'invalid': 'PNG 출력 검증에 실패했습니다.', 'reading': '영상 정보를 확인하고 있습니다…',
        'cancelling': '변환을 취소하고 있습니다…', 'cancel': '취소', 'close': '닫기',
        'done': '완료: ', 'folder': '저장 폴더 열기', 'error': '변환 실패: ',
    },
    'en': {
        'waiting': 'Waiting for the current conversion to finish…',
        'title': 'Convert to 16-bit PNG sequence', 'no_video': 'The file has no video track.',
        'converting': 'Converting to 16-bit PNG sequence', 'verifying': 'Checking the PNG output…',
        'invalid': 'PNG output verification failed.', 'reading': 'Reading video information…',
        'cancelling': 'Cancelling conversion…', 'cancel': 'Cancel', 'close': 'Close',
        'done': 'Done: ', 'folder': 'Open output folder', 'error': 'Conversion failed: ',
    },
}
TEXT = PRORES_TEXT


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


@contextmanager
def conversion_slot(cancelled, report, text):
    # A Windows kernel mutex is shared by Explorer's separate Python launches.
    # Windows also releases ownership if a converter process crashes.
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
    kernel.CreateMutexW.restype = ctypes.c_void_p
    kernel.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    kernel.WaitForSingleObject.restype = ctypes.c_uint32
    kernel.ReleaseMutex.argtypes = [ctypes.c_void_p]
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = kernel.CreateMutexW(None, False, r'Local\VideoConvertTool.Conversion')
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    acquired = False
    try:
        report('status', text['waiting'])
        while not cancelled.is_set():
            result = kernel.WaitForSingleObject(handle, 100)
            if result in (0, 0x80):  # acquired, or previous owner exited
                acquired = True
                break
            if result != 0x102:  # timeout
                raise ctypes.WinError(ctypes.get_last_error())
        if cancelled.is_set():
            raise Cancelled()
        report('status', text['reading'])
        yield
    finally:
        if acquired:
            kernel.ReleaseMutex(handle)
        kernel.CloseHandle(handle)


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
        with conversion_slot(self.cancelled, self.report, self.text):
            return self._run()

    def _run(self):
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
            output_dir = self.source.parent / 'ProRes_422_HQ'
            output_dir.mkdir(exist_ok=True)
            fd, temp_name = tempfile.mkstemp(prefix='.prores-', suffix='.mov', dir=output_dir)
            os.close(fd)
            temporary = Path(temp_name)
            command = [
                binary('ffmpeg'), '-hide_banner', '-loglevel', 'error', '-nostdin', '-y',
                '-i', str(self.source), '-map', '0:v:0', '-map', '0:a:0?', '-map_metadata', '0',
                '-vf', 'pad=ceil(iw/2)*2:ih,format=yuv422p10le',
                '-c:v', 'prores_ks', '-profile:v', '3', '-vendor', 'apl0',
                '-pix_fmt', 'yuv422p10le', '-fps_mode', 'passthrough',
            ]
            command += ['-c:a', 'pcm_s24le']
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
            if stream['codec_name'] != 'prores' or stream['pix_fmt'] != 'yuv422p10le' or stream.get('profile') != 'HQ':
                raise RuntimeError(self.text['invalid'])
            if self.cancelled.is_set():
                raise Cancelled()
            number = 0
            while True:
                suffix = '' if number == 0 else f'_{number:02d}'
                destination = output_dir / f'{self.source.stem}_ProResHQ{suffix}.mov'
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
            if self.process is not None and self.process.stdout is not None:
                self.process.stdout.close()
            if temporary is not None:
                temporary.unlink(missing_ok=True)


class PNGConverter(Converter):
    def _run(self):
        temporary = None
        try:
            metadata = probe(self.source)
            video = next((s for s in metadata['streams'] if s['codec_type'] == 'video'), None)
            if video is None:
                raise RuntimeError(self.text['no_video'])
            duration = float(video.get('duration') or metadata['format'].get('duration') or 0)
            output_dir = self.source.parent / 'PNG_16bit'
            output_dir.mkdir(exist_ok=True)
            temporary = Path(tempfile.mkdtemp(prefix='.png16-', dir=output_dir))
            self.report('status', f"{video['width']} × {video['height']} · {self.text['converting']}")
            command = [binary('ffmpeg'), '-hide_banner', '-loglevel', 'error', '-nostdin', '-n',
                       '-i', str(self.source), '-map', '0:v:0', '-an', '-sn', '-dn',
                       '-vf', 'scale=iw:ih:flags=lanczos+accurate_rnd,format=rgb48be',
                       '-c:v', 'png', '-pix_fmt', 'rgb48be', '-fps_mode', 'passthrough',
                       '-start_number', '1', '-progress', 'pipe:1', '-nostats',
                       str(temporary / 'frame.%06d.png')]
            if self.cancelled.is_set():
                raise Cancelled()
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
            frames = sorted(temporary.glob('frame.*.png'))
            if not frames:
                raise RuntimeError(self.text['invalid'])
            expected = int(video.get('nb_frames') or 0)
            if expected and expected != len(frames):
                raise RuntimeError(f'Frame count mismatch: {expected} -> {len(frames)}')
            for index, frame in enumerate(frames, 1):
                if self.cancelled.is_set():
                    raise Cancelled()
                with frame.open('rb') as handle:
                    header = handle.read(29)
                if (frame.name != f'frame.{index:06d}.png' or len(header) < 29 or
                    header[:8] != b'\x89PNG\r\n\x1a\n' or header[24] != 16 or header[25] != 2 or
                    int.from_bytes(header[16:20], 'big') != video['width'] or
                    int.from_bytes(header[20:24], 'big') != video['height']):
                    raise RuntimeError(self.text['invalid'])
            number = 0
            while True:
                suffix = '' if number == 0 else f'_{number:02d}'
                destination = output_dir / f'{self.source.stem}_PNG16{suffix}'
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
            if self.process is not None and self.process.stdout is not None:
                self.process.stdout.close()
            if temporary is not None:
                shutil.rmtree(temporary)

PROFILES = {
    'prores': (Converter, PRORES_TEXT),
    'png': (PNGConverter, PNG_TEXT),
}
OUTPUT_IS_DIRECTORY = False


def configure(profile):
    global Converter, TEXT, APP_DIR, OUTPUT_IS_DIRECTORY
    Converter, TEXT = PROFILES[profile]
    APP_DIR = Path(os.environ['LOCALAPPDATA']) / 'VideoConvertTool' / 'state' / profile
    APP_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_IS_DIRECTORY = profile == 'png'



class BatchInbox:
    """Persistent jobs plus a process lock: Explorer launches share one window."""
    def __init__(self, directory=None):
        self.directory = Path(directory or APP_DIR / 'queue')
        self.directory.mkdir(exist_ok=True, parents=True)
        self.lock = None

    def submit(self, sources):
        jobs = []
        for source in sources:
            job = self.directory / f'{time.time_ns():020d}-{uuid.uuid4().hex}.json'
            temporary = job.with_suffix('.tmp')
            temporary.write_text(json.dumps(str(Path(source).absolute())), encoding='utf-8')
            temporary.replace(job)
            jobs.append(job)
        return jobs

    def acquire(self):
        lock = (self.directory / 'window.lock').open('a+b')
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            lock.close()
            return False
        self.lock = lock
        return True

    def release(self):
        if self.lock:
            self.lock.seek(0)
            msvcrt.locking(self.lock.fileno(), msvcrt.LK_UNLCK, 1)
            self.lock.close()
            self.lock = None

    def receive(self, seen):
        jobs = []
        for job in sorted(self.directory.glob('*.json')):
            if job.name in seen:
                continue
            source = json.loads(job.read_text(encoding='utf-8'))
            seen.add(job.name)
            job.with_suffix('.accepted').touch()
            jobs.append((job, source))
        return jobs

    @staticmethod
    def finish(job):
        job.unlink(missing_ok=True)
        job.with_suffix('.accepted').unlink(missing_ok=True)


def show_batch_window(inbox, lang='ko'):
    text = TEXT[lang]
    ko = lang == 'ko'
    root = tk.Tk()
    root.title(text['title'])
    root.geometry('760x480')
    root.minsize(620, 360)
    root.option_add('*Font', ('Malgun Gothic' if ko else 'Segoe UI', 10))
    frame = ttk.Frame(root, padding=18)
    frame.pack(fill='both', expand=True)
    summary = tk.StringVar(value='파일을 모으고 있습니다…' if ko else 'Collecting files…')
    ttk.Label(frame, textvariable=summary).pack(anchor='w')
    current = tk.StringVar()
    ttk.Label(frame, textvariable=current, wraplength=700).pack(anchor='w', pady=(8, 4))
    status = tk.StringVar(value=text['reading'])
    ttk.Label(frame, textvariable=status, wraplength=700).pack(anchor='w')
    progress = ttk.Progressbar(frame, maximum=100)
    progress.pack(fill='x', pady=10)
    table = ttk.Treeview(frame, columns=('file', 'state'), show='headings', height=10)
    table.heading('file', text='파일' if ko else 'File')
    table.heading('state', text='상태' if ko else 'Status')
    table.column('file', width=500)
    table.column('state', width=130, stretch=False)
    table.pack(fill='both', expand=True)
    buttons = ttk.Frame(frame)
    buttons.pack(fill='x', pady=(12, 0))
    events = queue.Queue()
    pending = []
    seen = set()
    active = None
    completed = failed = 0
    cancelling = False
    last_added = time.monotonic()
    output_folder = None
    folder_button = ttk.Button(buttons, text=text['folder'], state='disabled',
                               command=lambda: os.startfile(str(output_folder)))
    folder_button.pack(side='left')

    def label(row, value):
        table.set(row, 'state', value)

    def add_jobs():
        nonlocal last_added
        jobs = inbox.receive(seen)
        for job, source in jobs:
            row = table.insert('', 'end', values=(Path(source).name, '대기' if ko else 'Waiting'))
            pending.append((job, source, row))
        if jobs:
            last_added = time.monotonic()
            button.config(text='전체 취소' if ko else 'Cancel all')

    def close():
        nonlocal cancelling
        add_jobs()
        if active is None and not pending:
            root.destroy()
            return
        cancelling = True
        for job, source, row in pending:
            inbox.finish(job)
            label(row, '취소' if ko else 'Cancelled')
        pending.clear()
        if active:
            active[3].cancel()
        else:
            root.destroy()
            return
        status.set(text['cancelling'])
        button.config(state='disabled')

    button = ttk.Button(buttons, text='전체 취소' if ko else 'Cancel all', command=close)
    button.pack(side='right')
    root.protocol('WM_DELETE_WINDOW', close)

    def worker(converter):
        try:
            result = converter.run()
            events.put(('result', ('done', str(result))))
        except Cancelled:
            events.put(('result', ('cancelled', None)))
        except Exception as error:
            (APP_DIR / 'last_error.log').write_text(str(error), encoding='utf-8')
            events.put(('result', ('error', str(error))))

    def poll():
        nonlocal active, completed, failed, output_folder
        if not cancelling:
            add_jobs()
        while True:
            try:
                kind, value = events.get_nowait()
            except queue.Empty:
                break
            if kind == 'progress':
                progress['value'] = value
            elif kind == 'status':
                status.set(value)
            elif kind == 'result':
                job, source, row, converter = active
                result, detail = value
                inbox.finish(job)
                if result == 'done':
                    completed += 1
                    label(row, '완료' if ko else 'Done')
                    output_folder = Path(detail) if OUTPUT_IS_DIRECTORY else Path(detail).parent
                    folder_button.config(state='normal')
                    progress['value'] = 100
                elif result == 'error':
                    failed += 1
                    label(row, ('실패: ' if ko else 'Failed: ') + detail[:100])
                else:
                    label(row, '취소' if ko else 'Cancelled')
                active = None
                if cancelling:
                    root.destroy()
                    return
        if active is None and pending and time.monotonic() - last_added >= 0.7:
            job, source, row = pending.pop(0)
            converter = Converter(source, lambda k, v: events.put((k, v)), lang)
            active = (job, source, row, converter)
            label(row, '변환 중' if ko else 'Converting')
            table.see(row)
            current.set(Path(source).name)
            progress['value'] = 0
            threading.Thread(target=worker, args=(converter,), daemon=True).start()
        total = completed + failed + len(pending) + bool(active)
        summary.set((f'전체 {total}개 · 완료 {completed} · 실패 {failed} · 대기 {len(pending)}' if ko else
                     f'Total {total} · Done {completed} · Failed {failed} · Waiting {len(pending)}'))
        if active is None and not pending:
            current.set('모든 작업이 끝났습니다.' if ko else 'All jobs finished.')
            status.set('파일을 추가로 선택하면 이 창에서 이어서 변환합니다.' if ko else
                       'Additional selections will be converted in this window.')
            button.config(text=text['close'])
        root.after(100, poll)

    root.after(100, poll)
    try:
        root.mainloop()
    finally:
        # The lock stays held until the UI is gone. Unaccepted launchers retry
        # ownership, so submissions arriving during window closure are not lost.
        if active:
            active[3].cancel()


def launch_batch(sources, lang='ko'):
    inbox = BatchInbox()
    jobs = inbox.submit(sources)
    while True:
        if all(not job.exists() or job.with_suffix('.accepted').exists() for job in jobs):
            return
        if inbox.acquire():
            try:
                show_batch_window(inbox, lang)
            finally:
                inbox.release()
            return
        if all(not job.exists() or job.with_suffix('.accepted').exists() for job in jobs):
            return
        time.sleep(0.1)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('source', nargs='+')
    parser.add_argument('--format', choices=list(PROFILES), default='prores')
    parser.add_argument('--headless', action='store_true')
    parser.add_argument('--lang', choices=['ko', 'en'], default='ko')
    args = parser.parse_args()
    configure(args.format)
    if args.headless:
        for source in args.source:
            print(Converter(source, lambda k, v: print(k, v) if k != 'progress' else None, args.lang).run())
    else:
        launch_batch(args.source, args.lang)
