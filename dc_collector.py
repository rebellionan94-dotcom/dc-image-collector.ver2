# -*- coding: utf-8 -*-
"""
디시인사이드 갤러리 이미지 수집기
----------------------------------
실행:  python dc_collector.py
실행하면 갤러리 주소 / 탭 / 기간 / 저장 방식 / 저장 위치를 차례로 물어봅니다.
(엔터만 치면 [ ] 안의 기본값이 사용됩니다)

중간에 멈춰도(Ctrl+C, 오류, 전원 꺼짐 등) 같은 설정으로 다시 실행하면
이미 받은 파일은 건너뛰고 이어서 받습니다.
"""

import calendar
import csv
import json
import os
import random
import re
import shutil
import sys
import time
import traceback
import unicodedata
from datetime import datetime, date, timedelta
from pathlib import Path
from typing import NamedTuple, Optional
from urllib.parse import urlparse, parse_qs, unquote

try:
    import requests
    from bs4 import BeautifulSoup
except ImportError:      # 안내·종료는 main()에서 (임포트만으로 input()/종료가 일어나지 않게)
    requests = None
    BeautifulSoup = None

# ============================================================
#  기본 설정 (실행 중 질문에서 엔터만 치면 이 값이 사용됨)
# ============================================================
DEFAULT_SAVE_DIR = str(Path.home() / "Downloads" / "dc")

REQUEST_DELAY = (1.0, 2.0)      # 요청 사이 대기 시간(초) 범위 — IP 차단 방지
LIST_DELAY = (0.4, 0.9)         # 개념글 '목록 페이지'를 넘길 때만 쓰는 짧은 대기 (글·이미지는 위 값 그대로)
LIST_NUM = 100                  # 목록 한 페이지당 글 수 (30 / 50 / 100)
# 개념글 목록을 한 번 읽으면 프로그램 폴더의 '목록캐시'에 저장해 두고 다음 실행 때 다시 읽지 않음
# (False 로 바꾸거나 '목록캐시' 폴더를 지우면 처음부터 다시 읽음)
USE_LIST_CACHE = True
MAX_RETRY = 3                   # 요청 실패 시 재시도 횟수
TIMEOUT = 30                    # 요청 타임아웃(초)
TITLE_MAX_LEN = 50              # 폴더명에 넣을 제목 최대 길이
RETRY_WAIT_HTTP = 10            # 서버가 429/5xx 로 답했을 때 쉬는 시간(초) × 시도 횟수
RETRY_WAIT_ERROR = 5            # 연결 오류 뒤 쉬는 시간(초) × 시도 횟수
DOWNLOAD_RETRY = 3              # 이미지를 받는 도중 끊겼을 때 처음부터 다시 받는 횟수
GALLERY_NAME_MAX_LEN = 30       # 파일명에 넣을 갤러리 이름 최대 길이
FILE_STEM_MAX_LEN = 180         # 파일 이름(확장자 제외) 최대 길이
FOLDER_NAME_MAX_LEN = 150       # 하위 폴더 이름 최대 길이
FILL_BATCH = 30                 # 기록 보충을 이만큼 모아서 한 번에 파일에 반영
BACKFILL_SEC_PER_POST = 1.7     # 기록 보충 예상 시간 계산용: 글 하나당 걸리는 시간(초)

# 목록 아이콘이 '텍스트 글'이면 글 본문을 열지 않고 "이미지 없음"으로 판단 (요청 수 절약)
TRUST_LIST_ICON = True
# 디시콘(이모티콘)도 저장할지
INCLUDE_DCCON = False
# 움짤이 동영상(mp4 등)으로 변환된 경우에도 저장할지
INCLUDE_VIDEO = False
# True면 저장위치\갤러리ID\ 아래에 저장 (여러 갤러리를 같은 폴더에 받을 때 추천)
GALLERY_SUBFOLDER = False

# 저장 형태
#   "flat"   : 저장 위치에 사진 파일만 바로 저장 (파일명에 날짜·글번호·제목 포함)  ← 기본
#   "folder" : 글마다 폴더를 만들어 저장 (날짜_글번호_제목\01.jpg)
SAVE_LAYOUT = "flat"
# 파일명 형식 ("flat"일 때 사용). 쓸 수 있는 항목:
#   {date}=2026-11-28  {time}=1530  {no}=글번호  {title}=제목  {idx}=사진순번(01,02..)  {gallery}=갤러리이름
#   예) "{date}_{title}_{idx}"   "{gallery}_{date}_{time}_{no}_{idx}"
#   ※ {idx}가 없으면 자동으로 끝에 붙습니다. 같은 날 같은 제목 글이 겹치지 않게 {no}도 넣는 걸 추천.
FILENAME_FORMAT = "{date}_{no}_{title}_{idx}"
# 다 받은 글 기록 파일 (이어받기용, 저장 위치에 생성됨)
DONE_FILE_NAME = ".dc_done.txt"
# 댓글 캡쳐 시 최대 몇 페이지까지 찍을지 (댓글 1페이지 ≈ 100개)
COMMENT_MAX_PAGES = 10
# 받은 파일 기록(로그) 파일 이름 — 저장 위치에 생성, 실행할 때마다 아래에 추가됨
LOG_FILE_NAME = "다운로드기록.csv"
# 실행할 때마다 '확인한 글 전체 목록 + 설정값 + 결과'를 남기는 폴더 (저장 위치 안에 생성)
RUN_LOG_DIR = "실행기록"
# 시리즈 글 목록 파일 (시리즈 항목 한 줄에 하나) — 저장 위치에 생성
SERIES_FILE_NAME = "시리즈목록.csv"

USER_AGENT = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36")

SETTINGS_FILE = Path(__file__).with_name("dc_settings.json")
LIST_CACHE_DIR = Path(__file__).with_name("목록캐시")
ERROR_LOG_FILE = Path(__file__).with_name("오류기록.txt")   # 예상 못 한 오류의 자세한 내용

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".jfif", ".avif", ".heic"}
VIDEO_EXTS = {".mp4", ".webm", ".mov"}
CONTENT_TYPE_EXT = {
    "image/jpeg": ".jpg", "image/jpg": ".jpg", "image/png": ".png", "image/gif": ".gif",
    "image/webp": ".webp", "image/bmp": ".bmp", "image/avif": ".avif", "image/heic": ".heic",
    "video/mp4": ".mp4", "video/webm": ".webm",
}
NOT_POST_SUBJECTS = {"공지", "설문", "AD", "이슈", "뉴스", "고정"}


def setup_console():
    """윈도우 콘솔에서 이모지 등 출력 불가 문자 때문에 죽지 않도록"""
    try:
        sys.stdout.reconfigure(errors="replace")
        sys.stderr.reconfigure(errors="replace")
    except Exception:
        pass


# ============================================================
#  공통 유틸
# ============================================================
def polite_sleep(delay=None):
    time.sleep(random.uniform(*(delay or REQUEST_DELAY)))


def sanitize_filename(text: str, max_len: int = TITLE_MAX_LEN) -> str:
    """윈도우 파일명에 못 쓰는 문자 제거"""
    text = re.sub(r'[\\/:*?"<>|]', "", text)
    text = re.sub(r"[\x00-\x1f\x7f]", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    text = text[:max_len].rstrip(" .")
    return text or "제목없음"


def fmt_elapsed(seconds: float) -> str:
    """3725 → '1시간 2분 5초'"""
    s = int(round(seconds))
    h, m, s = s // 3600, s % 3600 // 60, s % 60
    if h:
        return f"{h}시간 {m}분 {s}초"
    return f"{m}분 {s}초" if m else f"{s}초"


def pad(text: str, width: int) -> str:
    """한글(2칸)을 고려해 오른쪽을 공백으로 채움 — 터미널 줄맞춤용"""
    w = sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in text)
    return text + " " * max(0, width - w)


def ask(prompt: str, default: str = "") -> str:
    shown = f" [{default}]" if default else ""
    value = input(f"{prompt}{shown}: ")
    # 붙여넣은 주소에 섞여 오는 보이지 않는 문자(BOM·제로폭 공백 등) 제거
    value = re.sub(r"[\ufeff\u200b\u200c\u200d\u2060]", "", value).strip().strip('"').strip()
    return value or default


def ask_choice(prompt: str, options: list, default_index: int = 0) -> int:
    """options: 표시할 문자열 리스트, 반환: 선택한 인덱스"""
    print(prompt)
    for i, opt in enumerate(options, 1):
        print(f"   {i}) {opt}")
    while True:
        raw = ask("번호 선택", str(default_index + 1))
        if raw.isdigit() and 1 <= int(raw) <= len(options):
            return int(raw) - 1
        print("   목록에 있는 번호를 입력하세요.")


def ask_int(prompt: str, default: int = 0) -> int:
    """0 이상의 정수 입력"""
    while True:
        raw = ask(prompt, str(default))
        if raw.isdigit():
            return int(raw)
        print("   숫자로 입력하세요.")


def parse_keywords(raw: str) -> list:
    """'광고, AI ,홍보' → ['광고', 'AI', '홍보']  (쉼표 구분, 중복 제거)"""
    result = []
    for k in re.split(r"[,，、]", raw or ""):
        k = k.strip()
        if k and k.lower() not in [r.lower() for r in result]:
            result.append(k)
    return result


def match_keyword(text: str, keywords: list):
    """text에 포함된 제외 검색어를 반환 (없으면 None). 대소문자·띄어쓰기 무시."""
    if not keywords or not text:
        return None
    t = text.lower()
    t_nospace = re.sub(r"\s+", "", t)
    for k in keywords:
        kl = k.lower()
        if kl in t or re.sub(r"\s+", "", kl) in t_nospace:
            return k
    return None


def ask_date(prompt: str, default: str) -> date:
    while True:
        raw = ask(prompt, default)
        if raw in ("오늘", "today"):
            return date.today()
        if raw in ("어제", "yesterday"):
            return date.today() - timedelta(days=1)
        raw = raw.replace(".", "-").replace("/", "-")
        try:
            return datetime.strptime(raw, "%Y-%m-%d").date()
        except ValueError:
            m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", raw)
            y, mo = (int(m.group(1)), int(m.group(2))) if m else (0, 0)
            if 1 <= y <= 9999 and 1 <= mo <= 12:
                print(f"   {mo}월은 {calendar.monthrange(y, mo)[1]}일까지입니다. 다시 입력하세요.")
            else:
                print("   날짜 형식은 2026-11-01 처럼 입력하세요.")


# ---- CSV 공통 ----
CSV_READ_ERRORS = (OSError, UnicodeError, csv.Error)


def csv_safe(v) -> str:
    """엑셀이 수식으로 해석하지 않게 = + - @ 로 시작하는 칸 앞에 ' 를 붙인다"""
    s = str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@") else s


def read_csv_rows(path: Path) -> list:
    """CSV 전체를 줄 목록으로 읽는다. 실패하면 CSV_READ_ERRORS 중 하나가 난다."""
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.reader(f))


def atomic_write_csv(path: Path, rows: list):
    """임시 파일에 다 쓴 뒤 바꿔치기 — 실패(엑셀로 열림 등)하면 원본은 그대로 두고 OSError"""
    tmp = path.with_name(path.name + ".tmp")
    try:
        with open(tmp, "w", encoding="utf-8-sig", newline="") as f:
            csv.writer(f).writerows(rows)
        os.replace(tmp, path)
    except OSError:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def append_csv_rows(path: Path, header: list, rows: list):
    """파일 끝에 줄을 덧붙인다 (새 파일이면 머리글부터)"""
    new_file = not path.exists()
    with open(path, "a", encoding="utf-8-sig" if new_file else "utf-8", newline="") as f:
        w = csv.writer(f)
        if new_file:
            w.writerow(header)
        for row in rows:
            w.writerow([csv_safe(c) for c in row])


# ============================================================
#  HTTP
# ============================================================
class Http:
    def __init__(self):
        self.s = requests.Session()
        self.s.headers.update({
            "User-Agent": USER_AGENT,
            "Accept-Language": "ko-KR,ko;q=0.9",
        })

    def get(self, url, referer=None, stream=False, delay=None):
        headers = {"Referer": referer} if referer else {}
        last_err = None
        for attempt in range(1, MAX_RETRY + 1):
            polite_sleep(delay)
            try:
                r = self.s.get(url, headers=headers, timeout=TIMEOUT, stream=stream)
                if r.status_code in (429, 500, 502, 503, 504):
                    last_err = f"HTTP {r.status_code}"
                    r.close()
                    if attempt < MAX_RETRY:      # 마지막 시도 뒤에는 쉬지 않고 바로 실패 처리
                        wait = RETRY_WAIT_HTTP * attempt
                        print(f"      서버 응답 {r.status_code} — {wait}초 쉬고 재시도({attempt}/{MAX_RETRY})")
                        time.sleep(wait)
                    continue
                return r
            except requests.RequestException as e:
                last_err = f"{type(e).__name__}: {e}"
                if attempt < MAX_RETRY:
                    time.sleep(RETRY_WAIT_ERROR * attempt)
        raise RuntimeError(f"요청 실패 ({last_err}) {url}")

    def get_html(self, url, referer=None, delay=None) -> BeautifulSoup:
        r = self.get(url, referer=referer, delay=delay)
        if r.status_code != 200:
            raise RuntimeError(f"HTTP {r.status_code}")
        r.encoding = "utf-8"
        return BeautifulSoup(r.text, "html.parser")


# ============================================================
#  갤러리 정보
# ============================================================
class Gallery:
    def __init__(self, url: str):
        u = urlparse(url.strip())
        if not _is_dc_url(url.strip()):
            raise ValueError("디시인사이드 주소가 아닙니다.")
        if u.netloc.startswith("m."):
            raise ValueError("모바일 주소(m.dcinside.com) 대신 PC 주소(gall.dcinside.com)를 넣어주세요.")
        qs = parse_qs(u.query)
        if "id" not in qs:
            raise ValueError("주소에 ?id=갤러리아이디 가 없습니다.")
        self.id = qs["id"][0]
        if not re.fullmatch(r"\w+", self.id):
            raise ValueError("갤러리 아이디에 쓸 수 없는 문자가 있습니다.")
        path = u.path
        if path.startswith("/mgallery/"):
            self.kind = "mgallery"
            self.base = "https://gall.dcinside.com/mgallery/board"
        elif path.startswith("/mini/"):
            self.kind = "mini"
            self.base = "https://gall.dcinside.com/mini/board"
        else:
            self.kind = "board"
            self.base = "https://gall.dcinside.com/board"
        # 주소에 이미 탭 정보가 있으면 기본 선택값으로 사용
        self.url_exception_mode = qs.get("exception_mode", [""])[0]
        self.url_search_head = qs.get("search_head", [""])[0]
        self.name = self.id

    def list_url(self, page: int, tab: dict) -> str:
        url = f"{self.base}/lists/?id={self.id}&page={page}&list_num={LIST_NUM}"
        if tab.get("exception_mode"):
            url += f"&exception_mode={tab['exception_mode']}"
        if tab.get("search_head") not in (None, "", "all"):
            url += f"&search_head={tab['search_head']}"
        return url

    def view_url(self, no: int) -> str:
        return f"{self.base}/view/?id={self.id}&no={no}"


def load_tabs(http: Http, gal: Gallery) -> list:
    """갤러리 첫 페이지에서 탭(개념글/말머리) 목록을 읽어온다"""
    soup = http.get_html(gal.list_url(1, {}))
    name_input = soup.find("input", id="gallery_name")
    if name_input and name_input.get("value"):
        gal.name = name_input["value"]
    if not soup.select("tr.ub-content"):
        raise RuntimeError("목록을 읽지 못했습니다. 주소가 맞는지, 성인인증/비공개 갤러리가 아닌지 확인하세요.")

    tabs = [{"label": "전체글", "exception_mode": "", "search_head": ""},
            {"label": "개념글", "exception_mode": "recommend", "search_head": ""}]

    seen = set()
    for a in soup.find_all("a"):
        m = re.search(r"listSearchHead\(\s*'?([\w]+)'?\s*\)", (a.get("onclick") or "") + (a.get("href") or ""))
        if not m:
            continue
        head = m.group(1)
        label = a.get_text(strip=True)
        if head == "all" or head in seen or not label:
            continue
        seen.add(head)
        tabs.append({"label": f"말머리: {label}", "head": label, "exception_mode": "", "search_head": head})
    return tabs


def head_labels(tabs: list) -> list:
    """탭 목록에서 말머리 이름만 뽑는다 (말머리 탭에만 'head' 가 있음)"""
    return [t["head"] for t in tabs if t.get("head")]


def norm_head(text: str) -> str:
    """말머리 비교용: 이모지·기호·공백을 뺀 글자만 ('📢공!지' → '공지')"""
    return re.sub(r"[\W_]+", "", text or "").lower()


def subject_text(td) -> str:
    """목록의 말머리 칸 글자. 긴 말머리는 칸에 잘린 글자 + 숨은 전체 이름이 같이 들어 있어 전체 이름만 쓴다"""
    if td is None:
        return ""
    full = td.select_one(".subject_inner")
    return (full or td).get_text(strip=True)


def pick_heads(raw: str, labels: list):
    """'3, 공지, 대회' 같은 입력을 실제 말머리 이름으로 바꾼다. 반환: (고른 말머리, 못 찾은 입력)"""
    picked, unknown = [], []
    for token in [t.strip() for t in raw.split(",") if t.strip()]:
        if token.isdigit() and 1 <= int(token) <= len(labels):
            found = [labels[int(token) - 1]]
        else:
            n = norm_head(token)
            found = [l for l in labels if n and norm_head(l) == n] or \
                    [l for l in labels if n and n in norm_head(l)]
        if not found:
            unknown.append(token)
        for l in found:
            if l not in picked:
                picked.append(l)
    return picked, unknown


# ============================================================
#  목록 / 본문 파싱
# ============================================================
def parse_list(soup: BeautifulSoup) -> list:
    posts = []
    for tr in soup.select("tr.ub-content"):
        data_type = tr.get("data-type", "") or ""
        if "notice" in data_type:
            continue
        num_td = tr.select_one("td.gall_num")
        subj_td = tr.select_one("td.gall_subject")
        if not num_td or not num_td.get_text(strip=True).isdigit():
            continue
        if subj_td and subj_td.get_text(strip=True) in NOT_POST_SUBJECTS:
            continue
        date_td = tr.select_one("td.gall_date")
        if not date_td or not date_td.get("title"):
            continue
        try:
            written = datetime.strptime(date_td["title"].strip(), "%Y-%m-%d %H:%M:%S")
        except ValueError:
            continue
        link = None
        for a in tr.select("td.gall_tit a"):
            if "reply_numbox" not in (a.get("class") or []) and "/view/" in (a.get("href") or ""):
                link = a
                break
        if link is None:
            continue
        title = link.get_text(" ", strip=True)
        rec_td = tr.select_one("td.gall_recommend")
        rec_txt = rec_td.get_text(strip=True) if rec_td else ""
        w_td = tr.select_one("td.gall_writer")
        author = ""
        if w_td is not None:
            nick = (w_td.get("data-nick") or w_td.get_text(" ", strip=True)).strip()
            ip, uid = (w_td.get("data-ip") or "").strip(), (w_td.get("data-uid") or "").strip()
            author = f"{nick}({ip})" if ip else (f"{nick}({uid})" if uid else nick)
        reply = tr.select_one(".reply_num")            # 댓글 수: "[85]" 또는 "[85/2]"
        reply_m = re.search(r"\d+", reply.get_text() if reply else "")
        posts.append({
            "comments": int(reply_m.group()) if reply_m else 0,
            "author": author,                                   # 작성자: 닉네임(IP 또는 아이디)
            "no": int(num_td.get_text(strip=True)),
            "date": written,
            "title": title,
            "type": data_type,
            "subject": subject_text(subj_td),                   # 말머리
            "recommend": int(rec_txt) if rec_txt.lstrip("-").isdigit() else 0,
        })
    return posts


def ext_from_name(name: str) -> str:
    ext = os.path.splitext(name or "")[1].lower()
    return ext if ext in IMAGE_EXTS | VIDEO_EXTS else ""


def extract_images(soup: BeautifulSoup) -> list:
    """본문 이미지 목록. 원본 첨부파일 링크(download.php)를 우선 사용,
    다운로드가 막힌 글은 본문 <img>로 대체.
    반환: [{"url":..., "ext_hint":...}, ...]"""
    allowed = IMAGE_EXTS | (VIDEO_EXTS if INCLUDE_VIDEO else set())
    result = []

    # 1) 원본 첨부파일
    for a in soup.select("ul.appending_file li a"):
        href = a.get("href", "")
        if not href.startswith("http"):
            continue
        fname = unquote(parse_qs(urlparse(href).query).get("f_no", [""])[0]) or a.get_text(strip=True)
        ext = ext_from_name(fname)
        if ext and ext not in allowed:
            continue
        result.append({"url": href, "ext_hint": ext})
    if result:
        return result

    # 2) 본문 이미지 (첨부 다운로드 금지 글 등)
    body = soup.select_one("div.write_div")
    if body is None:
        return result
    seen = set()
    for img in body.find_all(["img", "video"]):
        classes = img.get("class") or []
        if img.name == "video" and not INCLUDE_VIDEO:
            continue
        if not INCLUDE_DCCON and ("written_dccon" in classes or "dccon" in (img.get("src") or "")):
            continue
        src = img.get("data-original") or img.get("data-src") or img.get("src") or ""
        if not src.startswith("http") or "dcinside" not in src:
            continue
        if "dccon.php" in src and not INCLUDE_DCCON:
            continue
        if src in seen:
            continue
        seen.add(src)
        result.append({"url": src, "ext_hint": ""})
    return result


class SeriesEntry(NamedTuple):
    """시리즈 목록의 글 하나"""
    title: str
    url: str = ""
    series: str = ""      # 이 글이 들어 있던 시리즈 상자 이름 (한 글에 상자가 여러 개일 수 있음)


SERIES_BULLETS = "·•ㆍ‧・∙●▪"
_URL_RE = re.compile(r"https?://[^\s<>\"'()\[\]{}]+")


def _is_dc_url(url: str) -> bool:
    host = urlparse(url).netloc.lower().split(":")[0]
    return any(host == d or host.endswith("." + d) for d in ("dcinside.com", "dcinside.co.kr"))


def extract_extras(body) -> dict:
    """본문에서 외부 링크(X·픽시브·아카라이브 등, 디시 주소 제외)와 시리즈 목록을 뽑는다.
    반환: {"links": [주소...], "series": [SeriesEntry...], "series_name": 첫 시리즈 이름}"""
    body = BeautifulSoup(str(body), "html.parser")   # 원본을 건드리지 않게 복사본 사용

    # 1) 시리즈 — 디시 '시리즈' 상자 (div.dc_series: [시리즈] 이름 + · 글 링크들)
    series, series_name = [], ""      # series: [SeriesEntry, ...]
    for box in body.select("div.dc_series"):
        head = box.find("div")
        name = clean_series_name(head.get_text(" ", strip=True) if head else "")
        series_name = series_name or name
        for a in box.find_all("a"):
            t = a.get_text(" ", strip=True).lstrip(SERIES_BULLETS + " ")
            href = (a.get("href") or "").strip()
            if t:
                series.append(SeriesEntry(t, href if href.startswith("http") else "", name))
        box.extract()   # 시리즈 링크는 외부 링크 목록에서 빼기 위해 제거

    # 1-2) 상자 없이 직접 쓴 경우: '시리즈' 글자가 있는 줄 아래의 · 로 시작하는 줄들
    if not series:
        tmp = BeautifulSoup(str(body), "html.parser")
        for br in tmp.find_all("br"):
            br.replace_with("\n")
        for blk in tmp.find_all(["p", "div", "li"]):
            blk.append("\n")
        lines = [ln.strip() for ln in tmp.get_text().splitlines()]
        for i, ln in enumerate(lines):
            if "시리즈" not in ln:
                continue
            got = []
            for nxt in lines[i + 1:]:
                if not nxt:
                    continue
                if nxt[0] not in SERIES_BULLETS:
                    break                 # · 로 시작하지 않는 줄이 나오면 목록 끝
                got.append(nxt)
            if got:
                series_name = clean_series_name(ln) if len(ln) <= 80 else ""
                series = [SeriesEntry(g.lstrip(SERIES_BULLETS + " ")) for g in got]
                break

    # 2) 외부 링크
    links = []

    def add(u):
        u = (u or "").strip().rstrip(".,;!?")
        if u.startswith("http") and not _is_dc_url(u) and u not in links:
            links.append(u)

    for a in body.find_all("a"):
        add(a.get("href"))
    for el in body.select("[data-x-url]"):
        add(el.get("data-x-url"))
    for s in body.find_all(string=True):          # 링크가 안 걸린 채 글자로만 적힌 주소
        if s.find_parent("a") is None:
            for u in _URL_RE.findall(str(s)):
                add(u)
    return {"links": links, "series": series, "series_name": series_name}


def clean_series_name(text: str) -> str:
    """'[시리즈] 선생전생' → '선생전생'"""
    return re.sub(r"^\s*\[?\s*시리즈\s*\]?\s*[:：\-]?\s*", "", text or "").strip()


def series_summary(ex: dict) -> str:
    """다운로드 기록의 시리즈 칸에 적을 짧은 요약. 예) '선생전생 (3개)'"""
    entries = ex.get("series") or []
    n = len(entries)
    if not n and not ex.get("series_name"):
        return ""
    names = []                      # 한 글에 시리즈 상자가 여러 개면 '첫 이름 외 N'
    for e in entries:
        if e.series and e.series not in names:
            names.append(e.series)
    first = ex.get("series_name") or (names[0] if names else "시리즈")
    more = f" 외 {len(names) - 1}" if len(names) > 1 else ""
    return f"{first}{more} ({n}개)"


def series_category(title: str) -> str:
    """시리즈 글 제목 앞의 말머리. '핫산) 제목' → '핫산', '제목.manhwa' → 'manhwa'"""
    m = re.match(r"^\s*([^()]{1,15}?)\s*\)", title)
    if m:
        return m.group(1).strip()
    m = re.search(r"\.([A-Za-z가-힣]{2,10})\s*$", title)
    return m.group(1) if m else ""


def link_post_no(url: str) -> str:
    """디시 글 링크에서 글번호. ...&no=123 또는 .../projectmx/123"""
    m = re.search(r"[?&]no=(\d+)", url or "") or re.search(r"/(\d+)/?(?:[?#].*)?$", url or "")
    return m.group(1) if m else ""


def parse_old_series_cell(cell: str):
    """예전 형식 시리즈 칸('[시리즈] 이름\\n· 제목  (링크)\\n...') → (이름, [SeriesEntry, ...])"""
    first, cur, entries = "", "", []
    for ln in (cell or "").splitlines():
        ln = ln.strip()
        if not ln:
            continue
        if ln[0] not in SERIES_BULLETS:          # 시리즈 이름 줄 (한 글에 여러 시리즈일 수 있음)
            cur = clean_series_name(ln)
            first = first or cur
            continue
        ln = ln.lstrip(SERIES_BULLETS + " ")
        m = re.match(r"^(.*?)\s*\((https?://[^\s)]*)\)\s*$", ln)
        entries.append(SeriesEntry(m.group(1).strip(), m.group(2), cur) if m else SeriesEntry(ln, "", cur))
    return first, entries


# ============================================================
#  저장
# ============================================================
class Store:
    """저장 위치/파일명 규칙 + 이어받기 기록 관리"""

    def __init__(self, root: Path, gallery_id: str, gallery_name: str, subfolder_min: int = 0):
        self.root = root
        self.subfolder_min = subfolder_min if SAVE_LAYOUT != "folder" else 0  # 0 = 사용 안 함
        self.gid = gallery_id
        self.gname = sanitize_filename(gallery_name, GALLERY_NAME_MAX_LEN)
        self.done_path = root / DONE_FILE_NAME
        self.done = set()
        if self.done_path.exists():
            self.done = set(self.done_path.read_text(encoding="utf-8").split())
        self._stems = {}   # 폴더 → 그 폴더에 이미 있는 파일 이름(확장자 제외) 집합
        self._post_dirs = None   # "folder" 방식: '날짜_글번호_' → 이미 있는 글 폴더 (처음 쓸 때 한 번만 훑음)
        fmt = FILENAME_FORMAT if "{idx}" in FILENAME_FORMAT else FILENAME_FORMAT + "_{idx}"
        self.fmt = fmt

    # ---- 이어받기 기록 ----
    def is_done(self, post, mode) -> bool:
        """mode 예: 'image', 'both', 'screenshot+c'(+c = 댓글까지 캡쳐함)"""
        base = f"{self.gid}/{post['no']}/"
        m, plus_c = mode.replace("+c", ""), "+c" in mode
        ok = {m + "+c", "both+c"} if plus_c else {m, "both", m + "+c", "both+c"}
        if {base + k for k in ok} & self.done:
            return True
        if SAVE_LAYOUT == "folder":   # 이전 버전(폴더 안 .done 표시) 호환
            return (self.post_dir(post) / ".done").exists()
        return False

    def mark_done(self, post, mode):
        key = f"{self.gid}/{post['no']}/{mode}"
        self.done.add(key)
        self.root.mkdir(parents=True, exist_ok=True)
        with open(self.done_path, "a", encoding="utf-8") as f:
            f.write(key + "\n")

    # ---- 저장 경로 ----
    def post_dir(self, post, n_images: int = 0) -> Path:
        if SAVE_LAYOUT != "folder":
            if self.subfolder_min and n_images >= self.subfolder_min:
                return self.root / self.folder_name(post)   # 사진 많은 글 → 하위 폴더
            return self.root
        prefix = f"{post['date']:%Y-%m-%d}_{post['no']}_"
        if self._post_dirs is None:
            self._post_dirs = {}
            if self.root.exists():
                for p in self.root.iterdir():
                    m = re.match(r"\d{4}-\d{2}-\d{2}_\d+_", p.name)
                    if m and p.is_dir():
                        self._post_dirs.setdefault(m.group(), p)
        return self._post_dirs.get(prefix) or self.root / f"{prefix}{sanitize_filename(post['title'])}"

    def _render(self, post, idx: str) -> str:
        return self.fmt.format(
            date=f"{post['date']:%Y-%m-%d}", time=f"{post['date']:%H%M}",
            no=post["no"], title=sanitize_filename(post["title"]),
            idx=idx, gallery=self.gname)

    def stem(self, post, idx: str) -> str:
        """확장자를 뺀 파일 이름"""
        if SAVE_LAYOUT == "folder":
            return idx
        return sanitize_filename(self._render(post, idx), FILE_STEM_MAX_LEN)

    def folder_name(self, post) -> str:
        """하위 폴더 이름 = 사진 파일명에서 순번({idx})만 뺀 것
        예) 2026-11-28_2943808_제목_01.jpg → 폴더 2026-11-28_2943808_제목"""
        name = self._render(post, "\x00")
        name = re.sub(r"[_\-\s]*\x00[_\-\s]*", "_", name).strip("_- ")
        return sanitize_filename(name, FOLDER_NAME_MAX_LEN)

    # ---- 이미 받은 파일 확인 ----
    def _scan(self, folder: Path) -> set:
        if folder not in self._stems:
            stems = set()
            if folder.exists():
                for p in folder.iterdir():
                    if p.name.endswith((".part", ".part.png")):
                        continue
                    if p.is_file() and p.stat().st_size > 0:
                        stems.add(p.stem)
            self._stems[folder] = stems
        return self._stems[folder]

    def exists(self, folder: Path, stem: str) -> bool:
        return stem in self._scan(folder)

    def added(self, folder: Path, stem: str):
        self._scan(folder).add(stem)


class SeriesLog:
    """시리즈 글 목록 → 저장위치\\시리즈목록.csv  (시리즈 항목 한 줄에 하나, 글번호당 한 번만)"""
    HEADER = ["글번호", "작성자", "시리즈명", "분류", "제목", "링크", "링크 글번호"]

    def __init__(self, root: Path):
        self.path = root / SERIES_FILE_NAME
        self.pending = []
        self.seen = None
        self.warned = False

    def _load(self):
        self.seen = set()
        try:
            for r in read_csv_rows(self.path)[1:]:
                if r:
                    self.seen.add(r[0].strip())
        except CSV_READ_ERRORS:
            pass

    def add(self, no, author: str, name: str, entries: list):
        if self.seen is None:
            self._load()
        if str(no) in self.seen or not (entries or name):
            return
        self.seen.add(str(no))
        for e in (entries or [SeriesEntry("")]):
            self.pending.append([no, author, e.series or name, series_category(e.title),
                                 e.title, e.url, link_post_no(e.url)])
        self.flush()

    def add_post(self, post: dict):
        ex = post.get("extras") or {}
        self.add(post["no"], post.get("author", ""), ex.get("series_name", ""), ex.get("series") or [])

    def flush(self, path: Optional[Path] = None) -> bool:
        if not self.pending:
            return True
        path = path or self.path
        try:
            append_csv_rows(path, self.HEADER, self.pending)
            self.pending = []
            return True
        except PermissionError:
            if not self.warned:
                print(f"      (참고) {path.name} 이 엑셀 등에서 열려 있어 시리즈 기록을 잠시 보관합니다.")
                self.warned = True
            return False

    def close(self):
        if self.flush():
            return
        alt = self.path.with_name(f"{self.path.stem}_{datetime.now():%Y%m%d_%H%M%S}.csv")
        if self.flush(alt):
            print(f"\n{self.path.name} 이 열려 있어서 이번 시리즈 기록은 {alt.name} 에 저장했습니다.")


class DownloadLog:
    """받은 파일 기록 → 저장위치\\다운로드기록.csv (엑셀/메모장으로 열기)
    엑셀에서 파일을 열어둔 상태면 기록을 잠시 보관했다가 나중에 씀."""
    HEADER = ["저장일시", "종류", "파일명", "작성일시", "글번호", "제목", "작성자",
              "탭", "말머리", "추천", "댓글수", "글링크", "외부링크", "시리즈"]

    def __init__(self, root: Path, tab_label: str = ""):
        self.path = root / LOG_FILE_NAME
        self.tab = tab_label
        self.pending = []
        self.warned = False
        self.checked_header = False
        self.extras_written = set()   # 외부링크·시리즈는 글마다 첫 줄에만 적음
        self.index = None             # 기록 보충용: 글번호 → 'blank'(예전 줄, 새 칸 비어 있음) / 'ok'
        self.fills = {}               # 기록 보충 대기: 글번호 → [댓글수, 외부링크, 시리즈]
        self.fill_warned = False
        self.series = SeriesLog(root)  # 시리즈 글 목록은 별도 파일에, 여기 시리즈 칸에는 요약만

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    # ---- 예전 형식(시리즈 칸에 목록 전체) → 새 구조로 변환 ----
    def convert_old_series(self):
        if not self.path.exists():
            return
        try:
            rows = read_csv_rows(self.path)
        except CSV_READ_ERRORS:
            return
        if not rows or "시리즈" not in rows[0] or "글번호" not in rows[0]:
            return
        h = rows[0]
        si, ni = h.index("시리즈"), h.index("글번호")
        ai = h.index("작성자") if "작성자" in h else None
        old = [r for r in rows[1:] if len(r) > si and r[si].strip()
               and ("\n" in r[si] or "(http" in r[si] or r[si].lstrip()[0] in SERIES_BULLETS)]
        if not old:
            return
        for r in old:
            name, entries = parse_old_series_cell(r[si])
            self.series.add(r[ni].strip(), r[ai] if ai is not None and len(r) > ai else "", name, entries)
            r[si] = csv_safe(series_summary({"series": entries, "series_name": name}))
        # 목록을 시리즈목록.csv 에 다 옮겨 적었을 때만 기록 파일을 고쳐 쓴다.
        # 백업은 고쳐 쓰기 직전에 만들고, 고쳐 쓰기에 실패하면 지운다 (실행할 때마다 백업이 쌓이지 않게)
        backup = self.path.with_name(f"{self.path.stem}_백업_{datetime.now():%Y%m%d_%H%M%S}.csv")
        converted = not self.series.pending
        if converted:
            try:
                shutil.copy2(self.path, backup)
                atomic_write_csv(self.path, rows)
            except OSError:
                converted = False
                try:
                    backup.unlink(missing_ok=True)
                except OSError:
                    pass
        if not converted:
            print(f"(참고) {self.path.name} 또는 {self.series.path.name} 이 열려 있어 시리즈 칸 변환을 못 했습니다. "
                  "엑셀을 닫고 다시 실행하면 변환됩니다.")
            return
        print(f"다운로드 기록의 시리즈 칸 {len(old)}개를 요약으로 바꾸고, 목록은 {self.series.path.name} 로 옮겼습니다.")
        print(f"   (원본 백업: {backup.name})")

    # ---- 이미 받은 글의 기록 보충 ----
    def _load_index(self):
        self.index = {}
        try:
            rows = read_csv_rows(self.path)
        except CSV_READ_ERRORS:
            return
        if not rows or "글번호" not in rows[0]:
            return
        ni = rows[0].index("글번호")
        ci = rows[0].index("댓글수") if "댓글수" in rows[0] else None
        for r in rows[1:]:
            if len(r) <= ni:
                continue
            no = r[ni].strip()
            if ci is None or len(r) <= ci or not r[ci].strip():
                self.index[no] = "blank"
            else:
                self.index.setdefault(no, "ok")

    def count_blank(self) -> int:
        """기록에 새 칸(댓글수·외부링크·시리즈)이 비어 있는 예전 글 수"""
        if self.index is None:
            self._load_index()
        return sum(1 for v in self.index.values() if v == "blank")

    def needs_backfill(self, no):
        """'fill' = 예전 줄의 빈칸을 채워야 함 / 'add' = 기록에 이 글이 아예 없음 / None = 필요 없음"""
        if self.index is None:
            self._load_index()
        st = self.index.get(str(no))
        if st == "blank":
            return "fill"
        if st == "ok" or no in self.extras_written:
            return None
        return "add"

    def backfill(self, post: dict, link: str, root: Path):
        kind = self.needs_backfill(post["no"])
        if not kind:
            return
        ex = post.get("extras") or {}
        if kind == "add":
            self.add("기록 보충", None, root, post, link)
        else:
            self.fills[str(post["no"])] = [str(post.get("comments", 0)),
                                           "\n".join(ex.get("links", [])),
                                           series_summary(ex)]
            self.series.add_post(post)
            if len(self.fills) >= FILL_BATCH:
                self.apply_fills()
        self.index[str(post["no"])] = "ok"

    def apply_fills(self) -> bool:
        """모아둔 보충 내용을 기록 파일의 예전 줄에 채워 넣음 (파일을 다시 씀)"""
        if not self.fills:
            return True
        reason = "엑셀 등에서 열려 있음"
        try:
            if self.flush():
                self._upgrade_old_file()
                rows = read_csv_rows(self.path)
                H = self.HEADER
                ni, ci, li, si = (H.index(k) for k in ("글번호", "댓글수", "외부링크", "시리즈"))
                for r in rows[1:]:
                    r += [""] * (len(H) - len(r))
                has_extra = {r[ni].strip() for r in rows[1:] if r[li] or r[si]}
                for r in rows[1:]:
                    no = r[ni].strip()
                    fill = self.fills.get(no)
                    if not fill:
                        continue
                    if not r[ci].strip():
                        r[ci] = fill[0]
                    if no not in has_extra:          # 외부링크·시리즈는 그 글의 첫 줄에만
                        r[li], r[si] = csv_safe(fill[1]), csv_safe(fill[2])
                        has_extra.add(no)
                atomic_write_csv(self.path, rows)
                self.fills = {}
                return True
        except PermissionError:
            pass
        except CSV_READ_ERRORS as e:
            reason = f"{type(e).__name__}: {e}"
        if not self.fill_warned:
            print(f"      (참고) {self.path.name} 을 고쳐 쓰지 못해({reason}) 기록 보충을 잠시 보관합니다.")
            self.fill_warned = True
        return False

    def _upgrade_old_file(self):
        """예전 버전(칸이 더 적음)으로 만든 기록 파일이면, 칸을 맞춰 다시 씀.
        예전 줄의 새 칸은 빈칸으로 둠."""
        if self.checked_header or not self.path.exists():
            self.checked_header = True
            return
        rows = read_csv_rows(self.path)
        if not rows or rows[0] == self.HEADER:
            self.checked_header = True
            return
        old_header = rows[0]
        new_rows = [self.HEADER]
        for r in rows[1:]:
            old = dict(zip(old_header, r))
            new_rows.append([old.get(h, "") for h in self.HEADER])
        try:
            atomic_write_csv(self.path, new_rows)   # 실패(엑셀로 열림 등)하면 원본 그대로 유지
        except OSError:
            raise PermissionError("기록 파일이 열려 있음") from None
        self.checked_header = True
        added = ", ".join(h for h in self.HEADER if h not in old_header)
        print(f"      (참고) {self.path.name} 에 새 칸({added})을 추가했습니다. (예전 기록은 빈칸)")

    def add(self, kind: str, file_path: Path, root: Path, post: dict, link: str):
        if file_path is None:
            name = "(이미 받은 파일)"
        else:
            try:
                name = str(file_path.relative_to(root))
            except ValueError:
                name = file_path.name
        first = post["no"] not in self.extras_written
        self.extras_written.add(post["no"])
        extras = post.get("extras") or {}
        if first:
            self.series.add_post(post)
        self.pending.append([
            f"{datetime.now():%Y-%m-%d %H:%M:%S}", kind, name,
            f"{post['date']:%Y-%m-%d %H:%M:%S}", post["no"], post["title"],
            post.get("author", ""), self.tab, post.get("subject", ""), post.get("recommend", 0),
            post.get("comments", 0), link,
            "\n".join(extras.get("links", [])) if first else "",     # 한 칸 안에 줄바꿈으로 구분
            series_summary(extras) if first else "",     # 목록 전체는 시리즈목록.csv 에
        ])
        self.flush()

    def flush(self, path: Optional[Path] = None) -> bool:
        if not self.pending:
            return True
        path = path or self.path
        try:
            if path == self.path:
                self._upgrade_old_file()
            append_csv_rows(path, self.HEADER, self.pending)
            self.pending = []
            return True
        except PermissionError:
            if not self.warned:
                print(f"      (참고) {path.name} 이 엑셀 등에서 열려 있어 기록을 잠시 보관합니다. "
                      "닫으면 이어서 기록됩니다.")
                self.warned = True
            return False

    def close(self):
        """끝날 때까지 못 쓴 기록은 별도 파일로 저장"""
        self.series.close()
        if self.fills and not self.apply_fills():
            print(f"\n{self.path.name} 이 열려 있어서 글 {len(self.fills)}개의 기록 보충을 쓰지 못했습니다. "
                  "파일을 닫고 다시 실행하면 그 글들만 다시 보충합니다.")
        if self.flush():
            return
        alt = self.path.with_name(f"{self.path.stem}_{datetime.now():%Y%m%d_%H%M%S}.csv")
        if self.flush(alt):
            print(f"\n{self.path.name} 이 열려 있어서 이번 기록은 {alt.name} 에 저장했습니다.")


class RunLog:
    """이번 실행에서 확인한 글 전체 목록 → 저장위치\\실행기록\\실행기록_날짜시간.csv
    맨 위: 설정값 / 가운데: 글마다 결과(저장·건너뜀·제외·실패) / 맨 아래: 결과 요약·소요 시간"""
    HEADER = ["순번", "글번호", "작성일시", "제목", "말머리", "작성자", "추천", "댓글수",
              "결과", "상세", "글링크"]

    def __init__(self, root: Path, started: datetime, settings: list):
        self.f = None
        folder = root / RUN_LOG_DIR
        self.path = folder / f"실행기록_{started:%Y%m%d_%H%M%S}.csv"
        try:
            folder.mkdir(parents=True, exist_ok=True)
            self.f = open(self.path, "w", encoding="utf-8-sig", newline="")
        except OSError as e:
            print(f"(참고) 실행기록 파일을 만들지 못했습니다: {e}")
            return
        self.w = csv.writer(self.f)
        self._row(["[설정]"])
        for k, v in settings:
            self._row([k, v])
        self._row([])
        self._row(["[확인한 글 목록]"])
        self._row(self.HEADER)

    def _row(self, cells):
        if self.f is None:
            return
        try:
            self.w.writerow([csv_safe(c) for c in cells])
            self.f.flush()           # 중간에 꺼져도 여기까지는 남도록
        except OSError:
            pass

    def post(self, idx: int, post: dict, link: str, result: str, detail: str):
        self._row([idx, post["no"], f"{post['date']:%Y-%m-%d %H:%M:%S}", post["title"],
                   post.get("subject", ""), post.get("author", ""), post.get("recommend", 0),
                   post.get("comments", 0), result, detail, link])

    def finish(self, summary: list, failures: list):
        self._row([])
        self._row(["[결과]"])
        for k, v in summary:
            self._row([k, v])
        if failures:
            self._row([])
            self._row(["[실패 목록]"])
            self._row(["글번호", "제목", "이유", "글링크"])
            for f in failures:
                self._row(f)

    def close(self):
        if self.f is not None:
            self.f.close()
            self.f = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def guess_ext(resp, hint: str) -> str:
    if hint:
        return ".jpg" if hint == ".jpeg" else hint
    cd = resp.headers.get("Content-Disposition", "")
    m = re.search(r"filename\*?=(?:UTF-8'')?\"?([^\";]+)", cd, re.I)
    if m:
        ext = ext_from_name(unquote(m.group(1)))
        if ext:
            return ".jpg" if ext == ".jpeg" else ext
    ctype = resp.headers.get("Content-Type", "").split(";")[0].strip().lower()
    return CONTENT_TYPE_EXT.get(ctype, ".jpg")


class IncompleteDownload(Exception):
    """받은 크기가 서버가 알려 준 크기(Content-Length)와 다름"""


def _download_once(http: Http, url: str, referer: str, folder: Path, stem: str, hint: str) -> Path:
    r = http.get(url, referer=referer, stream=True)
    try:
        if r.status_code != 200:
            raise RuntimeError(f"이미지 HTTP {r.status_code}")
        ctype = r.headers.get("Content-Type", "").lower()
        if "text/html" in ctype:
            raise RuntimeError("이미지 대신 웹페이지가 응답됨 (차단/삭제 가능성)")
        ext = guess_ext(r, hint)
        folder.mkdir(parents=True, exist_ok=True)
        final = folder / f"{stem}{ext}"
        tmp = folder / f"{stem}{ext}.part"
        with open(tmp, "wb") as f:
            for chunk in r.iter_content(65536):
                if chunk:
                    f.write(chunk)
        size = tmp.stat().st_size
        if size == 0:
            tmp.unlink()
            raise RuntimeError("빈 파일")
        # 압축 전송이면 Content-Length 가 압축된 크기라 비교할 수 없음
        expected = r.headers.get("Content-Length", "")
        if expected.isdigit() and not r.headers.get("Content-Encoding") and size != int(expected):
            tmp.unlink()
            raise IncompleteDownload(f"{expected}바이트 중 {size}바이트만 받음")
        os.replace(tmp, final)
        return final
    finally:
        r.close()


def download_image(http: Http, url: str, referer: str, folder: Path, stem: str, hint: str) -> Path:
    """이미지 하나 저장. 받는 도중 연결이 끊기거나 크기가 모자라면 DOWNLOAD_RETRY 번까지 처음부터 다시 받는다.
    (Http.get 의 재시도는 응답 헤더를 받을 때까지만 해당 — 본문을 받는 도중의 오류는 여기서 처리)"""
    last_err = None
    for attempt in range(1, DOWNLOAD_RETRY + 1):
        try:
            return _download_once(http, url, referer, folder, stem, hint)
        except (requests.RequestException, IncompleteDownload) as e:
            last_err = e
            if attempt < DOWNLOAD_RETRY:
                time.sleep(RETRY_WAIT_ERROR * attempt)
    raise RuntimeError(f"받는 도중 끊김 ({type(last_err).__name__}: {last_err})")


class Screenshotter:
    """Playwright(크롬)로 글 본문 영역 스크린샷"""

    def __init__(self):
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            raise SystemExit(
                "\n스크린샷 기능에는 playwright가 필요합니다. 아래 두 명령을 실행하세요:\n"
                "    python -m pip install playwright\n"
                "    python -m playwright install chromium\n")
        self._pw = sync_playwright().start()
        self._browser = None
        try:
            self._browser = self._pw.chromium.launch(headless=True)
            self._ctx = self._browser.new_context(
                user_agent=USER_AGENT, locale="ko-KR",
                viewport={"width": 1280, "height": 1000}, device_scale_factor=1)
            self.page = self._ctx.new_page()
        except Exception:
            self.close()         # 브라우저를 못 띄웠어도 playwright 프로세스는 정리
            raise

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def open(self, url: str):
        """글 페이지를 열고 광고 숨기기 + 이미지 로딩까지 기다림"""
        polite_sleep()
        page = self.page
        page.goto(url, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_selector("div.view_content_wrap", timeout=30000)
        # 광고/고정 배너/이미지 순서 안내 숨기기
        page.add_style_tag(content="""
            iframe, .banner_box, [id*='ad_'], [class*='dcads'], .stickyunit,
            .issue_wrap, #zzbang_div, .positionr .ad_box,
            #dcimg_num_tip, .imgwrap .num.img, .imgwrap .sp_btnimg,
            .tip_box2, #tip_nomem_nick { display:none !important; }
        """)
        self._settle()

    def _settle(self):
        # 지연 로딩 이미지를 위해 천천히 끝까지 스크롤
        self.page.evaluate("""async () => {
            const h = document.body.scrollHeight;
            for (let y = 0; y < h; y += 700) { window.scrollTo(0, y); await new Promise(r => setTimeout(r, 120)); }
            window.scrollTo(0, 0);
        }""")
        try:
            self.page.wait_for_load_state("networkidle", timeout=15000)
        except Exception:
            pass

    def _shoot(self, selector: str, out_path: Path):
        out_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = out_path.with_name(out_path.name + ".part.png")
        el = self.page.query_selector(selector)
        if el is None:
            raise RuntimeError(f"캡쳐할 영역을 찾지 못함 ({selector})")
        try:
            el.screenshot(path=str(tmp), timeout=60000)
        except Exception:
            self.page.screenshot(path=str(tmp), full_page=True, timeout=60000)
        os.replace(tmp, out_path)

    def body(self):
        """지금 열린 글의 본문(div.write_div) — 외부 링크·시리즈 확인용"""
        soup = BeautifulSoup(self.page.content(), "html.parser")
        return soup.select_one("div.write_div")

    def shot_post(self, out_path: Path):
        """본문(제목~본문 끝) 캡쳐"""
        self._shoot("div.view_content_wrap", out_path)

    def shot_comments(self, target_for_page, on_saved):
        """댓글 영역을 페이지별로 캡쳐.
        target_for_page(n) → 저장할 경로 (이미 있으면 None)
        반환: (새로 저장한 장수, 댓글 페이지 수)"""
        page = self.page
        try:
            page.wait_for_selector(".view_comment .comment_wrap .comment_box", timeout=15000)
        except Exception:
            return 0, 0
        total_txt = page.evaluate(
            "() => (document.querySelector('[id^=comment_total_]') || {}).textContent || '0'")
        if not re.sub(r"\D", "", total_txt) or int(re.sub(r"\D", "", total_txt)) == 0:
            return 0, 0

        saved, cur = 0, 1
        while True:
            out = target_for_page(cur)
            if out is not None:
                self._settle()
                self._shoot(".view_comment .comment_wrap", out)
                on_saved(cur)
                saved += 1
            if cur >= COMMENT_MAX_PAGES:
                break
            nxt = page.evaluate("""(n) => {
                let best = null;
                for (const a of document.querySelectorAll('.comment_wrap .cmt_paging a')) {
                    const m = (a.getAttribute('href') || '').match(/viewComments\\((\\d+)/);
                    if (m) { const k = parseInt(m[1]); if (k > n && (best === null || k < best)) best = k; }
                }
                return best;
            }""", cur)
            if not nxt:
                break
            polite_sleep()
            page.click(f".comment_wrap .cmt_paging a[href*='viewComments({nxt},']")
            page.wait_for_function(
                """(k) => { const e = document.querySelector('.comment_wrap .cmt_paging em');
                            return e && e.textContent.trim() === String(k); }""",
                arg=nxt, timeout=20000)
            cur = nxt
        return saved, cur

    def close(self):
        try:
            if self._browser is not None:
                self._browser.close()
        except Exception:
            pass
        try:                     # 브라우저 닫기가 실패해도 playwright 는 멈추게
            self._pw.stop()
        except Exception:
            pass


# ============================================================
#  설정 입력
# ============================================================
MODE_KEYS = ["image", "screenshot", "both"]
MODE_LABELS = ["이미지 원본 다운로드", "글 전체 스크린샷", "둘 다"]
NOIMG_KEYS = ["skip", "screenshot"]
NOIMG_LABELS = ["건너뛰기", "스크린샷만 저장"]
# *_LABELS = 선택 화면에 보여 줄 이름(설명 포함), *_SHORT = 설정 요약에 쓰는 짧은 이름
SCOPE_KEYS = ["title", "body"]
SCOPE_SHORT = ["제목만", "제목 + 본문"]
SCOPE_LABELS = ["제목만", "제목 + 본문 (글을 열어봐야 해서 조금 느려짐)"]
ORDER_KEYS = ["newest", "oldest"]
ORDER_SHORT = ["최신 글부터", "오래된 글부터"]
ORDER_LABELS = ["최신 글부터 (종료일 → 시작일)", "오래된 글부터 (시작일 → 종료일)"]

# 설정 파일에 없는 항목의 기본값 — 기본값은 여기 한 곳에서만 정한다
SETTING_DEFAULTS = {
    "order": "newest",
    "include_keywords": [],
    "include_scope": "body",
    "exclude_keywords": [],
    "exclude_scope": "title",
    "exclude_heads": [],
    "mode": "image",
    "no_image": "skip",
    "subfolder_min_images": 0,
    "comments": False,
    "comment_min_recommend": 0,
    "backfill_log": False,
}


def normalize_settings(raw) -> dict:
    """저장된 설정을 검사하고, 빠진 항목은 기본값으로 채워 돌려준다. 쓸 수 없는 설정이면 ValueError."""
    if not isinstance(raw, dict):
        raise ValueError("설정 형식이 다릅니다")
    cfg = dict(SETTING_DEFAULTS)
    cfg.update({k: v for k, v in raw.items() if v is not None})
    for k in ("gallery_url", "start", "end", "save_dir"):
        if not isinstance(cfg.get(k), str) or not cfg[k].strip():
            raise ValueError(f"'{k}' 항목이 없습니다")
    Gallery(cfg["gallery_url"])                      # 주소가 이상하면 ValueError
    for k in ("start", "end"):
        datetime.strptime(cfg[k], "%Y-%m-%d")        # 날짜가 이상하면 ValueError
    tab = cfg.get("tab")
    if not isinstance(tab, dict) or not isinstance(tab.get("label"), str):
        raise ValueError("'tab' 항목이 없습니다")
    for k, allowed in (("order", ORDER_KEYS), ("include_scope", SCOPE_KEYS), ("exclude_scope", SCOPE_KEYS),
                       ("mode", MODE_KEYS), ("no_image", NOIMG_KEYS)):
        if cfg[k] not in allowed:
            raise ValueError(f"'{k}' 값이 잘못됐습니다: {cfg[k]!r}")
    for k in ("include_keywords", "exclude_keywords", "exclude_heads"):
        if not isinstance(cfg[k], list) or not all(isinstance(x, str) for x in cfg[k]):
            raise ValueError(f"'{k}' 는 글자 목록이어야 합니다")
    for k in ("subfolder_min_images", "comment_min_recommend"):
        if isinstance(cfg[k], bool) or not isinstance(cfg[k], int) or cfg[k] < 0:
            raise ValueError(f"'{k}' 는 0 이상의 숫자여야 합니다")
    return cfg


def load_settings() -> Optional[dict]:
    """지난번 설정. 없거나 쓸 수 없으면 None (처음부터 입력)"""
    if not SETTINGS_FILE.exists():
        return None
    try:
        return normalize_settings(json.loads(SETTINGS_FILE.read_text(encoding="utf-8")))
    except (OSError, ValueError) as e:       # JSON 문법 오류·인코딩 오류도 ValueError
        print(f"(참고) 저장된 설정({SETTINGS_FILE.name})을 쓸 수 없어 처음부터 입력합니다: {e}\n")
        return None


def save_settings(cfg: dict) -> bool:
    tmp = SETTINGS_FILE.with_name(SETTINGS_FILE.name + ".tmp")
    try:
        tmp.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, SETTINGS_FILE)
        return True
    except OSError as e:
        print(f"(참고) 설정을 저장하지 못했습니다 — 이번 실행에는 영향 없음: {e}")
        return False


def _scope_short(key: str) -> str:
    return SCOPE_SHORT[SCOPE_KEYS.index(key)]


def _subfolder_text(cfg: dict) -> str:
    sm = cfg["subfolder_min_images"]
    return f"사진 {sm}장 이상인 글은 따로 폴더에" if sm else "사용 안 함"


def _comment_target_text(cfg: dict) -> str:
    mr = cfg["comment_min_recommend"]
    return "모든 글" if mr == 0 else f"추천 {mr}개 이상 글만"


def describe_settings(cfg: dict, gallery: str = "", save_dir: str = "") -> list:
    """화면에 보여 줄 설정 요약. gallery / save_dir 을 주면 그 줄만 그 값으로 바꿔 보여 준다."""
    inc, exc = cfg["include_keywords"], cfg["exclude_keywords"]
    lines = [
        f"갤러리 : {gallery or cfg['gallery_url']}",
        f"탭     : {cfg['tab']['label']}",
        f"기간   : {cfg['start']} ~ {cfg['end']} ({ORDER_SHORT[ORDER_KEYS.index(cfg['order'])]})",
        "포함어 : " + (f"{', '.join(inc)} ({_scope_short(cfg['include_scope'])})" if inc else "없음 (모든 글)"),
        "제외어 : " + (f"{', '.join(exc)} ({_scope_short(cfg['exclude_scope'])})" if exc else "없음"),
        f"제외 말머리: {', '.join(cfg['exclude_heads']) or '없음'}",
        f"방식   : {MODE_LABELS[MODE_KEYS.index(cfg['mode'])]}"
        f" / 이미지 없는 글: {NOIMG_LABELS[NOIMG_KEYS.index(cfg['no_image'])]}",
    ]
    if SAVE_LAYOUT != "folder":
        lines.append(f"하위폴더: {_subfolder_text(cfg)}")
    if cfg["comments"]:
        lines.append(f"댓글   : 캡쳐함 ({_comment_target_text(cfg)})")
    else:
        lines.append("댓글   : 캡쳐 안 함")
    if cfg["backfill_log"]:
        lines.append("기록보충: 이미 받은 글도 기록의 빈칸을 채움")
    lines.append(f"저장   : {save_dir or cfg['save_dir']}")
    return lines


def settings_pairs(cfg: dict, gal, root: Path) -> list:
    """실행기록 맨 앞에 적을 설정값 전체 [(항목, 값), ...]"""
    inc, exc = cfg["include_keywords"], cfg["exclude_keywords"]
    pairs = [
        ("갤러리", f"{gal.name} ({gal.id})"),
        ("갤러리 주소", cfg["gallery_url"]),
        ("탭", cfg["tab"]["label"]),
        ("기간 (작성일 기준, 양 끝 포함)", f"{cfg['start']} 00:00:00 ~ {cfg['end']} 23:59:59"),
        ("받는 순서", ORDER_LABELS[ORDER_KEYS.index(cfg["order"])]),
        ("포함 검색어", f"{', '.join(inc)}  (찾는 곳: {_scope_short(cfg['include_scope'])})"
                        if inc else "없음 (모든 글)"),
        ("제외 검색어", f"{', '.join(exc)}  (찾는 곳: {_scope_short(cfg['exclude_scope'])})"
                        if exc else "없음"),
        ("제외 말머리", ", ".join(cfg["exclude_heads"]) or "없음"),
        ("저장 방식", MODE_LABELS[MODE_KEYS.index(cfg["mode"])]),
        ("이미지 없는 글", NOIMG_LABELS[NOIMG_KEYS.index(cfg["no_image"])]),
    ]
    if SAVE_LAYOUT != "folder":
        pairs.append(("하위 폴더", _subfolder_text(cfg)))
        pairs.append(("파일명 형식", FILENAME_FORMAT))
    else:
        pairs.append(("저장 형태", "글마다 폴더 (날짜_글번호_제목\\01.jpg)"))
    pairs.append(("댓글 캡쳐", f"함 ({_comment_target_text(cfg)})" if cfg["comments"] else "안 함"))
    pairs.append(("기록 보충", "함 (이미 받은 글도 기록의 빈칸을 채움)" if cfg["backfill_log"] else "안 함"))
    pairs.append(("저장 위치", str(root)))
    return pairs


def _same_gallery(url: str, gal) -> bool:
    try:
        g = Gallery(url)
        return g.id == gal.id and g.kind == gal.kind
    except Exception:
        return False


def ask_keywords(title: str, verb: str, prev, kw_key: str, scope_key: str, default_scope: str):
    """검색어 목록 + 찾을 범위 입력. 반환: (검색어 리스트, 'title'|'body')"""
    prev_kw = ", ".join(prev.get(kw_key) or []) if prev else ""
    print(title)
    hint = "여러 개는 쉼표로 구분, 없으면 엔터" + (", 모두 지우려면 -" if prev_kw else "")
    raw = ask(f"   검색어 ({hint})", prev_kw)
    keywords = [] if raw == "-" else parse_keywords(raw)
    scope = default_scope
    if keywords:
        print(f"   → {verb} 검색어 {len(keywords)}개: {', '.join(keywords)}"
              + ("  (하나라도 들어가면 받음)" if verb == "받을" and len(keywords) > 1 else ""))
        d = SCOPE_KEYS.index(prev.get(scope_key, default_scope)) if prev and prev.get(kw_key) else \
            SCOPE_KEYS.index(default_scope)
        scope = SCOPE_KEYS[ask_choice("   어디서 찾을까요?", SCOPE_LABELS, d)]
    else:
        print("   → 사용 안 함")
    return keywords, scope


def ask_save_dir(default: str) -> str:
    """저장 위치를 묻고, 실제로 폴더를 만들 수 있는지 그 자리에서 확인한다"""
    while True:
        save_dir = ask("10. 저장 위치", default)
        try:
            Path(save_dir).mkdir(parents=True, exist_ok=True)
            return save_dir
        except OSError as e:
            print(f"   이 위치에 폴더를 만들 수 없습니다 ({e}).")
            print("   드라이브가 연결돼 있는지 확인하고 다시 입력하세요.")


def collect_settings(http: Http):
    prev = load_settings()

    gal = tabs = None
    if prev:
        print("지난번 설정:")
        for line in describe_settings(prev):
            print("   " + line)
        choice = ask_choice("\n어떻게 할까요?", [
            "이 설정 그대로 실행 (이어받기)",
            "같은 갤러리로 설정만 변경 (탭 선택부터, 이전 값이 기본값)",
            "다른 갤러리 주소 입력",
        ], 0)
        if choice == 0:
            gal = Gallery(prev["gallery_url"])
            while True:
                try:
                    load_tabs(http, gal)  # 갤러리 이름 확인 겸 접속 테스트
                    return gal, prev
                except Exception as e:
                    print(f"   갤러리에 접속하지 못했습니다: {e}")
                    if ask_choice("   어떻게 할까요?", ["다시 시도", "종료"], 0) == 1:
                        raise SystemExit("종료합니다. 네트워크 상태를 확인한 뒤 다시 실행하세요.")
        if choice == 1:
            try:
                gal = Gallery(prev["gallery_url"])
                print("   갤러리 정보를 읽는 중...")
                tabs = load_tabs(http, gal)
                print(f"   → '{gal.name}' 갤러리")
            except Exception as e:
                print(f"   오류: {e} → 주소를 다시 입력하세요.")
                gal = None
        print()

    # 1. 갤러리
    while gal is None:
        url = ask("1. 갤러리 주소 (예: https://gall.dcinside.com/mgallery/board/lists/?id=xxxx)")
        try:
            gal = Gallery(url)
            print("   갤러리 정보를 읽는 중...")
            tabs = load_tabs(http, gal)
            print(f"   → '{gal.name}' 갤러리 확인")
        except Exception as e:
            print(f"   오류: {e}")
            gal = None

    # 2. 탭 (같은 갤러리면 지난번 탭이 기본값)
    same_gallery = bool(prev) and _same_gallery(prev["gallery_url"], gal)
    default_tab = 0
    for i, t in enumerate(tabs):
        if same_gallery:
            pt = prev["tab"]
            if t["exception_mode"] == pt.get("exception_mode", "") and \
               str(t["search_head"]) == str(pt.get("search_head", "")):
                default_tab = i
        else:
            if gal.url_exception_mode == "recommend" and t["exception_mode"] == "recommend":
                default_tab = i
            if gal.url_search_head and t["search_head"] == gal.url_search_head:
                default_tab = i
    ti = ask_choice("\n2. 탭 선택", [t["label"] for t in tabs], default_tab)
    tab = tabs[ti]

    # 3. 기간 (지난번 날짜 기억, 엔터 = 그대로 / 오늘·어제 입력 가능)
    print()
    print("3. 기간 (엔터 = [ ] 안의 값 그대로, '오늘'/'어제' 입력 가능)")
    while True:
        start = ask_date("   시작일 (작성일 기준, 포함)",
                         prev["start"] if prev else date.today().replace(day=1).isoformat())
        end = ask_date("   종료일 (포함)", prev["end"] if prev else date.today().isoformat())
        if start <= end:
            break
        print("   시작일이 종료일보다 늦습니다. 다시 입력하세요.")
    oi = ask_choice("   받는 순서", ORDER_LABELS, ORDER_KEYS.index(prev["order"]) if prev else 0)

    # 4. 포함 검색어(태그)
    print()
    inc_kw, inc_scope = ask_keywords(
        "4. 포함 검색어(태그) — 이 단어가 들어간 글만 받습니다",
        "받을", prev, "include_keywords", "include_scope", SETTING_DEFAULTS["include_scope"])
    # 5. 제외 검색어
    print()
    exc_kw, exc_scope = ask_keywords(
        "5. 제외 검색어 — 이 단어가 들어간 글은 받지 않습니다",
        "제외할", prev, "exclude_keywords", "exclude_scope", SETTING_DEFAULTS["exclude_scope"])

    # 5-2. 제외할 말머리
    print()
    print("5-2. 제외할 말머리 — 이 말머리가 붙은 글은 받지 않습니다")
    labels = head_labels(tabs)
    exc_heads = []
    if not labels:
        print("   → 이 갤러리에는 말머리가 없습니다. 사용 안 함")
    else:
        print("   " + "   ".join(f"{i}) {l}" for i, l in enumerate(labels, 1)))
        prev_heads = ", ".join(prev["exclude_heads"]) if same_gallery else ""
        hint = "번호나 이름, 여러 개는 쉼표로 구분, 없으면 엔터" + (", 모두 지우려면 -" if prev_heads else "")
        while True:
            raw = ask(f"   제외할 말머리 ({hint})", prev_heads)
            if raw in ("", "-"):
                break
            exc_heads, unknown = pick_heads(raw, labels)
            if not unknown:
                break
            print(f"   그런 말머리가 없습니다: {', '.join(unknown)}  (위 목록의 번호나 이름으로 입력하세요)")
        print(f"   → 제외할 말머리 {len(exc_heads)}개: {', '.join(exc_heads)}" if exc_heads else "   → 사용 안 함")

    # 6. 저장 방식
    mi = ask_choice("\n6. 저장 방식", MODE_LABELS,
                    MODE_KEYS.index(prev["mode"]) if prev else 0)
    ni = ask_choice("\n7. 이미지 없는 글은?", NOIMG_LABELS,
                    NOIMG_KEYS.index(prev["no_image"]) if prev else 0)

    # 8. 사진 많은 글은 하위 폴더에
    sub_min = 0
    if SAVE_LAYOUT != "folder":
        print()
        print("8. 사진이 많은 글은 하위 폴더를 만들어 따로 저장할 수 있습니다.")
        print("   (폴더 이름 = 사진 파일명에서 순번만 뺀 것, 예: 2026-11-28_2943808_제목)")
        sub_min = ask_int("   사진 몇 장 이상이면 하위 폴더에 저장할까요? (0 = 사용 안 함)",
                          prev["subfolder_min_images"] if prev else 0)
        print(f"   → {f'사진 {sub_min}장 이상인 글은 하위 폴더에 저장' if sub_min else '사용 안 함 (모두 저장 위치에 바로 저장)'}")

    # 9. 댓글 캡쳐 (스크린샷을 찍는 경우에만)
    comments, min_rec = False, 0
    if MODE_KEYS[mi] in ("screenshot", "both") or NOIMG_KEYS[ni] == "screenshot":
        ci = ask_choice("\n9. 댓글도 캡쳐할까요?", ["안 함", "함"],
                        1 if (prev and prev["comments"]) else 0)
        comments = ci == 1
        if comments:
            min_rec = ask_int("   추천 몇 개 이상인 글만 댓글까지 캡쳐할까요? (0 = 모든 글)",
                              prev["comment_min_recommend"] if prev else 0)

    # 10. 저장 위치 (폴더를 만들 수 있는지 바로 확인)
    print()
    save_dir = ask_save_dir(prev["save_dir"] if prev else DEFAULT_SAVE_DIR)

    # 11. 이미 받은 글의 기록 보충
    print()
    print("11. 이미 받은 글도 다운로드 기록의 빈칸(댓글수·외부링크·시리즈)을 채울까요?")
    print("    (사진은 다시 받지 않고 본문만 열어봄 — 글 하나당 1~2초, 한 번 채운 글은 다시 안 함)")
    bi = ask_choice("    기록 보충", ["안 함", "함"], 1 if (prev and prev["backfill_log"]) else 0)

    cfg = normalize_settings({
        "gallery_url": gal.list_url(1, {}).split("&page=")[0],
        "tab": tab,
        "start": start.isoformat(),
        "end": end.isoformat(),
        "order": ORDER_KEYS[oi],
        "include_keywords": inc_kw,
        "include_scope": inc_scope,
        "exclude_keywords": exc_kw,
        "exclude_scope": exc_scope,
        "exclude_heads": exc_heads,
        "mode": MODE_KEYS[mi],
        "no_image": NOIMG_KEYS[ni],
        "subfolder_min_images": sub_min,
        "comments": comments,
        "comment_min_recommend": min_rec,
        "save_dir": save_dir,
        "backfill_log": bi == 1,
    })
    save_settings(cfg)
    return gal, cfg


# ============================================================
#  메인 로직
# ============================================================
def search_first_page(reached, start: int = 1) -> int:
    """reached(page) 가 처음 True 가 되는 페이지를 찾는다 (start 페이지는 False 라고 본다).
    간격을 2배씩 넓혀 범위를 잡은 뒤 이진 탐색. 진행 표시로 점을 찍는다."""
    lo, step = start, 1
    while not reached(start + step):
        print(".", end="", flush=True)
        lo, step = start + step, step * 2
    hi = start + step
    while hi - lo > 1:
        mid = (lo + hi) // 2
        print(".", end="", flush=True)
        if reached(mid):
            hi = mid
        else:
            lo = mid
    return hi


def find_start_page(http: Http, gal: Gallery, tab: dict, end_dt: datetime, first_posts: list) -> int:
    """종료일보다 최신 글만 잔뜩 있는 앞쪽 페이지를 건너뛰기 위해
    '종료일 이전 글이 처음 나오는 페이지'를 이진 탐색으로 찾는다."""
    def oldest_on(page):
        posts = first_posts if page == 1 else parse_list(http.get_html(gal.list_url(page, tab)))
        return min((p["date"] for p in posts), default=None)

    def reached(page):  # 이 페이지에 종료일 이하 글이 있거나, 페이지가 비었으면 True
        o = oldest_on(page)
        return o is None or o <= end_dt

    if reached(1):
        return 1
    print("   종료일 이후 글이 많아 시작 페이지를 찾는 중...", end="", flush=True)
    page = search_first_page(reached, 1)
    print(f" {page}페이지부터 시작")
    return page


class ListCache:
    """개념글 목록을 '맨 위부터 빠짐없이 이어진 순서'로 저장해 두는 파일 (갤러리마다 하나).
    다음 실행 때는 새로 올라온 앞부분과 아직 안 읽은 뒷부분만 읽으면 된다."""

    def __init__(self, gal):
        self.path = LIST_CACHE_DIR / f"{gal.kind}_{sanitize_filename(gal.id)}_개념글.json"
        self.order, self.posts, self.saved = [], {}, ""
        if not USE_LIST_CACHE or not self.path.exists():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            for p in data["posts"]:
                p["date"] = datetime.fromisoformat(p["date"])
                if p["no"] not in self.posts:
                    self.posts[p["no"]] = p
                    self.order.append(p["no"])
            self.saved = data.get("saved", "")
        except Exception as e:
            print(f"   (저장해 둔 목록을 읽지 못해 새로 읽습니다: {e})")
            self.order, self.posts = [], {}

    def save(self, order: list, known: dict):
        if not USE_LIST_CACHE or not order:
            return
        keys = ("no", "date", "title", "subject", "author", "recommend", "comments", "type")
        rows, done = [], set()
        for no in order:
            if no in done or no not in known:
                continue
            done.add(no)
            row = {k: known[no].get(k, "") for k in keys}
            row["date"] = row["date"].isoformat()
            rows.append(row)
        try:
            LIST_CACHE_DIR.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"saved": datetime.now().isoformat(timespec="seconds"), "posts": rows},
                                      ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, self.path)
        except OSError as e:
            print(f"   (목록 저장 실패 — 다음 실행 때 다시 읽습니다: {e})")


def iter_recommend_posts(http, gal, tab, start_dt, end_dt, failures, start_label, scan=None):
    """개념글 탭 전용. 빠짐없이 확인하되, 읽는 페이지 수를 줄인다.

    개념글 목록은 '개념글이 된 순서'라 작성일 순이 아니다. 예전 글이 늦게 개념글이 되면
    최근 글 사이(앞쪽 페이지)에 섞여 나온다. 그래서 앞쪽 페이지도 결국 다 봐야 빠지는 글이 없다.
      1) 저장해 둔 목록이 있으면: 새로 올라온 앞부분만 읽고 나머지는 저장분을 쓴다 (요청 없음)
      2) 저장분이 기간 시작일까지 닿지 않으면: 페이지 번호를 넓혔다 좁히며 기간이 시작되는
         페이지로 바로 건너뛰어 그 구간부터 받고,
      3) 건너뛴 페이지는 그 뒤에 훑어서 섞여 있는 글을 마저 찾는다.
    읽은 페이지는 모두 저장해 두므로 같은 곳을 두 번 읽지 않는다."""
    scan = scan if scan is not None else {"pages": 0, "seen": 0}
    cache = ListCache(gal)
    known = dict(cache.posts)        # 글번호 → 글 정보 (저장분 + 이번에 읽은 것)
    pages = {}                       # 이번 실행에서 읽은 페이지 → 글 목록
    seen = set()                     # 이미 확인한 글번호
    state = {"page": 0, "chain": None}

    def read(page):
        if page not in pages:
            state["page"] = page
            pages[page] = parse_list(http.get_html(gal.list_url(page, tab), delay=LIST_DELAY))
            scan["pages"] += 1
            for p in pages[page]:
                known[p["no"]] = dict(p)
        return pages[page]

    def show(page, posts):
        if posts:
            print(f"\n[목록 {page}페이지] 글 {len(posts)}개 확인 "
                  f"({posts[0]['date']:%m-%d %H:%M} ~ {posts[-1]['date']:%m-%d %H:%M})")

    def emit(posts):
        for p in posts:
            if p["no"] in seen:
                continue
            seen.add(p["no"])
            scan["seen"] += 1
            if start_dt <= p["date"] <= end_dt:
                yield dict(p)

    def old_enough(posts):           # 전부 시작일보다 오래된 글이면 더 깊이 볼 필요 없음
        return bool(posts) and all(p["date"] < start_dt for p in posts)

    try:
        # ---- 1) 저장해 둔 목록 + 그 뒤에 새로 올라온 글 ----
        chain = []                   # 맨 위부터 빠짐없이 이어진 글번호
        if cache.order:
            cached = set(cache.order)
            print(f"   저장해 둔 개념글 목록 {len(cache.order)}개가 있습니다 ({cache.saved.replace('T', ' ')} 저장)."
                  " 그 뒤에 올라온 글만 새로 읽습니다.")
            page = 1
            while True:
                posts = read(page)
                show(page, posts)
                fresh = [p["no"] for p in posts if p["no"] not in cached]
                chain.extend(fresh)
                yield from emit(posts)
                if not fresh:        # 이 페이지가 전부 저장분에 있는 글 → 여기부터는 저장분과 같음
                    break
                page += 1
            chain.extend(cache.order)
            state["chain"] = list(chain)
            rest = [known[no] for no in cache.order if no not in seen]
            if rest:
                ds = [p["date"] for p in rest]
                print(f"\n[저장해 둔 목록] 글 {len(rest)}개 확인 — 다시 읽지 않음 "
                      f"(작성일 {min(ds):%Y-%m-%d} ~ {max(ds):%Y-%m-%d})")
                yield from emit(rest)
            if len(chain) >= LIST_NUM and old_enough([known[no] for no in chain[-LIST_NUM:]]):
                print(f"\n저장해 둔 목록이 시작일({start_label}) 이전까지 이어져 있어 목록 확인을 마칩니다.")
                return

        # ---- 2) 아직 안 읽은 구간: 저장분이 끝나는 페이지(g)부터 ----
        g = 1
        if chain:
            in_chain = set(chain)
            g = max(1, len(chain) // LIST_NUM - 1)
            while g > 1 and not any(p["no"] in in_chain for p in read(g)):
                g = max(1, g - 3)    # 저장분과 겹치는 페이지가 나올 때까지 앞으로

        def reached(page):           # 이 페이지 글의 '가운데 작성일'이 종료일 이하인가 (튀는 글 몇 개에 안 흔들리게)
            ds = sorted(p["date"] for p in read(page))
            return not ds or ds[len(ds) // 2] <= end_dt

        p0 = g
        if not reached(g):
            print("   기간이 시작되는 페이지를 찾는 중...", end="", flush=True)
            p0 = search_first_page(reached, g)
            print(f" {p0}페이지부터 시작 (건너뛴 {g}~{p0 - 1}페이지는 뒤에서 확인)")

        main_nos, prev, page = [], None, p0
        while True:
            posts = read(page)
            nos = [p["no"] for p in posts]
            if not posts or (prev is not None and set(nos) <= prev):
                print(f"[목록 {page}페이지] 더 이상 글이 없습니다.")
                break
            show(page, posts)
            main_nos.extend(nos)
            if p0 == g:          # 건너뛴 구간이 없으면 여기까지가 '맨 위부터 이어진 목록' → 도중에 멈춰도 저장되게
                state["chain"] = chain + main_nos
            yield from emit(posts)
            if old_enough(posts):
                print(f"\n이 페이지 글이 모두 시작일({start_label})보다 오래되어 목록 확인을 마칩니다.")
                break
            prev, page = set(nos), page + 1

        # ---- 3) 건너뛴 앞쪽 페이지: 늦게 개념글이 된 글이 섞여 있는지 확인 ----
        gap_nos = []
        if p0 > g:
            print(f"\n건너뛴 {g}~{p0 - 1}페이지에 기간 안의 글이 섞여 있는지 확인합니다.")
            found = 0
            for page in range(g, p0):
                posts = read(page)
                gap_nos.extend(p["no"] for p in posts)
                for post in emit(posts):
                    found += 1
                    print(f"   [목록 {page}페이지] 섞여 있던 글: #{post['no']} {post['date']:%Y-%m-%d %H:%M} "
                          f"{post['title'][:30]}")
                    yield post
                if (page - g + 1) % 10 == 0:
                    print(f"   ... {page}페이지까지 확인")
            print(f"   → 섞여 있던 글 {found}개")
        state["chain"] = chain + gap_nos + main_nos
    except (RuntimeError, requests.RequestException) as e:
        failures.append({"no": "-", "title": f"목록 {state['page']}페이지", "reason": str(e)})
        print(f"[목록 {state['page']}페이지] 읽기 실패: {e} → 중단")
    finally:
        if state["chain"]:
            cache.save(state["chain"], known)


def iter_range_posts(http, gal, tab, start_dt, end_dt, failures, start_label, scan=None):
    """목록을 최신순으로 넘기며 기간 안의 글을 하나씩 내보낸다.

    ※ 목록이 날짜순으로 완벽히 정렬돼 있지 않을 수 있다.
       특히 개념글 목록은 '개념글이 된 시점' 순이라, 예전 글이 늦게 추천받으면
       최근 글들 사이에 섞여 나온다. (예: 11-23 글들 사이에 10-30 글)
       그래서 오래된 글 1개가 보였다고 멈추지 않고,
       '한 페이지 전체가 시작일보다 오래된 글'일 때만 멈춘다."""
    if tab.get("exception_mode") == "recommend":
        yield from iter_recommend_posts(http, gal, tab, start_dt, end_dt, failures, start_label, scan)
        return
    seen = set()
    try:
        first_posts = parse_list(http.get_html(gal.list_url(1, tab)))
        page = find_start_page(http, gal, tab, end_dt, first_posts)
    except (RuntimeError, requests.RequestException) as e:   # 개념글 탭과 똑같이 실패 목록에 남기고 끝냄
        failures.append({"no": "-", "title": "목록 (시작 페이지 찾기)", "reason": str(e)})
        print(f"[목록] 읽기 실패: {e} → 중단")
        return
    while True:
        if page == 1:
            posts = first_posts
        else:
            try:
                posts = parse_list(http.get_html(gal.list_url(page, tab)))
            except Exception as e:
                failures.append({"no": "-", "title": f"목록 {page}페이지", "reason": str(e)})
                print(f"[목록 {page}페이지] 읽기 실패: {e} → 중단")
                return
        new_posts = [p for p in posts if p["no"] not in seen]
        if not new_posts:
            print(f"[목록 {page}페이지] 더 이상 글이 없습니다.")
            return
        print(f"\n[목록 {page}페이지] 글 {len(posts)}개 확인 "
              f"({posts[0]['date']:%m-%d %H:%M} ~ {posts[-1]['date']:%m-%d %H:%M})")
        if scan is not None:
            scan["pages"] += 1
            scan["seen"] += len(new_posts)
        for post in new_posts:
            seen.add(post["no"])
            if post["date"] > end_dt or post["date"] < start_dt:
                continue                      # 기간 밖 → 패스 (섞여 있는 글일 수 있으니 계속 확인)
            yield post
        # 이 페이지의 글이 '전부' 시작일보다 오래됐으면 더 볼 필요 없음
        if all(p["date"] < start_dt for p in posts):
            print(f"\n이 페이지 글이 모두 시작일({start_label})보다 오래되어 목록 확인을 마칩니다.")
            return
        page += 1


def post_title_text(post: dict) -> str:
    """검색어를 찾을 글자: 말머리 + 제목"""
    return f"{post['subject']} {post['title']}"


def prefilter_post(post: dict, exc_heads: set, exc_kw: list, inc_kw: list, inc_scope: str):
    """목록 정보(말머리·제목)만으로 걸러지는 글인지 확인한다.
    반환: 걸러지면 (통계 항목, 결과, 상세), 아니면 None"""
    if exc_heads and norm_head(post["subject"]) in exc_heads:
        return "excluded_head", "제외 말머리", f"제외 말머리 '{post['subject']}'"
    title_text = post_title_text(post)
    kw = match_keyword(title_text, exc_kw)
    if kw:
        return "excluded", "제외어", f"제외 검색어 '{kw}' 포함(제목)"
    if inc_kw and inc_scope == "title" and not match_keyword(title_text, inc_kw):
        return "not_included", "포함어 없음", "포함 검색어 없음(제목)"
    return None


def build_summary(stats: dict, failures: list, backfill: bool) -> list:
    summary = [
        ("기간 내 글", f"{stats['posts']}개"),
        ("저장한 글", f"{stats['saved_posts']}개"),
        ("새로 받은 이미지", f"{stats['new_files']}장 (이미 있어서 건너뜀 {stats['old_files']}장)"),
        ("스크린샷", f"{stats['shots']}장"),
        ("댓글 캡쳐", f"{stats['comment_shots']}장"),
        ("이미지 없어 건너뜀", f"{stats['skipped_noimg']}개"),
        ("포함 검색어 없어 제외", f"{stats['not_included']}개"),
        ("제외 검색어로 제외", f"{stats['excluded']}개"),
        ("제외 말머리로 제외", f"{stats['excluded_head']}개"),
        ("이전에 완료된 글", f"{stats['already_done']}개"),
        ("실패", f"{len(failures)}개"),
    ]
    if backfill:
        summary.insert(-1, ("기록만 보충한 글", f"{stats['backfilled']}개"))
    return summary


def report_failures(failures: list, gal: Gallery, root: Path) -> list:
    """실패 목록을 화면과 파일에 남긴다. 반환: 실행기록에 넣을 줄들"""
    if not failures:
        return []
    print("\n[실패 목록]")
    lines, rows = [], []
    for f in failures:
        url = gal.view_url(f["no"]) if f["no"] != "-" else ""
        line = f" #{f['no']} {f['title'][:40]} — {f['reason']}  {url}"
        print(line)
        lines.append(line)
        rows.append([f["no"] if f["no"] != "-" else "목록", f["title"], f["reason"], url])
    fail_file = root / f"실패목록_{datetime.now():%Y%m%d_%H%M%S}.txt"
    try:
        fail_file.write_text("\n".join(lines), encoding="utf-8")
        print(f"\n실패 목록 저장: {fail_file}")
    except OSError as e:
        print(f"\n(참고) 실패 목록 파일을 만들지 못했습니다: {e}")
    print("다시 실행하면 실패한 글만 새로 시도합니다(완료된 글은 건너뜀).")
    return rows


def run():
    print("=" * 60)
    print(" 디시인사이드 이미지 수집기")
    print("=" * 60)
    http = Http()
    gal, cfg = collect_settings(http)
    started, t0 = datetime.now(), time.monotonic()   # 소요 시간은 설정 입력이 끝난 뒤부터 잼

    tab = cfg["tab"]
    start_dt = datetime.strptime(cfg["start"], "%Y-%m-%d")
    end_dt = datetime.strptime(cfg["end"], "%Y-%m-%d").replace(hour=23, minute=59, second=59)
    inc_kw, inc_scope, exc_kw = cfg["include_keywords"], cfg["include_scope"], cfg["exclude_keywords"]
    exc_heads = {norm_head(h) for h in cfg["exclude_heads"]} - {""}
    root = Path(cfg["save_dir"])
    if GALLERY_SUBFOLDER:
        root = root / sanitize_filename(gal.id)
    try:
        root.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        raise SystemExit(f"\n저장 위치를 만들 수 없습니다: {root}\n   ({e})\n"
                         "드라이브가 연결돼 있는지 확인하거나, 다시 실행해서 저장 위치를 바꿔 주세요.")
    store = Store(root, gal.id, gal.name, cfg["subfolder_min_images"])
    need_shot = cfg["mode"] in ("screenshot", "both") or cfg["no_image"] == "screenshot"

    stats = {"posts": 0, "saved_posts": 0, "new_files": 0, "old_files": 0,
             "shots": 0, "comment_shots": 0, "skipped_noimg": 0, "already_done": 0,
             "excluded": 0, "excluded_head": 0, "not_included": 0, "backfilled": 0}
    failures = []
    count = 0
    scan = {"pages": 0, "seen": 0}
    interrupted, crash = False, None
    shooter = log = runlog = lister = None
    try:
        shooter = Screenshotter() if need_shot else None

        print()
        for line in describe_settings(cfg, gallery=gal.name, save_dir=str(root)):
            print(line)
        if SAVE_LAYOUT == "folder":
            print("저장 형태: 글마다 폴더 (날짜_글번호_제목\\01.jpg)")
        else:
            sample = {"date": datetime(2026, 11, 28, 15, 30), "no": 123456, "title": "글제목"}
            print(f"파일명 예시: {store.stem(sample, '01')}.jpg")
        print("-" * 60)

        log = DownloadLog(root, tab.get("label", ""))
        log.convert_old_series()      # 예전 형식 기록이면 새 구조로 변환 (원본은 백업)
        if not cfg["backfill_log"]:
            # 예전에 받은 글의 기록에 빈칸(댓글수·외부링크·시리즈)이 있으면 채울지 물어봄
            n_blank = log.count_blank()
            if n_blank:
                print(f"\n다운로드 기록에 댓글수·외부링크·시리즈 칸이 비어 있는 예전 글이 {n_blank}개 있습니다.")
                print("본문만 다시 열어 채울 수 있습니다. "
                      f"(사진은 안 받음, 약 {fmt_elapsed(n_blank * BACKFILL_SEC_PER_POST)} 소요)")
                if ask_choice("채울까요?", ["채움 (기록 보충)", "이번엔 안 함"], 0) == 0:
                    cfg["backfill_log"] = True
                    save_settings(cfg)
                started, t0 = datetime.now(), time.monotonic()
                print("-" * 60)
        runlog = RunLog(root, started, settings_pairs(cfg, gal, root))

        posts_iter = lister = iter_range_posts(http, gal, tab, start_dt, end_dt, failures, cfg["start"], scan)
        total = None
        if cfg["order"] == "oldest":
            print("오래된 글부터 받기 위해 먼저 기간 안의 글 목록을 모읍니다...")
            collected = list(posts_iter)
            collected.sort(key=lambda p: (p["date"], p["no"]))
            total = len(collected)
            print(f"\n→ 기간 안의 글 {total}개 수집 완료. 오래된 글부터 시작합니다.")
            print("-" * 60)
            posts_iter = collected

        for post in posts_iter:
            count += 1
            stats["posts"] += 1
            pos = f"{count}/{total}" if total else f"{count}번째"
            head = (f"[{pos}] #{post['no']} {post['date']:%Y-%m-%d %H:%M} {post['title'][:40]}"
                    f"  (댓글 {post['comments']})")
            link = gal.view_url(post["no"])
            filtered = prefilter_post(post, exc_heads, exc_kw, inc_kw, inc_scope)
            if filtered:
                stat_key, result, msg = filtered
                stats[stat_key] += 1
                print(f"{head}\n      → {msg}, 건너뜀")
                runlog.post(count, post, link, result, msg)
                continue
            # 포함 검색어가 제목에 없으면 본문에서 확인해야 함
            need_inc_body = bool(inc_kw) and not match_keyword(post_title_text(post), inc_kw)
            try:
                result, detail = process_post(http, gal, post, store, cfg, shooter, stats, head, log,
                                              need_inc_body)
            except Exception as e:
                print(f"{head}\n      ✗ 실패: {e}")
                failures.append({"no": post["no"], "title": post["title"], "reason": str(e)})
                result, detail = "실패", str(e)
            runlog.post(count, post, link, result, detail)

    except KeyboardInterrupt:
        interrupted = True
        print("\n\n사용자가 중단했습니다. 다시 실행하면 이어서 받습니다.")
    except Exception as e:
        # 예상 못 한 오류여도 아래의 결과 요약·실행기록은 남기고, 맨 끝에서 다시 올린다
        crash = e
        print(f"\n\n오류가 나서 중단합니다. 지금까지의 결과를 정리합니다: {e}")
    finally:
        if lister is not None:
            lister.close()        # 중단했어도 지금까지 읽은 목록은 저장되게
        if shooter is not None:
            shooter.close()
        if log is not None:
            log.close()

    finished = datetime.now()
    elapsed = fmt_elapsed(time.monotonic() - t0)

    # ---- 결과 출력 ----
    summary = build_summary(stats, failures, cfg["backfill_log"])
    print("\n" + "=" * 60)
    print(" 결과")
    print("=" * 60)
    for k, v in summary:
        print(f" {pad(k, 22)}: {v}")
    fail_rows = report_failures(failures, gal, root)

    # 실행기록 맨 아래: 시간 + 결과 요약 (+ 실패 목록)
    if runlog is not None:
        end_note = "  (사용자가 중간에 중단)" if interrupted else (f"  (오류로 중단: {crash})" if crash else "")
        times = [("실행 시작", f"{started:%Y-%m-%d %H:%M:%S}"),
                 ("실행 종료", f"{finished:%Y-%m-%d %H:%M:%S}{end_note}"),
                 ("전체 소요 시간", elapsed),
                 ("확인한 목록", f"{scan['pages']}페이지, 글 {scan['seen']}개 (그중 기간 안 {stats['posts']}개)")]
        runlog.finish(times + summary, fail_rows)
        runlog.close()

    print(f"\n저장 위치: {root}")
    if log is not None and log.path.exists():
        print(f"다운로드 기록: {log.path}")
    if runlog is not None and runlog.path.exists():
        print(f"실행 기록  : {runlog.path}")
    print(f"\n시작 {started:%Y-%m-%d %H:%M:%S} → 끝 {finished:%Y-%m-%d %H:%M:%S}")
    print(f"전체 소요 시간: {elapsed}")
    if crash is not None:
        raise crash


def describe_extras(ex: dict) -> str:
    parts = []
    if ex.get("links"):
        parts.append(f"외부 링크 {len(ex['links'])}개")
    if series_summary(ex):
        parts.append(f"시리즈 '{(ex.get('series_name') or '시리즈')[:30]}' ({len(ex.get('series') or [])}개 글)")
    return " · ".join(parts)


def process_post(http, gal, post, store, cfg, shooter, stats, head, log, need_inc_body=False):
    """글 하나 처리. 반환: (결과, 상세) — 실행기록에 남김. 오류는 예외로 올림.
    need_inc_body: 포함 검색어가 제목에 없어서 본문에서 확인해야 하는 글이면 True"""
    mode, no_image = cfg["mode"], cfg["no_image"]
    exc_kw, inc_kw = cfg["exclude_keywords"], cfg["include_keywords"]
    check_exc_body = bool(exc_kw) and cfg["exclude_scope"] == "body"
    check_inc_body = bool(inc_kw) and need_inc_body
    min_rec = cfg["comment_min_recommend"]
    want_comments = cfg["comments"] and post["recommend"] >= min_rec
    done_tag = mode + ("+c" if want_comments else "")

    def skip(result, msg):
        print(f"{head}\n      → {msg}, 건너뜀")
        return result, msg

    view_url = gal.view_url(post["no"])
    backfill = cfg["backfill_log"]
    if store.is_done(post, done_tag):
        stats["already_done"] += 1
        if backfill and log.needs_backfill(post["no"]):
            # 사진은 다시 받지 않고 본문만 열어 기록(댓글수·외부링크·시리즈)만 채움
            soup = http.get_html(view_url, referer=gal.list_url(1, {}))
            body = soup.select_one("div.write_div")
            post["extras"] = extract_extras(body) if body is not None else {}
            log.backfill(post, view_url, store.root)
            stats["backfilled"] += 1
            msg = "기록 보충" + (f": {describe_extras(post['extras'])}" if describe_extras(post["extras"])
                                 else (" (외부 링크·시리즈 없음)" if body is not None else " (글이 삭제됨, 댓글수만)"))
            print(f"{head}\n      → 이미 완료된 글, {msg}")
            return "이미 완료", msg
        return skip("이미 완료", "이미 완료된 글")

    images = []
    list_says_text = TRUST_LIST_ICON and "txt" in post["type"]
    if list_says_text and no_image == "skip":
        stats["skipped_noimg"] += 1
        return skip("이미지 없음", "이미지 없음")
    need_view = check_exc_body or check_inc_body or \
        (not list_says_text and (mode in ("image", "both") or no_image == "skip"
                                 or store.subfolder_min > 0))   # 하위 폴더 판단엔 사진 수 필요

    if need_view:
        soup = http.get_html(view_url, referer=gal.list_url(1, {}))
        body = soup.select_one("div.write_div")
        if body is None:
            raise RuntimeError("본문을 찾을 수 없음 (삭제됐거나 성인인증/로그인 필요)")
        body_text = body.get_text(" ", strip=True)
        if check_exc_body:
            kw = match_keyword(body_text, exc_kw)
            if kw:
                stats["excluded"] += 1
                return skip("제외어", f"제외 검색어 '{kw}' 포함(본문)")
        if check_inc_body and not match_keyword(body_text, inc_kw):
            stats["not_included"] += 1
            return skip("포함어 없음", "포함 검색어 없음(제목·본문)")
        images = extract_images(soup)
        has_images = bool(images)
        post["extras"] = extract_extras(body)      # 외부 링크·시리즈 → 다운로드 기록에
    else:
        has_images = not list_says_text

    if not has_images:
        if no_image == "skip":
            stats["skipped_noimg"] += 1
            return skip("이미지 없음", "이미지 없음")
        do_images, do_shot = False, True
    else:
        do_images = mode in ("image", "both")
        do_shot = mode in ("screenshot", "both")

    notes = []

    def say(msg):
        print("      " + msg)
        notes.append(msg)

    folder = store.post_dir(post, len(images))
    print(head)
    if folder != store.root and SAVE_LAYOUT != "folder":
        say(f"사진 {len(images)}장 (기준 {store.subfolder_min}장 이상) → 하위 폴더: {folder.name}")
    if post.get("extras") and describe_extras(post["extras"]):
        say(describe_extras(post["extras"]))
    new_cnt = old_cnt = 0
    errors = []
    if do_images:
        total = len(images)
        width = max(2, len(str(total)))
        for i, img in enumerate(images, 1):
            idx = str(i).zfill(width)
            stem = store.stem(post, idx)
            if store.exists(folder, stem):
                old_cnt += 1
                continue
            try:
                saved_path = download_image(http, img["url"], view_url, folder, stem, img["ext_hint"])
                store.added(folder, stem)
                log.add("이미지", saved_path, store.root, post, view_url)
                new_cnt += 1
                print(f"      이미지 {i}/{total} 저장", end="\r", flush=True)
            except Exception as e:
                errors.append(f"{idx}번 이미지: {e}")
        stats["new_files"] += new_cnt
        stats["old_files"] += old_cnt
        print(" " * 40, end="\r")   # '이미지 n/m 저장' 진행 표시 지우기
        say(f"이미지 {new_cnt + old_cnt}/{total}장 저장 (새로 {new_cnt}, 기존 {old_cnt})")

    if do_shot:
        shot_stem = store.stem(post, "screenshot")
        need_post_shot = not store.exists(folder, shot_stem)
        if not need_post_shot and not want_comments:
            say("스크린샷 이미 있음")
        else:
            try:
                shooter.open(view_url)
                if "extras" not in post:            # 본문을 안 열었던 글 → 브라우저 화면에서 확인
                    b = shooter.body()
                    if b is not None:
                        post["extras"] = extract_extras(b)
                        if describe_extras(post["extras"]):
                            say(describe_extras(post["extras"]))
                if need_post_shot:
                    shooter.shot_post(folder / f"{shot_stem}.png")
                    store.added(folder, shot_stem)
                    log.add("스크린샷", folder / f"{shot_stem}.png", store.root, post, view_url)
                    stats["shots"] += 1
                    say("스크린샷 저장")
                else:
                    say("스크린샷 이미 있음")
                if want_comments:
                    def target(n):
                        st = store.stem(post, f"댓글{n:02d}")
                        return None if store.exists(folder, st) else folder / f"{st}.png"

                    def on_saved(n):
                        st = store.stem(post, f"댓글{n:02d}")
                        store.added(folder, st)
                        log.add(f"댓글 {n}페이지", folder / f"{st}.png", store.root, post, view_url)

                    saved, pages = shooter.shot_comments(target, on_saved)
                    stats["comment_shots"] += saved
                    if pages:
                        say(f"댓글 {pages}페이지 캡쳐 (새로 {saved}장, 추천 {post['recommend']})")
                    else:
                        say("댓글 없음")
            except Exception as e:
                errors.append(f"스크린샷: {str(e).splitlines()[0]}")
        if cfg["comments"] and not want_comments:
            say(f"댓글 캡쳐 생략 (추천 {post['recommend']} < 기준 {min_rec})")

    if backfill and "extras" in post and log.needs_backfill(post["no"]):
        log.backfill(post, view_url, store.root)     # 일부만 받았던 글의 예전 줄도 채움
        stats["backfilled"] += 1
        say("예전 기록 보충")
    if errors:
        raise RuntimeError(" / ".join(errors))
    store.mark_done(post, done_tag)
    stats["saved_posts"] += 1
    return "저장", " / ".join(notes)


def main() -> int:
    setup_console()
    code = 0
    if requests is None:
        print("필요한 패키지가 없습니다. 아래 명령을 먼저 실행하세요:")
        print("    python -m pip install requests beautifulsoup4")
        code = 1
    else:
        try:
            run()
        except SystemExit as e:
            if e.code not in (None, 0):
                print(e.code if isinstance(e.code, str) else "")
        except EOFError:
            print("\n입력이 끝나 종료합니다.")
        except KeyboardInterrupt:
            print("\n\n사용자가 중단했습니다.")
        except Exception as e:
            code = 1
            print(f"\n예상치 못한 오류로 종료: {e}")
            try:      # 원인을 찾을 수 있게 자세한 내용(트레이스백)을 파일에 덧붙여 둠
                with open(ERROR_LOG_FILE, "a", encoding="utf-8") as f:
                    f.write(f"===== {datetime.now():%Y-%m-%d %H:%M:%S} =====\n{traceback.format_exc()}\n")
                print(f"자세한 내용은 여기에 남겼습니다: {ERROR_LOG_FILE}")
            except OSError:
                traceback.print_exc()
    try:
        input("\n엔터를 누르면 창이 닫힙니다...")
    except (EOFError, KeyboardInterrupt):
        pass
    return code


if __name__ == "__main__":
    sys.exit(main())
