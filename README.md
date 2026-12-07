# Video Convert Context Menu

Windows 우클릭으로 영상을 **ProRes 422 HQ 10비트 MOV** 또는 **PNG 16비트 RGB 시퀀스**로 변환합니다. 한국어·영어 UI, 여러 파일 대기열, 진행률, 취소를 지원합니다.

기존 8비트 전용 도구를 대체합니다. 현재 버전에는 8비트 변환 기능이 없습니다. 저장소 이름은 현재 기능에 맞춰 `video-convert-context-menu`로 변경했습니다.

## 설치

Windows 10/11, Python 3.10 이상(Tkinter 포함), FFmpeg/FFprobe가 필요합니다. 관리자 권한은 필요하지 않습니다.

```powershell
winget install --id Gyan.FFmpeg.Essentials --exact --scope user
python install.py --lang ko
```

FFmpeg를 설치한 뒤 터미널을 다시 열어주세요. PATH에서 찾지 못하면 사용자 WinGet 설치 폴더도 검색합니다. 설치 프로그램은 실행 중인 Python의 `pythonw.exe`를 자동으로 찾고 사용자별 앱 폴더에 도구를 설치합니다. 개인 경로를 코드에 입력할 필요가 없습니다.

## 사용

영상 우클릭 → **추가 옵션 표시** → 변환 메뉴를 선택합니다.

| 메뉴 | 출력 위치 | 설정 |
|---|---|---|
| ProRes HQ 10비트 MOV로 변환 | 원본 옆 `ProRes_422_HQ/` | ProRes 422 HQ, 10비트 YUV 4:2:2 |
| PNG 16비트 시퀀스로 변환 | 원본 옆 `PNG_16bit/<영상이름>_PNG16/` | RGB 16비트, `frame.000001.png`부터 시작 |

- 원본은 변경하지 않으며, 같은 출력 이름이 있으면 번호를 붙입니다.
- 여러 영상을 선택하면 같은 형식의 변환 창에서 순서대로 처리합니다. 서로 다른 형식은 별도 창으로 열리며 인코딩은 순차 처리합니다.
- PNG 결과 폴더에는 PNG만 저장합니다. JSON·DB·설정 파일을 만들지 않습니다. Windows 탐색기가 자체 생성하는 `Thumbs.db`는 도구가 만드는 파일이 아닙니다.
- PNG 시퀀스에는 FPS·오디오가 저장되지 않습니다. Nuke 프로젝트 FPS를 원본과 맞추세요. 24fps 영상이면 24fps로 설정합니다.
- ProRes는 첫 오디오 트랙을 PCM 24비트로 저장합니다. PNG에는 오디오가 없습니다.
- 내부 대기열·오류 로그는 설치 위치의 `state/` 아래에만 저장합니다.
- 새 설치는 이전 버전의 8비트·ProRes·PNG 메뉴를 비활성화해서 중복 표시를 막습니다.

## 화질과 색 관리

**ProRes HQ는 손실 압축입니다.** 합성 작업과 파일 크기 사이의 절충안이며 원본과 픽셀 단위로 같지는 않습니다. 프레임 타이밍과 해상도를 유지하되, 홀수 너비는 4:2:2 인코딩을 위해 오른쪽에 1px 패딩합니다.

**PNG는 저장 단계에서 무손실 압축**을 사용하지만 YUV→RGB 변환이 들어가므로 원본 YUV 픽셀과 동일하다는 뜻은 아닙니다. 16비트로 저장해 10비트 원본을 8비트로 줄이지 않습니다. 전달함수는 유지하며 선형화나 HDR→SDR 톤매핑은 하지 않습니다. Rec.709 입력은 Nuke에서도 해당 입력 색공간으로 해석해야 합니다. 알파·추가 영상 트랙은 보존 대상이 아닙니다.

일반 Nuke도 ProRes 10·12비트를 지원합니다. HEVC 읽기 실패를 곧바로 비트 깊이 제한으로 해석하면 안 됩니다. 프로그램 버전·리더·코덱에 따라 지원 여부가 달라집니다.

## 제거

```powershell
python install.py --uninstall
```

현재 도구의 우클릭 메뉴만 제거합니다. 변환 결과·앱 파일은 지우지 않으며 이전 버전 메뉴도 다시 활성화하지 않습니다.

## 명령줄

```powershell
python convert_video.py --format prores --headless "input.mp4"
python convert_video.py --format png --headless "input.mp4"
```

`--headless`를 빼면 진행률 창이 열립니다. 설치 및 변환 명령 모두 `--lang en`을 지원합니다.

## 개발 검증

```powershell
python -m unittest discover -s tests -v
```

FFmpeg/FFprobe가 있는 Windows에서 실행합니다. 임시 10비트 영상을 생성해 두 출력 형식, 프레임 수, 중복 이름 처리, PNG 부가 파일 미생성을 검증합니다. 실제 사용자 영상은 테스트·저장소에 포함하지 않습니다.

---

## English

Convert videos from Windows Explorer to **ProRes 422 HQ 10-bit MOV** or **16-bit RGB PNG sequences**. Includes Korean/English UI, batch queues, progress and cancellation. The old 8-bit converter has been removed; the repository is now named `video-convert-context-menu`.

Requires Windows 10/11, Python 3.10+ with Tkinter, and FFmpeg/FFprobe. Install FFmpeg using the command above, reopen your terminal, then run `python install.py --lang en`. Installation is per-user and discovers Python automatically. Existing legacy menus are disabled to avoid duplicates.

Right-click a video → Show more options → select a conversion. Outputs go into `ProRes_422_HQ/` or `PNG_16bit/<source>_PNG16/` beside the input. Existing outputs are never overwritten. PNG folders contain only numbered PNGs; FPS must be set separately in your compositor. Audio is retained as 24-bit PCM for ProRes only. Internal queue files and logs stay under the application's `state/` directory.

ProRes HQ is lossy. PNG compression is lossless, but YUV-to-RGB conversion means it is not a byte-identical copy of the source video. Neither conversion increases source detail. There is no linearization or HDR tone mapping; interpret the input transfer function correctly in your compositor. Odd ProRes widths are padded by one pixel. Alpha and extra video tracks are not preserved.

Run `python install.py --uninstall` to remove the current menus. Output files are left intact. No videos, generated frames, credentials, or machine-specific paths are distributed in this repository.
