# DC Image Collector

디시인사이드 갤러리(개념글/일반 탭)에서 기간을 정해 게시글 이미지를 수집하고, 다운로드 기록을 남기는 파이썬 프로그램입니다. 스샷도 가능합니다. 이걸로 만화나 짤 등을 모조리 긁어보세여

## 파일 구성

| 파일 | 설명 |
| --- | --- |
| `dc_collector.py` | 프로그램 본체 |
| `test_dc_collector.py` | 테스트 코드 |
| `1_install.bat` | 필요한 패키지 설치 (처음 한 번) |
| `2_run.bat` | 실행 |
| `사용법.txt` | 자세한 사용 설명서 |

## 설치

Python 3이 필요합니다.

```bash
pip install -r requirements.txt
python -m playwright install chromium   # 스크린샷 기능을 쓸 때만
```

Windows에서는 `1_install.bat`을 더블클릭해도 됩니다.

## 실행

```bash
python dc_collector.py
```

또는 `2_run.bat`을 더블클릭하세요. 실행하면 갤러리 주소, 탭, 기간, 저장 폴더 등을 차례로 묻습니다. 자세한 내용은 `사용법.txt`를 참고하세요.

`dc_settings.json`(마지막 설정)과 `목록캐시/` 폴더는 실행 중 자동으로 만들어지며 저장소에는 올리지 않습니다.
