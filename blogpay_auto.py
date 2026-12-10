# -*- coding: utf-8 -*-
"""
블로그페이 상품등록 자동화 프로그램 (v3)

- [기본 설정] 탭들: 블로그페이 상품등록 화면의 항목을 한 번 정해 두면 모든 상품에 적용
- [상품 입력] 탭: 상품마다 다른 내용만 붙여넣기 (기본값을 상품별로 덮어쓸 수도 있음)
- [자동 저장] 체크 시 블로그페이 [저장]까지 자동, 해제 시 저장 직전에 멈춤

상품 입력 형식 (상품 사이에는 빈 줄 하나):
    상품명
    네이비,오트밀
    05,07,09,11 19,200
    13,15,17 22,400
    대표 13                  <- (선택) 대표 이미지 번호
    검색키워드: 후드,아동후드   <- (선택) "항목: 값" 으로 기본값 덮어쓰기
"""
import os
import re
import sys
import json
import queue
import threading
import traceback
import tkinter as tk
from tkinter import ttk, filedialog, scrolledtext, messagebox

from PIL import Image
from playwright.sync_api import sync_playwright

APP_DIR = os.path.dirname(os.path.abspath(sys.argv[0]))
CONFIG_PATH = os.path.join(APP_DIR, "config.json")
PROFILE_DIR = os.path.join(APP_DIR, "chrome_profile")
APP_VERSION = "3.4.0"
# 자동 업데이트: GitHub 공개 저장소 "아이디/저장소이름" (config.json 의 update_repo 로도 지정 가능)
UPDATE_REPO = "caronnuri2-ship-it/blogpay-auto"
UPDATE_FILES_DEFAULT = ["blogpay_auto.py", "setup_helper.py", "run.bat", "README.txt"]


def shop_id_of(text):
    """'clsrn1044' 또는 'https://clsrn1044.shop.blogpay.co.kr/...' → 'clsrn1044'"""
    t = (text or "").strip()
    m = re.search(r"([A-Za-z0-9_-]+)\.shop\.blogpay\.co\.kr", t)
    return m.group(1) if m else re.sub(r"[^A-Za-z0-9_-]", "", t)


def regist_url(cfg):
    return f"https://{shop_id_of(cfg.get('shop_id'))}.shop.blogpay.co.kr/controller/goods/gregist2"
MAX_FILE_BYTES = 10 * 1024 * 1024  # 이지에디터 업로드 제한 10MB
IMG_EXT = (".jpg", ".jpeg", ".png", ".gif", ".webp")

# ================================================================ 기본 설정 항목 정의
# (key, 화면 표시 이름, 종류, 선택지/None, 기본값, 상품별 덮어쓰기 이름들)
PAY_METHODS = [("1", "신용카드", True), ("1024", "카카오페이", True), ("2048", "네이버페이", True),
               ("8192", "스마일페이", True), ("16384", "애플페이", False), ("512", "페이코", True),
               ("4", "휴대전화", False), ("8", "계좌이체", True), ("16", "가상계좌", True),
               ("128", "무통장 입금", True), ("32", "대리결제", False), ("32768", "내통장결제", False),
               ("65536", "토스페이", False), ("262144", "등록결제", False)]
NOTICE_CATS = ["의류", "가공식품(건강기능식품 포함)", "화장품", "가전(가정용 전기제품)", "주방용품",
               "가구(침대/소파/책상 등)", "침구류 및 커튼", "스포츠용품", "생활용품(주방세제/세탁세제 등)",
               "영유아용품", "자동차용품(첨가제/장착품 등)", "악기", "도서", "기타 재화"]
HOURS = [f"{h:02d}" for h in range(24)]

SPEC = {
    "기본정보": [
        ("std_category", "표준카테고리  (예: 출산/육아 > 유아의류 > 상하복)", "entry", None, "", ["카테고리", "표준카테고리"]),
        ("disp_category", "전시카테고리  (예: 아동복)  비우면 선택안함", "entry", None, "", ["전시카테고리"]),
        ("subtitle", "추가 상품 설명", "entry", None, "", ["추가설명", "추가 상품 설명"]),
        ("subtitle_color", "추가 설명 글자색", "entry", None, "#000000", []),
        ("display_price", "이전 판매가 (취소선 가격)", "entry", None, "", ["이전판매가"]),
        ("basis_price", "공급가", "entry", None, "", ["공급가"]),
        ("inven", "재고수량 (옵션 없는 상품)", "entry", None, "999", ["재고수량"]),
        ("soldout", "판매상태", "combo", ["판매중", "품절"], "판매중", ["판매상태"]),
    ],
    "옵션": [
        ("option_type", "옵션 형태", "combo", ["일반옵션", "재고옵션"], "일반옵션", ["옵션형태"]),
        ("option_stock", "재고옵션 기본 재고 (조합마다)", "entry", None, "999", []),
        ("stock_show", "재고옵션 재고 노출", "combo", ["재고숨김", "재고노출"], "재고숨김", []),
        ("input_options", "입력옵션  (한 줄에 하나: 옵션명 금액)\n예) 이름각인 3,000", "text", None, "", ["입력"]),
        ("add_products", "추가 상품  (한 줄에 하나: 상품명 값1,값2 금액)\n예) 양말 흰색,검정 2,000", "text", None, "", ["추가"]),
    ],
    "배송": [
        ("delivery", "배송여부", "combo", ["배송", "배송없음"], "배송", []),
        ("today_ship", "오늘 출발 사용", "check", None, False, []),
        ("today_time", "오늘 출발 마감 시각 (까지 결제 시)", "combo", HOURS[8:], "14", []),
        ("ship_type", "배송비", "combo", ["기본 배송비", "무료 배송", "개별 배송비"], "기본 배송비", ["배송", "배송비"]),
        ("ship_price", "개별 배송비 (원)", "entry", None, "", []),
        ("ship_free_over", "개별 배송비 무료 조건 (원 이상, 없으면 0)", "entry", None, "0", []),
        ("pickup", "직접 수령 가능", "check", None, False, []),
        ("no_local_fee", "지역배송비 제외 상품", "check", None, False, []),
        ("local_ship", "도서산간 배송비 개별 설정", "check", None, False, []),
        ("local_area", "배송권역", "combo", ["2권역", "3권역"], "2권역", []),
        ("local_jeju", "제주(및 도서산간) 추가 배송비", "entry", None, "", []),
        ("local_nonjeju", "제주 외 도서산간 추가 배송비 (3권역)", "entry", None, "", []),
    ],
    "혜택": [
        ("point_type", "적립금 지급", "combo", ["미사용", "사용", "개별설정"], "미사용", []),
        ("point_value", "개별 적립금 값", "entry", None, "", []),
        ("point_unit", "개별 적립금 단위", "combo", ["%", "원"], "%", []),
        ("min_qty", "최소 구매수량 (개 이상)", "entry", None, "", ["최소구매"]),
        ("one_time_max", "1회 구매 최대수량", "entry", None, "", ["1회최대"]),
        ("one_person_max", "1인 구매 최대수량", "entry", None, "", ["1인최대"]),
        ("min_order_price", "최소 주문금액", "entry", None, "", []),
        ("bulk_dc", "다량 구매 할인 사용", "check", None, False, []),
        ("bulk_base", "다량 할인 기준 (이상)", "entry", None, "", []),
        ("bulk_base_unit", "다량 할인 기준 단위", "combo", ["원", "개"], "개", []),
        ("bulk_amount", "다량 할인 금액", "entry", None, "", []),
        ("bulk_amount_unit", "다량 할인 단위", "combo", ["원", "%"], "원", []),
    ],
    "기타정보": [
        ("origin", "원산지", "entry", None, "", ["원산지"]),
        ("maker", "제조사", "entry", None, "", ["제조사"]),
        ("brand", "브랜드", "entry", None, "", ["브랜드"]),
        ("mfg_date", "제조일", "entry", None, "", ["제조일"]),
        ("keywords", "검색키워드 (쉼표 구분)", "entry", None, "", ["검색키워드", "키워드"]),
        ("tax", "과세여부", "combo", ["과세", "면세"], "과세", ["과세"]),
        ("show_display", "상품 전시", "check", None, True, []),
        ("show_main", "쇼핑몰 메인 진열", "check", None, True, []),
        ("show_app_top", "APP 최상단 위치", "check", None, False, []),
        ("sale_period", "판매기간 사용", "check", None, False, []),
        ("sale_show", "판매기간 노출 방식", "combo", ["시작일 노출", "미리 노출"], "시작일 노출", []),
        ("sale_start", "판매 시작 (YYYY-MM-DD HH)", "entry", None, "", ["판매시작"]),
        ("sale_end", "판매 종료 (YYYY-MM-DD HH)", "entry", None, "", ["판매종료"]),
        ("customs", "개인 통관번호 받기", "check", None, False, []),
        ("icon_use", "상품 아이콘 사용", "check", None, False, []),
        ("icon_new", "NEW 아이콘 (0=안함, 1~3=모양)", "combo", ["0", "1", "2", "3"], "1", []),
        ("icon_sale", "SALE 아이콘 (0=안함, 1~3=모양)", "combo", ["0", "1", "2", "3"], "0", []),
        ("icon_hot", "HOT 아이콘 (0=안함, 1~3=모양)", "combo", ["0", "1", "2", "3"], "0", []),
    ],
    "결제수단": [("pay_" + v, n, "check", None, d, []) for v, n, d in PAY_METHODS],
    "고시정보": [
        ("notice_use", "상품정보제공고시 사용", "check", None, False, []),
        ("notice_cat", "상품군", "combo", NOTICE_CATS, "의류", []),
        ("notice_all_ref", "모든 항목 '상품 상세페이지 참조'로 등록", "check", None, False, []),
        ("notice_material", "제품 소재 (의류)", "entry", None, "", ["소재"]),
        ("notice_color", "색상 (의류)", "entry", None, "상품 상세페이지 참조", []),
        ("notice_size", "치수 (의류)", "entry", None, "상품 상세페이지 참조", []),
        ("notice_maker", "제조자/수입자 (의류)", "entry", None, "", []),
        ("notice_country", "제조국 (의류)", "entry", None, "", ["제조국"]),
        ("notice_care", "취급 시 주의사항 (의류)", "entry", None, "", []),
        ("notice_contact", "A/S 책임자와 전화번호 (의류)", "entry", None, "", []),
    ],
    "이미지·저장": [
        ("detail_text", "상세 문구 (이지에디터 텍스트, 모든 상품 공통)\n상품에 '상세: …'가 있으면 그 문구를 씀", "text", None, "", ["상세", "상세내용", "설명"]),
        ("detail_auto", "상세 문구를 비워 두면 '상품명 / 색상 / 사이즈'로 자동 작성", "check", None, True, []),
        ("detail_pos", "상세 문구 위치", "combo", ["사진 위", "사진 아래"], "사진 위", []),
        ("detail_align", "상세 문구 정렬", "combo", ["가운데", "왼쪽", "오른쪽"], "가운데", ["정렬"]),
        ("use_main_image", "대표 이미지 자동 등록", "check", None, True, []),
        ("use_editor", "이지에디터에 폴더 사진 전체 등록", "check", None, True, []),
        ("close_after_save", "자동 저장 성공한 탭은 닫기", "check", None, True, []),
    ],
}
FIELD = {f[0]: f for tab in SPEC.values() for f in tab}
ALIASES = {}
for f in FIELD.values():
    for a in f[5]:
        ALIASES[a.replace(" ", "")] = f[0]
# 특수 덮어쓰기 이름
SPECIAL_ALIASES = {"재고": "_stock", "품절": "_soldout_combo", "적립금": "_point"}
for k, v in SPECIAL_ALIASES.items():
    ALIASES[k] = v


def default_settings():
    return {k: f[4] for k, f in FIELD.items()}


def load_config():
    cfg = {"photo_root": "",
           "last_input": "", "auto_save": False, "settings": default_settings()}
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            saved = json.load(f)
        s = cfg["settings"]
        s.update(saved.get("settings", {}))
        cfg.update({k: v for k, v in saved.items() if k != "settings"})
        cfg["settings"] = s
    except Exception:
        pass
    return cfg


def save_config(cfg):
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


# ================================================================ 입력 해석
MAIN_LINE = re.compile(r"^대표\s*[:：]?\s*(\S+)$")
KV_LINE = re.compile(r"^([^:：]{1,15}?)\s*[:：]\s*(.*)$")
PRICE_TAIL = re.compile(r"^(?P<sizes>.*?\S)[\s/:=~>→-]*\s(?P<price>\d{1,3}(?:,\d{3})+|\d{4,})\s*원?\s*$"
                        r"|^(?P<sizes2>.*?[^\d\s,])(?P<price2>\d{1,3}(?:,\d{3})+|\d{4,})\s*원?\s*$")
SIZE_SPLIT = re.compile(r"[\s,/·|;、\\]+")
COLOR_SPLIT = re.compile(r"\s*[,/·|;、\\]\s*")
FULLWIDTH = str.maketrans({"，": ",", "／": "/", "：": ":", "　": " ", "～": "~",
                           "｜": "|", "・": "·", "•": "·", "ㆍ": "·", "\t": " "})
NUM_TAIL = re.compile(r"^(.*?)\s*([\d,]+)\s*원?\s*$")


PRICE_ONLY = re.compile(r"^(?:가격|판매가)?\s*[:=]?\s*(\d{1,3}(?:,\d{3})+|\d{4,})\s*원?$")


def parse_line(line):
    l = line.translate(FULLWIDTH).strip()
    m = PRICE_ONLY.match(l)
    if m:  # 사이즈 없이 가격만
        return ("size", [], int(m.group(1).replace(",", "")))
    m = MAIN_LINE.match(l)
    if m:
        return ("main", m.group(1))
    m = KV_LINE.match(l)
    if m and m.group(1).replace(" ", "") in ALIASES:
        return ("kv", m.group(1).strip(), m.group(2).strip())
    if m and not re.search(r"\d{4,}|\d,\d{3}", l):
        return ("badkv", m.group(1).strip(), m.group(2).strip())
    m = PRICE_TAIL.match(l)
    if m:
        sizes_part = m.group("sizes") or m.group("sizes2")
        price = int((m.group("price") or m.group("price2")).replace(",", ""))
        sizes = [s for s in SIZE_SPLIT.split(sizes_part.strip(" /:=~>→-")) if s]
        if sizes:
            return ("size", sizes, price)
    return ("color", [c for c in COLOR_SPLIT.split(l) if c])


# ---------- 한 줄에 상품 하나 형식 ----------
# 예) 상품명, 네이비, 오트밀, 5,7,9,11 19200, 13,15,17 22400
KNOWN_NAMES = []  # 사진 폴더 이름들 (상품명 구분에 사용)
SIZE_TOK = r"(?:\d{1,3}|\d?X{1,3}[SL]|[A-Za-z]{1,4})"
GROUP_RE = re.compile(r"(?:^|(?<=[\s,]))(" + SIZE_TOK + r"(?:\s*[,/·|]\s*" + SIZE_TOK + r")*)"
                      r"\s*[:=→-]?\s+(\d{1,3}(?:,\d{3})+|\d{4,})\s*원?(?=\s*(?:[,;]|$)|\s+)")


def nospace(s):
    return re.sub(r"\s+", "", s)


def cut_known_name(head):
    """줄 앞부분에서 사진 폴더 이름과 일치하는 가장 긴 상품명을 잘라냄 → (상품명, 나머지)"""
    h = nospace(head)
    best = max((n for n in KNOWN_NAMES if n and h.startswith(nospace(n))), key=lambda n: len(nospace(n)), default=None)
    cut = len(nospace(best)) if best else 0
    if not best:  # '(기)' 같은 괄호 부분을 빼고 쓴 경우: 투픽스후드 → 투픽스후드(기)
        base = lambda n: nospace(re.sub(r"\([^)]*\)\s*$", "", n))
        cands = [n for n in KNOWN_NAMES if base(n) and h.startswith(base(n)) and base(n) != nospace(n)]
        if cands:
            best = max(cands, key=lambda n: len(base(n)))
            cut = len(base(best))
    if not best:
        return None, head
    need, i = cut, 0
    while need and i < len(head):
        if not head[i].isspace():
            need -= 1
        i += 1
    return best, head[i:]


def split_name_colors(head):
    """'상품명, 네이비, 오트밀' → ('상품명', ['네이비', '오트밀'])"""
    name, rest = cut_known_name(head)
    if not name:
        mm = re.match(r"^([^,]+?)\s*,\s*(.*)$", head)
        name, rest = (mm.group(1), mm.group(2)) if mm else (head.split()[0], " ".join(head.split()[1:]))
    rest = rest.strip(" ,;/")
    colors = [c for c in (re.split(r"\s*[,/·|]\s*", rest) if re.search(r"[,/·|]", rest) else rest.split()) if c]
    return name.strip(), colors


def parse_oneline(line):
    """한 줄 상품이면 표준 형식 줄 목록을, 아니면 None"""
    l = line.translate(FULLWIDTH).strip()
    detail = None
    m = re.search(r"[,\s]상세\s*[:：]\s*(.*)$", l)
    if m:
        detail, l = m.group(1).strip(), l[:m.start()].strip()
    groups = list(GROUP_RE.finditer(l))
    if not groups:  # '상품명, 아이보리, 19900' 처럼 사이즈 없이 가격만
        m = re.match(r"^(.*?\D)[,\s]+(\d{1,3}(?:,\d{3})+|\d{4,})\s*원?$", l)
        if not m or not m.group(1).strip(" ,;/") or PRICE_ONLY.match(l):
            return None
        name, colors = split_name_colors(m.group(1).strip(" ,;/"))
        out = [name] + ([",".join(colors)] if colors else []) + [f"가격 {int(m.group(2).replace(',', '')):,}"]
        return out + ([f"상세: {detail}"] if detail else [])
    head = l[:groups[0].start()].strip(" ,;/")
    if not head:
        return None  # 사이즈 줄(블록 형식)
    name, colors = split_name_colors(head)
    out = [name]
    if colors:
        out.append(",".join(colors))
    for g in groups:
        sizes = [s for s in re.split(r"\s*[,/·|]\s*", g.group(1)) if s]
        out.append(f"{','.join(sizes)} {int(g.group(2).replace(',', '')):,}")
    tail = l[groups[-1].end():].strip(" ,;")
    for seg in [s.strip() for s in re.split(r"\s*,\s*(?=[^,]*[:：]|대표)", tail) if s.strip()]:
        out.append(seg)
    if detail:
        out.append(f"상세: {detail}")
    return out


def split_blocks(text):
    """빈 줄로 상품을 나누고, 한 줄 상품은 각각 따로 상품으로 만듦"""
    text = text.replace("\r\n", "\n")
    blocks, cur = [], []
    for raw in text.split("\n"):
        l = raw.strip()
        if not l:
            if cur:
                blocks.append(cur)
                cur = []
            continue
        one = parse_oneline(l)
        if one:
            if cur:
                blocks.append(cur)
                cur = []
            blocks.append(one)
            continue
        cur.append(l)
    if cur:
        blocks.append(cur)
    return blocks


def match_folder(name):
    """상품명이 사진 폴더와 다르면 가장 비슷한 폴더 이름을 돌려줌 (없으면 None)"""
    if not KNOWN_NAMES or name in KNOWN_NAMES:
        return None
    ns = nospace(name).lower()
    for n in KNOWN_NAMES:
        if nospace(n).lower() == ns:
            return n
    import difflib
    best = difflib.get_close_matches(ns, [nospace(n).lower() for n in KNOWN_NAMES], n=1, cutoff=0.8)
    if best:
        return next(n for n in KNOWN_NAMES if nospace(n).lower() == best[0])
    return None


def normalize_text(text):
    out_blocks, changes = [], []
    raw_lines = [l.strip() for l in text.replace("\r\n", "\n").split("\n") if l.strip()]
    for lines in split_blocks(text):
        if lines[0] not in raw_lines:  # 한 줄 상품을 풀어 쓴 경우
            changes.append(f"한 줄 상품 인식 → {lines[0]} / " + " / ".join(lines[1:]))
        fixed = match_folder(lines[0])
        if fixed:
            changes.append(f"상품명 '{lines[0]}' → 사진 폴더 '{fixed}'")
            lines = [fixed] + lines[1:]
        out = [lines[0]]
        for l in lines[1:]:
            kind = parse_line(l)
            if kind[0] == "main":
                new = f"대표 {kind[1]}"
            elif kind[0] in ("kv", "badkv"):
                new = f"{kind[1]}: {kind[2]}"
            elif kind[0] == "size":
                new = f"{','.join(kind[1])} {kind[2]:,}"
            else:
                new = ",".join(kind[1])
            if new != l:
                changes.append(f"{l}  →  {new}")
            out.append(new)
        out_blocks.append("\n".join(out))
    return "\n\n".join(out_blocks) + ("\n" if out_blocks else ""), changes


def to_bool(v):
    return str(v).strip().lower() in ("1", "y", "yes", "true", "o", "사용", "예", "네", "on", "함", "사용함")


def parse_products(text):
    products, errors = [], []
    for lines in split_blocks(text):
        name, rest = lines[0], lines[1:]
        if not rest and ("," in name.translate(FULLWIDTH) or cut_known_name(name)[0] not in (None, name)):  # 사이즈 없이 '상품명, 색상'만
            nm, cs = split_name_colors(name.translate(FULLWIDTH).strip())
            if cs:
                name, rest = nm, [",".join(cs)]
        p = {"name": name, "colors": [], "groups": [], "main": None, "ov": {},
             "stock": {}, "input": [], "addp": []}
        for l in rest:
            kind = parse_line(l)
            if kind[0] == "main":
                p["main"] = kind[1]
            elif kind[0] == "size":
                p["groups"].append((kind[1], kind[2]))
            elif kind[0] == "color":
                p["colors"] = kind[1]
            elif kind[0] == "badkv":
                errors.append(f"[{name}] '{kind[1]}:' 은(는) 모르는 항목입니다. (입력 예시 버튼 참고) — 이 줄은 무시합니다.")
            else:
                key, val = ALIASES[kind[1].replace(" ", "")], kind[2]
                err = apply_override(p, key, val)
                if err:
                    errors.append(f"[{name}] {kind[1]}: {err}")
        set_groups(p)  # 사이즈 줄이 없어도 목록에는 남김 (오른쪽 패널에서 직접 고를 수 있게)
        products.append(p)
    return products, errors


def auto_detail(p):
    """상세 문구 자동 작성: 상품명 / 색상 / 사이즈 (한 줄씩)"""
    lines = [p["name"]]
    if p["colors"]:
        lines.append("색상 : " + ", ".join(p["colors"]))
    if p["sizes"]:
        lines.append("사이즈 : " + ", ".join(p["sizes"]))
    return "\n".join(lines)


def set_groups(p, base=None, adds=None):
    """사이즈 묶음 → 판매가(base)·사이즈 목록·추가금액. adds=[(사이즈들, 추가금액)]이면 그 값 그대로 사용"""
    if adds is not None:
        p["base"] = int(base or 0)
        p["groups"] = [(list(ss), p["base"] + int(a)) for ss, a in adds]
    else:
        p["base"] = min((pr for _, pr in p["groups"]), default=None)
    p["sizes"], p["add"] = [], {}
    for ss, pr in p["groups"]:
        for s in ss:
            if s not in p["add"]:
                p["sizes"].append(s)
            p["add"][s] = pr - p["base"]


# ---------- 사이즈 범위 고르기 (5호부터 11호까지)
SIZE_CHOICES = [str(n) for n in range(1, 30, 2)] + [str(n) for n in range(80, 171, 10)] + \
               ["XS", "S", "M", "L", "XL", "2XL", "3XL", "FREE"]
LETTER_SIZES = ["XXS", "XS", "S", "M", "L", "XL", "2XL", "3XL", "4XL"]


def SIZE_ORDER(s):
    s = str(s).upper()
    if s.isdigit():
        return int(s)
    return 1000 + (LETTER_SIZES.index(s) if s in LETTER_SIZES else 99)


def size_range(a, b, pad=False):
    """'5'~'11' → ['5','7','9','11'] · 'S'~'L' → ['S','M','L'] · '5,7,9'(b 비움) → 그대로. 실패하면 ValueError"""
    a, b = a.translate(FULLWIDTH).strip().upper().replace("호", ""), b.translate(FULLWIDTH).strip().upper().replace("호", "")
    fmt = (lambda n: f"{n:02d}" if pad and n < 10 else str(n))
    if not b or a == b or re.search(r"[\s,/·|]", a):
        out = [s for s in SIZE_SPLIT.split(a) if s]
        if not out:
            raise ValueError("시작 사이즈를 고르거나 입력해 주세요.")
        return [fmt(int(s)) if s.isdigit() else s for s in out]
    alias = {"XXL": "2XL", "XXXL": "3XL"}
    a, b = alias.get(a, a), alias.get(b, b)
    if a.isdigit() and b.isdigit():
        x, y = int(a), int(b)
        if x > y:
            x, y = y, x
        step = 10 if x >= 50 else (2 if x % 2 == y % 2 else 1)
        if (y - x) // step > 40:
            raise ValueError("범위가 너무 넓어요.")
        return [fmt(n) for n in range(x, y + 1, step)]
    if a in LETTER_SIZES and b in LETTER_SIZES:
        i, j = sorted((LETTER_SIZES.index(a), LETTER_SIZES.index(b)))
        return LETTER_SIZES[i:j + 1]
    raise ValueError(f"'{a}'부터 '{b}'까지는 범위로 만들 수 없어요. 숫자끼리 또는 S·M·L끼리 골라 주세요.")


def apply_override(p, key, val):
    ov = p["ov"]
    if key == "_stock":  # 재고: 999  /  재고: 네이비/05 10
        m = re.match(r"^(.+?)\s+(\d+)$", val)
        if m:
            p["stock"][m.group(1).replace(" ", "")] = int(m.group(2))
            ov["option_type"] = "재고옵션"
        elif val.isdigit():
            ov["option_stock"] = val
            ov["option_type"] = "재고옵션"
        else:
            return "형식: '재고: 999' 또는 '재고: 네이비/05 10'"
    elif key == "_soldout_combo":  # 품절: 오트밀/17, 보라/05
        for c in re.split(r"\s*,\s*", val):
            if c:
                p["stock"][c.replace(" ", "")] = 0
        ov["option_type"] = "재고옵션"
    elif key == "_point":  # 적립금: 3%  /  500원  /  미사용 / 사용
        v = val.replace(" ", "")
        if v in ("미사용", "사용"):
            ov["point_type"] = v
        else:
            m = re.match(r"^([\d.]+)(%|원)?$", v)
            if not m:
                return "형식: '적립금: 3%' 또는 '적립금: 500원'"
            ov.update(point_type="개별설정", point_value=m.group(1), point_unit=m.group(2) or "%")
    elif key == "ship_type":  # 배송: 무료 / 기본 / 4,000
        v = val.replace(" ", "")
        if "무료" in v:
            ov["ship_type"] = "무료 배송"
        elif "기본" in v:
            ov["ship_type"] = "기본 배송비"
        elif re.sub(r"[,원]", "", v).isdigit():
            ov["ship_type"] = "개별 배송비"
            ov["ship_price"] = re.sub(r"[,원]", "", v)
        else:
            return "형식: '배송: 무료' / '배송: 기본' / '배송: 4,000'"
    elif key == "detail_text":  # 상세: 여러 줄이면 이어 붙임
        ov[key] = (ov[key] + "\n" + val) if ov.get(key) else val
    elif key == "input_options":
        p["input"].append(val)
    elif key == "add_products":
        p["addp"].append(val)
    else:
        f = FIELD[key]
        if f[2] == "check":
            ov[key] = to_bool(val)
        elif f[2] == "combo" and val not in f[3]:
            return f"선택지 중 하나여야 합니다: {', '.join(f[3])}"
        else:
            ov[key] = val
    return None


def parse_input_options(lines):
    out = []
    for l in lines:
        l = l.strip()
        if not l:
            continue
        m = NUM_TAIL.match(l)
        if m and m.group(1):
            out.append([m.group(1).strip(), int(m.group(2).replace(",", ""))])
        else:
            out.append([l, 0])
    return out


def parse_add_products(lines):
    """'양말 흰색,검정 2,000' → ['양말', ['흰색','검정'], 2000]"""
    out = []
    for l in lines:
        l = l.translate(FULLWIDTH).strip()
        if not l:
            continue
        price = 0
        m = re.match(r"^(.*?)\s+([\d,]+)\s*원?$", l)
        if m:
            l, price = m.group(1), int(m.group(2).replace(",", ""))
        parts = l.split(None, 1)
        name = parts[0]
        vals = [v for v in re.split(r"\s*[,/]\s*", parts[1])] if len(parts) > 1 else [name]
        out.append([name, [v for v in vals if v], price])
    return out


# ================================================================ 이미지
def numkey(fn):
    stem = os.path.splitext(fn)[0]
    return int(stem) if stem.isdigit() else None


def folder_images(folder):
    files = [f for f in os.listdir(folder) if f.lower().endswith(IMG_EXT)]
    numbered = sorted([f for f in files if numkey(f) is not None], key=numkey)
    others = sorted([f for f in files if numkey(f) is None])
    return [os.path.join(folder, f) for f in numbered], [os.path.join(folder, f) for f in others]


def pick_main_image(numbered, override):
    if override:
        want = re.sub(r"\D", "", override)
        for p in numbered:
            if want and numkey(os.path.basename(p)) == int(want):
                return p
    return numbered[0] if numbered else None  # 자동 = 첫 번째 사진


# ================================================================ 페이지에 넘길 값 만들기
def num(v):
    return re.sub(r"[^\d.]", "", str(v or ""))


def build_payload(prod, s):
    """기본 설정 s(상품별 덮어쓰기 반영됨) + 상품 정보 → 페이지 입력용 dict"""
    opts = []
    if prod["colors"]:
        opts.append(["색상", prod["colors"]])
    if prod["sizes"]:
        opts.append(["사이즈", prod["sizes"]])
    split_path = lambda t: [x.strip() for x in re.split(r"\s*>\s*", t or "") if x.strip()]
    ship_code = {"기본 배송비": "10", "무료 배송": "9", "개별 배송비": "1"}[s["ship_type"]]
    sale = lambda t: (t.strip().split() + ["", ""])[:2] if t else ["", ""]
    sd, sh = sale(s["sale_start"])
    ed, eh = sale(s["sale_end"])
    input_lines = prod["input"] or s["input_options"].splitlines()
    add_lines = prod["addp"] or s["add_products"].splitlines()
    return {
        "name": prod["name"], "price": prod["base"],
        "subtitle": s["subtitle"], "subtitleColor": s["subtitle_color"] or "#000000",
        "displayPrice": num(s["display_price"]), "basisPrice": num(s["basis_price"]),
        "inven": num(s["inven"]), "soldout": "1" if s["soldout"] == "품절" else "0",
        "stdCat": split_path(s["std_category"]), "dispCat": split_path(s["disp_category"]),
        "opt": {"type": 2 if s["option_type"] == "재고옵션" else 1, "titles": opts,
                "sizeIdx": len(opts) - 1, "add": prod["add"],
                "stockDefault": num(s["option_stock"]) or "999", "stockMap": prod["stock"],
                "invenShow": "1" if s["stock_show"] == "재고노출" else "0"},
        "inputOpts": parse_input_options(input_lines),
        "addProds": parse_add_products(add_lines),
        "ship": {"deliver": "0" if s["delivery"] == "배송없음" else "1",
                 "today": "Y" if s["today_ship"] else "N", "todayTime": s["today_time"],
                 "type": ship_code, "price": num(s["ship_price"]), "freeOver": num(s["ship_free_over"]) or "0",
                 "pickup": bool(s["pickup"]), "noLocal": bool(s["no_local_fee"]),
                 "local": bool(s["local_ship"]), "area": "3" if s["local_area"] == "3권역" else "2",
                 "jeju": num(s["local_jeju"]), "nonjeju": num(s["local_nonjeju"])},
        "benefit": {"sm": {"미사용": "2", "사용": "0", "개별설정": "1"}[s["point_type"]],
                    "smValue": num(s["point_value"]), "smUnit": "won" if s["point_unit"] == "원" else "per",
                    "minQty": num(s["min_qty"]), "oneTimeMax": num(s["one_time_max"]),
                    "onePersonMax": num(s["one_person_max"]), "minOrder": num(s["min_order_price"]),
                    "bulk": bool(s["bulk_dc"]), "bulkBase": num(s["bulk_base"]),
                    "bulkBaseUnit": "gae" if s["bulk_base_unit"] == "개" else "won",
                    "bulkAmt": num(s["bulk_amount"]), "bulkAmtUnit": "per" if s["bulk_amount_unit"] == "%" else "won"},
        "etc": {"origin": s["origin"], "maker": s["maker"], "brand": s["brand"], "mfg": s["mfg_date"],
                "display": bool(s["show_display"]), "recommend": bool(s["show_main"]), "appTop": bool(s["show_app_top"]),
                "pay": [v for v, _, _ in PAY_METHODS if s.get("pay_" + v)],
                "reserve": bool(s["sale_period"]), "reserveCheck": "FIRST" if s["sale_show"] == "미리 노출" else "START",
                "sDate": sd, "sHour": sh, "eDate": ed, "eHour": eh,
                "tax": "TG02" if s["tax"] == "면세" else "TG01", "tag": s["keywords"],
                "icon": bool(s["icon_use"]), "iconNew": s["icon_new"], "iconSale": s["icon_sale"], "iconHot": s["icon_hot"],
                "customs": bool(s["customs"])},
    }


# ================================================================ 페이지 조작 JS
JS_FILL = r"""
async (P) => {
  const $ = jQuery, w = ms => new Promise(z => setTimeout(z, ms)), log = [], warn = [];
  const q = s => document.querySelector(s), nm = n => `[name="${n}"]`;
  const setv = (sel, v) => { const e = $(sel); if (!e.length) { warn.push('입력칸 없음 ' + sel); return; }
    e.val(v).trigger('input').trigger('keyup').trigger('change').trigger('blur'); };
  const radio = (n, v) => { const r = q(`[name="${n}"][value="${v}"]`); if (!r) { warn.push('선택지 없음 ' + n + '=' + v); return; }
    if (!r.checked) r.click(); if (!r.checked) { r.checked = true; $(r).trigger('change'); } };
  const check = (sel, on) => { const c = q(sel); if (!c) { warn.push('체크칸 없음 ' + sel); return; }
    if (c.checked !== !!on) c.click(); if (c.checked !== !!on) { c.checked = !!on; $(c).trigger('change'); } };
  const openRow = async prefix => {
    const d = [...document.querySelectorAll('div.btnDownWrap')].find(d =>
      (d.closest('tr')?.querySelector('th')?.innerText || '').trim().startsWith(prefix));
    if (!d) return; const det = d.closest('tr').nextElementSibling;
    if (det && getComputedStyle(det).display === 'none') { $(d).trigger('click'); await w(300); } };
  const pickPath = async (names, parts, label) => {
    for (let i = 0; i < parts.length && i < names.length; i++) {
      const s = q(nm(names[i])); let o = null;
      const same = (a, b) => a.replace(/\s/g, '') === b.replace(/\s/g, '');
      for (let t = 0; t < 30 && !o; t++) { o = [...s.options].find(o => same(o.text.trim(), parts[i])); if (!o) await w(200); }
      if (!o) throw new Error(label + ' "' + parts[i] + '" 을(를) 찾지 못했습니다. 선택지: ' +
        [...s.options].map(o => o.text.trim()).filter(t => t && !t.startsWith('-')).slice(0, 40).join(', '));
      $(s).val(o.value).trigger('change'); await w(600);
    }
    log.push(label + ': ' + parts.join(' > '));
  };

  // ---- 기본정보
  setv(nm('goodName'), P.name); setv(nm('goodPrice'), String(P.price));
  if (P.subtitle) { setv(nm('subtitle'), P.subtitle); setv(nm('subtitlecolor'), P.subtitleColor); }
  await openRow('상품가격');
  if (P.displayPrice) setv(nm('displayPrice'), P.displayPrice);
  if (P.basisPrice) setv(nm('basisPrice'), P.basisPrice);
  await openRow('재고수량');
  if (P.inven) setv(nm('inven'), P.inven);
  setv(nm('isSoldout'), P.soldout);
  if (P.stdCat.length) { await openRow('표준카테고리');
    await pickPath(['snsCategory1', 'snsCategory2', 'snsCategory3', 'snsCategory4'], P.stdCat, '표준카테고리'); }
  if (P.dispCat.length) { await openRow('전시카테고리'); radio('categorySelect', 'useSelect'); await w(300);
    await pickPath(['sCate1', 'sCate2', 'sCate3'], P.dispCat, '전시카테고리'); }

  // ---- 옵션
  const O = P.opt;
  if (!O.titles.length) { radio('useOption', '0'); log.push('옵션: 없음 (색상·사이즈 없이 판매가만)'); }
  else {
  radio('useOption', '1'); await w(300); radio('useNewOption', '1'); await w(300);
  await openRow('옵션'); radio('optionSection', '1'); radio('optionState', String(O.type)); await w(500);
  for (let i = 0; i < O.titles.length; i++) {
    if (i > 0 && !q(`[name="noTitle[${i}]"]`)) { q('#optPlus').click(); await w(500); }
    setv(`[name="noTitle[${i}]"]`, O.titles[i][0]);
    $('[name="optionValue[]"]').eq(i).val(O.titles[i][1].join(',')).trigger('keyup').trigger('change');
  }
  q('#optionSetting').click(); await w(1300);
  const fmt = n => Number(n).toLocaleString('en-US');
  if (O.type === 1) {
    const v = $(`[name="noValue[${O.sizeIdx}][]"]`), p = $(`[name="noPrice[${O.sizeIdx}][]"]`);
    v.each((i, e) => { const d = O.add[e.value]; if (d) p.eq(i).val(fmt(d)).trigger('keyup').trigger('change'); });
    log.push('일반옵션: ' + O.titles.map(t => t[0] + '(' + t[1].join(',') + ')').join(' / ') + '  추가금: ' +
      v.map((i, e) => p.eq(i).val() ? e.value + '+' + p.eq(i).val() : null).get().filter(Boolean).join(' '));
  } else {
    const two = O.titles.length === 2;
    const v1 = $('[name="oValue1[]"]'), v2 = $('[name="oValue2[]"]'), inv = $('[name="oInven[]"]'), pr = $('[name="oPrice[]"]');
    const custom = [];
    v1.each((i, e) => {
      const color = two ? e.value : '', size = two ? v2.eq(i).val() : e.value;
      const key = two ? color + '/' + size : size;
      let st = O.stockDefault;
      for (const k of [key, size, color]) if (k && O.stockMap[k] !== undefined) { st = String(O.stockMap[k]); break; }
      if (st !== O.stockDefault) custom.push(key + ' ' + st);
      inv.eq(i).val(st).trigger('keyup').trigger('change');
      pr.eq(i).val(O.add[size] ? fmt(O.add[size]) : '0').trigger('keyup').trigger('change');
    });
    radio('invenShow', O.invenShow); radio('priceState', '0');
    log.push('재고옵션: ' + v1.length + '개 조합, 기본 재고 ' + O.stockDefault + (custom.length ? ', 개별: ' + custom.join(', ') : ''));
  }
  }
  if (P.inputOpts.length) {
    radio('useInputOption', '1'); await w(400);
    for (let i = 0; i < P.inputOpts.length; i++) {
      if (!q(`[name="ioTitle[${i}]"]`)) { q('#ioAddLineBtn').click(); await w(300); }
      setv(`[name="ioTitle[${i}]"]`, P.inputOpts[i][0]); setv(`[name="ioPrice[${i}]"]`, String(P.inputOpts[i][1]));
    }
    log.push('입력옵션: ' + P.inputOpts.map(x => x[0] + (x[1] ? '(+' + fmt(x[1]) + ')' : '')).join(', '));
  } else radio('useInputOption', '0');
  if (P.addProds.length) {
    radio('useAddNormalOption', '1'); await w(400);
    for (let i = 0; i < P.addProds.length; i++) {
      const [title, vals, price] = P.addProds[i];
      if (!q(`[name="addnoTitle[${i}]"]`)) { q('#addnoAddLineBtn').click(); await w(500); }
      setv(`[name="addnoTitle[${i}]"]`, title);
      for (let j = 0; j < vals.length; j++) {
        if (!q(`[name="addnoValue[${i}][${j}]"]`)) { document.querySelectorAll('.addnoAddValueBtn')[i].click(); await w(300); }
        setv(`[name="addnoValue[${i}][${j}]"]`, vals[j]); setv(`[name="addnoInven[${i}][${j}]"]`, '999');
        setv(`[name="addnoPrice[${i}][${j}]"]`, String(price));
      }
    }
    log.push('추가상품: ' + P.addProds.map(x => x[0] + '(' + x[1].join(',') + ' ' + fmt(x[2]) + ')').join(', '));
  } else radio('useAddNormalOption', '0');

  // ---- 배송
  const S = P.ship;
  await openRow('배송설정');
  radio('isDeliveryPrice', S.deliver); radio('isTodayShipUse', S.today);
  if (S.today === 'Y') { await w(200); setv(nm('todayShipTime'), S.todayTime + ':00:00'); }
  // '직접 수령'을 바꾸면 배송비 선택이 초기화되므로 먼저 처리
  check(nm('isShopAddr'), S.pickup); await w(300);
  radio('defaults', S.type); await w(400);
  if (S.type === '1') { setv(nm('eDeliBPrice'), S.price); setv(nm('eDeliFPrice'), S.freeOver); }
  if (q(`[name="defaults"][value="${S.type}"]`) && !q(`[name="defaults"][value="${S.type}"]`).checked)
    warn.push('배송비 선택이 적용되지 않았습니다 (직접 수령 설정 확인)');
  check(nm('addShip'), S.noLocal); check(nm('goodLocalShipUse'), S.local);
  if (S.local) { await w(200); radio('goodLocalAreaType', S.area); await w(200);
    setv(nm('goodLocalAreaJeju'), S.jeju); if (S.area === '3') setv(nm('goodLocalAreaNonJeju'), S.nonjeju); }
  log.push('배송: ' + (S.deliver === '0' ? '배송없음' : ({ '10': '기본 배송비', '9': '무료 배송', '1': '개별 ' + S.price + '원' })[S.type]) +
    (S.today === 'Y' ? ', 오늘출발 ' + S.todayTime + '시' : '') + (S.local ? ', 도서산간 개별' : ''));

  // ---- 혜택
  const B = P.benefit;
  await openRow('구매조건');
  radio('isSmUse', B.sm); await w(200);
  if (B.sm === '1') { setv(nm('goodSmValue'), B.smValue); setv(nm('smType'), B.smUnit); }
  radio('buyDC', B.bulk ? 'y' : 'n'); await w(400);
  if (B.bulk) {  // 단위를 바꾸면 금액칸이 비워지므로 단위 먼저
    setv(nm('buyDCtype1'), B.bulkBaseUnit); setv(nm('buyDCpayType1'), B.bulkAmtUnit); await w(200);
    setv('[name="buyDCset1[]"]', B.bulkBase); setv('[name="buyDCset2[]"]', B.bulkAmt);
    log.push('다량 할인: ' + B.bulkBase + (B.bulkBaseUnit === 'gae' ? '개' : '원') + ' 이상 ' + B.bulkAmt + (B.bulkAmtUnit === 'per' ? '%' : '원') + ' 할인');
  }
  if (B.sm === '1') log.push('적립금: 개별 ' + B.smValue + (B.smUnit === 'per' ? '%' : '원'));
  setv(nm('limitCount_min'), B.minQty);
  check(nm('oneTime'), !!B.oneTimeMax); if (B.oneTimeMax) setv(nm('oneTimeMax'), B.oneTimeMax);
  check(nm('onePerson'), !!B.onePersonMax); if (B.onePersonMax) setv(nm('limitCount_max'), B.onePersonMax);
  setv(nm('minOrderPrice'), B.minOrder);

  // ---- 기타정보
  const E = P.etc;
  await openRow('원산지');
  setv(nm('orign'), E.origin); setv(nm('maker'), E.maker); setv(nm('brand'), E.brand); setv(nm('manufactureDate'), E.mfg);
  await openRow('전시여부');
  check(nm('isDisplay'), E.display); check(nm('isRecommend'), E.recommend); check(nm('goodsft'), E.appTop);
  await openRow('결제수단');
  document.querySelectorAll('[name="enablePayMethod[]"]').forEach(c => check(`[name="enablePayMethod[]"][value="${c.value}"]`, E.pay.includes(c.value)));
  await openRow('판매기간');
  radio('isReserve', E.reserve ? '1' : '0'); await w(200);
  if (E.reserve) { radio('reserveCheck', E.reserveCheck);
    if (E.sDate) setv(nm('sDate'), E.sDate); if (E.sHour) setv(nm('sDateHour'), E.sHour);
    if (E.eDate) setv(nm('eDate'), E.eDate); if (E.eHour) setv(nm('eDateHour'), E.eHour); }
  await openRow('과세여부'); radio('taxType', E.tax);
  await openRow('검색키워드'); setv(nm('tag'), E.tag);
  await openRow('개인 통관'); radio('cusNum', E.customs ? '1' : '0');
  await openRow('상품 아이콘');
  radio('iconuse', E.icon ? '1' : '0'); await w(200);
  if (E.icon) {
    for (const [k, v] of [['new', E.iconNew], ['sale', E.iconSale], ['hot', E.iconHot]]) {
      radio('icon' + k, v === '0' ? '0' : '1'); if (v !== '0') radio('icon_' + k, k + v);
    }
  }
  const extra = [];
  if (E.origin || E.maker || E.brand) extra.push('원산지/제조사/브랜드');
  if (E.tag) extra.push('키워드 ' + E.tag);
  if (E.reserve) extra.push('판매기간');
  if (E.icon) extra.push('아이콘');
  if (extra.length) log.push('기타: ' + extra.join(', '));
  return { log, warn };
}
"""


# ================================================================ 자동화 본체
class Runner(threading.Thread):
    """브라우저를 한 번만 띄워 두고 작업이 들어올 때마다 이어서 처리 ([브라우저 닫기] 전까지 로그인 유지)"""

    def __init__(self, log, cfg, on_job_done):
        super().__init__(daemon=True)
        self.log, self.cfg, self.on_job_done = log, cfg, on_job_done
        self.jobs = queue.Queue()
        self.ctx = None
        self._ctx_closed = True
        self.closed = False

    def submit(self, job):
        self.jobs.put(job)

    def stop(self):
        self.jobs.put(None)

    def wait_login(self, page):
        page.goto(regist_url(self.cfg))
        if "gregist2" not in page.url:
            page.wait_for_timeout(1500)
            page.goto(regist_url(self.cfg))
        try:
            page.wait_for_selector('[name=goodName]', state="attached", timeout=8000)
            return True
        except Exception:
            self.log("▶ 블로그페이 로그인이 필요합니다. 열린 크롬 창에서 로그인해 주세요. (최대 10분 대기)")
        for _ in range(60):
            page.wait_for_timeout(10000)
            try:
                if "login" in page.url.lower() or page.locator('input[type=password]').count() > 0:
                    continue
                if page.locator('[name=goodName]').count() == 0:
                    page.goto(regist_url(self.cfg))
                    page.wait_for_timeout(2000)
                if page.locator('[name=goodName]').count() > 0:
                    self.log("  로그인 확인됨")
                    return True
            except Exception:
                pass
        return False

    # -------------------------------------------------- 상품정보제공고시 (팝업)
    def fill_notice(self, page, s):
        page.evaluate("""() => { const d=[...document.querySelectorAll('div.btnDownWrap')].find(d=>(d.closest('tr')?.querySelector('th')?.innerText||'').trim().startsWith('상품정보제공고시'));
            if(d){const det=d.closest('tr').nextElementSibling; if(det&&getComputedStyle(det).display==='none') jQuery(d).trigger('click');}
            const r=document.querySelector('[name=template][value="1"]'); if(r&&!r.checked) r.click(); }""")
        page.wait_for_timeout(500)
        with page.expect_popup() as pi:
            page.click('#registTemplate')
        pop = pi.value
        pop.on("dialog", lambda d: (self.log(f"  (고시 팝업: {d.message})"), d.accept()))
        pop.wait_for_load_state()
        pop.wait_for_selector('select[name=categoryNo]')
        cat_no = str(NOTICE_CATS.index(s["notice_cat"]) + 1)
        if pop.eval_on_selector('select[name=categoryNo]', 'e=>e.value') != cat_no:
            pop.select_option('select[name=categoryNo]', cat_no)
            pop.wait_for_timeout(1200)
        if s["notice_all_ref"]:
            box = pop.locator('[name=allFillRefer]')
            if box.count() and not box.is_checked():
                box.check()
                pop.wait_for_timeout(400)
        elif s["notice_cat"] == "의류":
            for name, key in [("material", "notice_material"), ("color", "notice_color"), ("size", "notice_size"),
                              ("manufacturer", "notice_maker"), ("manufactureCountry", "notice_country"),
                              ("help", "notice_care"), ("contact", "notice_contact")]:
                loc = pop.locator(f'[name={name}]')
                if loc.count():
                    loc.first.fill(s[key] or "상품 상세페이지 참조")
        else:
            raise RuntimeError("의류 외 상품군은 '모든 항목 상세페이지 참조'를 켜 주세요.")
        pop.click('#registBtn')
        try:
            pop.wait_for_event("close", timeout=15000)
        except Exception:
            raise RuntimeError("상품정보제공고시 저장이 끝나지 않았습니다. (빈 항목이 있는지 확인)")
        no = page.eval_on_selector('#goodsTemplateNo', 'e=>e.value')
        if not no:
            raise RuntimeError("상품정보제공고시가 상품에 연결되지 않았습니다.")
        self.log(f"  상품정보제공고시: {s['notice_cat']} 등록")

    # -------------------------------------------------- 이지에디터
    def add_editor_text(self, ed, text, align="가운데"):
        """이지에디터 [텍스트] 상자를 추가하고 문구 입력 (줄바꿈 유지) 후 정렬"""
        before = ed.locator('.component-text:visible').count()
        ed.click('#component-add-text')
        ed.wait_for_function("(n) => [...document.querySelectorAll('.component-text')].filter(e => e.offsetParent).length > n",
                             arg=before, timeout=10000)
        box = ed.locator('.component-text:visible').last
        box.click()
        ed.wait_for_timeout(300)
        for i, line in enumerate(text.split("\n")):
            if i:
                ed.keyboard.press("Enter")
            if line:
                ed.keyboard.insert_text(line)
        ed.wait_for_timeout(300)
        btn = {"가운데": "#alignCenter", "왼쪽": "#alignLeft", "오른쪽": "#alignRight"}.get(align, "#alignCenter")
        try:
            ed.keyboard.press("Control+A")  # 이 텍스트 상자 안의 글자만 선택됨
            ed.wait_for_timeout(200)
            ed.click(btn, timeout=5000)
            ed.wait_for_timeout(300)
        except Exception:
            self.log("  ⚠ 상세 문구 정렬 버튼을 누르지 못했습니다 (문구는 입력됨)")
        self.log(f"  상세 문구({align} 정렬): {text.splitlines()[0][:30]}{'…' if len(text) > 30 else ''}")

    def ensure_easy_editor(self, page):
        """상품설명이 '기본에디터'로 되어 있으면 이지에디터 버튼이 숨겨지므로 '이지에디터'로 바꿈"""
        switched = page.evaluate("""() => {
            const d = [...document.querySelectorAll('div.btnDownWrap')].find(d =>
                (d.closest('tr')?.querySelector('th')?.innerText || '').trim().startsWith('상품설명'));
            if (d) { const det = d.closest('tr').nextElementSibling;
                     if (det && getComputedStyle(det).display === 'none') jQuery(d).trigger('click'); }
            const r = document.querySelector('#ch_editor2') || document.querySelector('[name=ch_editor][value="2"]');
            if (!r || r.checked) return false;
            const c = window.confirm; window.confirm = () => true;  // '에디터를 바꾸면…' 확인창은 '예'
            try { r.click(); if (!r.checked) { r.checked = true; jQuery(r).trigger('change'); } }
            finally { window.confirm = c; }
            return true; }""")
        if switched:
            self.log("  상품설명 에디터: 기본에디터 → 이지에디터로 바꿨습니다")
        try:
            page.wait_for_selector('#easyRegistBtn', state="visible", timeout=10000)
        except Exception:
            raise RuntimeError("이지에디터 버튼이 보이지 않습니다. 상품설명 칸에서 '이지에디터'가 선택돼 있는지 확인해 주세요.")

    def fill_editor(self, page, all_imgs, text="", text_pos="사진 위", text_align="가운데"):
        self.ensure_easy_editor(page)
        page.locator('#easyRegistBtn').scroll_into_view_if_needed()
        with page.expect_popup() as pi:
            page.click('#easyRegistBtn')
        ed = pi.value
        ed.on("dialog", lambda d: (self.log(f"  (에디터: {d.message})"), d.accept()))
        ed.wait_for_load_state()
        ed.wait_for_selector('#component-add-img', timeout=30000)
        if text and text_pos == "사진 위":
            self.add_editor_text(ed, text, text_align)
        if not all_imgs:
            ed.click('#call')
            page.wait_for_timeout(1500)
            return
        ed.click('#component-add-img')
        ed.click('#layerPop li[data-type="normal"] a.frame-box')
        with ed.expect_file_chooser() as fc:
            ed.click('#imgConfirm')
        fc.value.set_files(all_imgs)
        self.log(f"  이지에디터 업로드 중… ({len(all_imgs)}장)")
        ed.wait_for_selector('#imgSortbtnModal', state="visible", timeout=300000)
        try:
            ed.wait_for_function(
                "(n) => [...document.querySelectorAll('*')].filter(e => e.children.length === 0 && /^이미지\\d+$/.test(e.textContent.trim())).length >= n",
                arg=len(all_imgs), timeout=120000)
        except Exception:
            self.log("  (순서변경 목록 확인 시간 초과 — 계속 진행)")
        ed.wait_for_timeout(1000)
        ed.click('#imgSortbtnModal')
        ed.wait_for_function(
            "(n) => [...document.querySelectorAll('[class*=component-img] img')].filter(i => i.naturalWidth > 0).length >= n",
            arg=len(all_imgs), timeout=300000)
        ed.wait_for_timeout(800)
        if text and text_pos == "사진 아래":
            self.add_editor_text(ed, text, text_align)
        ed.click('#call')
        page.wait_for_function(
            "(n) => { const d = document.querySelector('#goodContentDetail'); return d && d.querySelectorAll('img').length >= n; }",
            arg=len(all_imgs), timeout=120000)
        self.log(f"  이지에디터: {len(all_imgs)}장 등록 (마지막: {os.path.basename(all_imgs[-1])})")

    # -------------------------------------------------- 저장
    def save(self, page, alerts):
        before = len(alerts)
        page.locator('#registBtn').scroll_into_view_if_needed()
        page.click('#registBtn')
        for _ in range(120):  # 최대 60초
            page.wait_for_timeout(500)
            try:
                if page.locator('#successModal').is_visible():
                    return True, ""
            except Exception:
                pass
            if len(alerts) > before:
                page.wait_for_timeout(1500)
                if page.locator('#successModal').is_visible():
                    return True, ""
                return False, alerts[-1]
        return False, "저장 결과를 확인하지 못했습니다(시간 초과)."

    # -------------------------------------------------- 상품 1개
    def fill_product(self, prod, s, auto_save):
        name = prod["name"]
        folder = os.path.join(self.cfg["photo_root"], name)
        need_photos = s["use_main_image"] or s["use_editor"]
        if need_photos and not os.path.isdir(folder):
            alt = match_folder(name)
            if alt:
                folder = os.path.join(self.cfg["photo_root"], alt)
                self.log(f"  사진 폴더: '{alt}' 사용")
        numbered, others = ([], [])
        if need_photos:
            if not os.path.isdir(folder):
                raise RuntimeError(f"사진 폴더가 없습니다: {folder}")
            numbered, others = folder_images(folder)
        all_imgs = numbered + others
        big = [p for p in all_imgs if os.path.getsize(p) > MAX_FILE_BYTES]
        if big:
            self.log(f"  ⚠ 10MB 넘는 사진 제외: {', '.join(os.path.basename(b) for b in big)}")
            all_imgs = [p for p in all_imgs if p not in big]

        page = self.ctx.new_page()
        alerts = []

        def on_dialog(d):
            # 페이지를 열 때 뜨는 '이전 작성 내용 불러오기'는 취소, 알림창은 기록
            if d.type == "alert":
                alerts.append(d.message)
                self.log(f"  (알림창: {d.message})")
            d.dismiss()
        page.on("dialog", on_dialog)
        page.goto(regist_url(self.cfg))
        page.wait_for_selector('[name=goodName]', state="attached", timeout=30000)
        page.wait_for_function("() => window.jQuery !== undefined")
        page.wait_for_timeout(500)

        res = page.evaluate(JS_FILL, build_payload(prod, s))
        self.log(f"  상품명·판매가: {name} / {prod['base']:,}원")
        for l in res["log"]:
            self.log("  " + l)
        for wmsg in res["warn"]:
            self.log("  ⚠ " + wmsg)

        if s["notice_use"]:
            self.fill_notice(page, s)

        if s["use_main_image"]:
            main = pick_main_image(numbered, prod["main"])
            if main:
                page.set_input_files('input[name="goodImg[]"]', main)
                page.wait_for_function("() => document.querySelectorAll('[name=\"image_sort[]\"]').length > 0", timeout=60000)
                self.log(f"  대표 이미지: {os.path.basename(main)}")
        detail = (s.get("detail_text") or "").strip()
        imgs_for_editor = all_imgs if s["use_editor"] else []
        if imgs_for_editor or detail:
            self.fill_editor(page, imgs_for_editor, detail, s.get("detail_pos", "사진 위"), s.get("detail_align", "가운데"))

        if auto_save:
            ok, msg = self.save(page, alerts)
            if not ok:
                raise RuntimeError(f"저장 실패 — {msg} (탭은 그대로 두었으니 고쳐서 직접 저장하세요)")
            self.log("  ✔ 블로그페이 저장 완료")
            if s["close_after_save"]:
                page.close()
        else:
            page.locator('#registBtn').scroll_into_view_if_needed()

    def _ensure_browser(self, p):
        if self.ctx is not None and not self._ctx_closed:
            return
        self.log("브라우저를 다시 엽니다. (로그인이 필요할 수 있습니다)" if self.ctx else "브라우저를 엽니다…")
        self._ctx_closed = False
        opts = dict(headless=False, no_viewport=True, args=["--start-maximized"])
        use_bundled = os.path.exists(os.path.join(APP_DIR, "use_chromium.txt"))
        try:
            if use_bundled:
                raise RuntimeError("bundled")
            self.ctx = p.chromium.launch_persistent_context(PROFILE_DIR, channel="chrome", **opts)
        except Exception as e:
            if not use_bundled:
                self.log(f"  (크롬을 열 수 없어 전용 브라우저로 실행합니다: {str(e).splitlines()[0][:60]})")
            self.ctx = p.chromium.launch_persistent_context(PROFILE_DIR, **opts)
        self.ctx.on("close", lambda _: setattr(self, "_ctx_closed", True))

    def _control_page(self):
        ctrl = getattr(self, "_ctrl", None)
        if ctrl is not None and not ctrl.is_closed() and ctrl.context is self.ctx:
            return ctrl
        pages = [pg for pg in self.ctx.pages if not pg.is_closed()]
        fresh = ctrl is None or ctrl.context is not self.ctx
        self._ctrl = pages[0] if (pages and fresh) else self.ctx.new_page()
        self._ctrl.on("dialog", lambda d: d.dismiss())
        return self._ctrl

    def _do_job(self, p, job):
        products, settings, auto_save = job
        self._ensure_browser(p)
        if not self.wait_login(self._control_page()):
            self.log("✖ 로그인 확인 실패. 로그인 후 [자동 입력 시작]을 다시 눌러 주세요.")
            return
        self.log(f"자동 저장: {'켜짐 — 블로그페이 저장까지 진행' if auto_save else '꺼짐 — 저장 직전에 멈춤'}")
        ok, fail = [], []
        for i, prod in enumerate(products, 1):
            self.log(f"\n[{i}/{len(products)}] {prod['name']}")
            s = dict(settings)
            s.update(prod["ov"])
            if prod["ov"]:
                short = lambda v: (str(v).replace("\n", " ")[:25] + "…") if len(str(v)) > 25 else str(v).replace("\n", " ")
                self.log("  상품별 설정: " + ", ".join(f"{FIELD[k][1].split('(')[0].strip()}={short(v)}" for k, v in prod["ov"].items()))
            try:
                self.fill_product(prod, s, auto_save)
                ok.append(prod["name"])
            except Exception as e:
                fail.append(prod["name"])
                self.log(f"  ✖ 실패: {e}")
        self.log("\n========================================")
        self.log(f"완료 {len(ok)}개 / 실패 {len(fail)}개")
        if fail:
            self.log("실패: " + ", ".join(fail))
        if not auto_save:
            self.log("각 탭을 확인한 뒤 [저장]을 직접 눌러 주세요. 저장한 탭은 닫아도 됩니다.")
        self.log("다음 상품은 새로 붙여넣고 [자동 입력 시작]을 누르면 같은 브라우저에서 이어서 진행됩니다.")

    def run(self):
        with sync_playwright() as p:
            while True:
                job = self.jobs.get()
                if job is None:
                    break
                try:
                    self._do_job(p, job)
                except Exception as e:
                    self.log(f"✖ 오류: {e}")
                finally:
                    self.on_job_done()
            try:
                if self.ctx is not None and not self._ctx_closed:
                    self.ctx.close()
            except Exception:
                pass
        self.closed = True
        self.log("브라우저를 닫았습니다.")


# ================================================================ 자동 업데이트
def _ver_tuple(v):
    return tuple(int(x) for x in re.findall(r"\d+", str(v))[:4]) or (0,)


def update_repo(cfg):
    return (cfg.get("update_repo") or UPDATE_REPO or "").strip().strip("/")


def _raw_url(repo, path):
    import time
    return f"https://raw.githubusercontent.com/{repo}/main/{path}?t={int(time.time())}"


def _fetch(url, timeout=10):
    import urllib.request
    req = urllib.request.Request(url, headers={"User-Agent": "blogpay-auto", "Cache-Control": "no-cache"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def check_update(cfg):
    """새 버전이 있으면 version.json 내용을, 없으면 None"""
    repo = update_repo(cfg)
    if not repo:
        return None
    data = json.loads(_fetch(_raw_url(repo, "version.json"), timeout=6).decode("utf-8"))
    if _ver_tuple(data.get("version")) > _ver_tuple(APP_VERSION):
        return data
    return None


def apply_update(cfg, data, log=print):
    """파일을 모두 받아 검증한 뒤에만 교체 (중간에 실패하면 아무것도 바꾸지 않음)"""
    import hashlib
    import shutil
    repo = update_repo(cfg)
    files = data.get("files") or {f: "" for f in UPDATE_FILES_DEFAULT}
    got = {}
    for name, sha in files.items():
        if ".." in name or ":" in name or name.startswith(("/", "\\")):
            raise RuntimeError(f"잘못된 파일 이름: {name}")
        body = _fetch(_raw_url(repo, name), timeout=30)
        if sha and hashlib.sha256(body).hexdigest() != sha:
            raise RuntimeError(f"{name} 파일이 손상되었습니다 (다시 시도해 주세요)")
        if name.endswith(".py"):
            compile(body.decode("utf-8"), name, "exec")  # 문법 오류 있는 파일은 거부
        got[name] = body
    backup = os.path.join(APP_DIR, "backup", f"v{APP_VERSION}")
    os.makedirs(backup, exist_ok=True)
    for name, body in got.items():
        dst = os.path.join(APP_DIR, name)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        if os.path.exists(dst):
            shutil.copy2(dst, os.path.join(backup, os.path.basename(name)))
        tmp = dst + ".new"
        with open(tmp, "wb") as f:
            f.write(body)
        os.replace(tmp, dst)
        log(f"  업데이트: {name}")
    return list(got)


# ================================================================ 화면
try:
    import sv_ttk  # Windows 11 스타일 테마 (setup.bat 에서 설치)
except Exception:
    sv_ttk = None

FONT = "맑은 고딕"
PALETTE = {
    "light": {"bg": "#fafafa", "panel": "#ffffff", "text_bg": "#ffffff", "text_fg": "#1b1b1b", "muted": "#6b6b6b",
              "accent": "#0067c0", "head_bg": "#0067c0", "head_fg": "#ffffff", "border": "#d6d6d6", "ok": "#0f7b0f"},
    "dark": {"bg": "#1c1c1c", "panel": "#2b2b2b", "text_bg": "#272727", "text_fg": "#f0f0f0", "muted": "#a0a0a0",
             "accent": "#4cc2ff", "head_bg": "#202a33", "head_fg": "#ffffff", "border": "#3a3a3a", "ok": "#6ccb5f"},
}


PALETTE["simple"] = PALETTE["light"]
THEME_NAMES = {"light": "라이트", "dark": "다크", "simple": "가볍게 (빠름)"}


class ScrollFrame(ttk.Frame):
    def __init__(self, parent):
        super().__init__(parent)
        self.canvas = tk.Canvas(self, highlightthickness=0, bd=0, yscrollincrement=24)
        bar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.inner = ttk.Frame(self.canvas, padding=(18, 14))
        self.inner.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.canvas.configure(yscrollcommand=bar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        bar.pack(side="right", fill="y")
        self.canvas.bind("<Enter>", lambda e: self.canvas.bind_all(
            "<MouseWheel>", lambda ev: self.canvas.yview_scroll(int(-ev.delta / 120) * 2, "units")))
        self.canvas.bind("<Leave>", lambda e: self.canvas.unbind_all("<MouseWheel>"))


class App:
    def __init__(self, root):
        self.root = root
        self.cfg = load_config()
        self.q = queue.Queue()
        self.runner = None
        self.vars = {}
        self.texts = []          # 테마 색을 직접 입혀야 하는 tk.Text 들
        self.canvases = []
        self.extras = {}         # 상품별 선택값: {상품명: {detail, align, pos, main, sz}}
        self.cur_groups, self.pad_sizes = [], False
        self.products = []
        self.current = None
        self._refresh_job = None
        self._last_text = None
        self.lazy_tabs = {}      # 아직 안 만든 기본 설정 탭: {탭 프레임: (이름, 항목)}
        self.theme = self.cfg.get("theme", "light")
        if sv_ttk is None:
            self.theme = "simple"
        root.title("블로그페이 상품 자동 등록")
        root.geometry("1180x900")
        root.minsize(1000, 720)
        self.style = ttk.Style()
        self.apply_theme(self.theme, first=True)

        # ---- 상단 머리글
        self.header = tk.Frame(root, height=58)
        self.header.pack(fill="x")
        self.h_title = tk.Label(self.header, text="블로그페이 상품 자동 등록", font=(FONT, 15, "bold"))
        self.h_title.pack(side="left", padx=(20, 10), pady=12)
        self.h_sub = tk.Label(self.header, text="붙여넣기 → 확인 → 자동 등록", font=(FONT, 10))
        self.h_sub.pack(side="left", pady=12)
        self.theme_var = tk.StringVar(value=self.theme)
        self.theme_btn = ttk.Menubutton(self.header, text="테마 ▾")
        tm = tk.Menu(self.theme_btn, tearoff=0)
        for key, label in THEME_NAMES.items():
            tm.add_radiobutton(label=label, value=key, variable=self.theme_var,
                               command=lambda k=key: self.set_theme(k),
                               state="normal" if (sv_ttk is not None or key == "simple") else "disabled")
        self.theme_btn["menu"] = tm
        self.theme_btn.pack(side="right", padx=(6, 16))
        ttk.Button(self.header, text="업데이트 확인", command=lambda: self.check_update(manual=True)).pack(side="right")
        self.h_ver = tk.Label(self.header, text=f"v{APP_VERSION}", font=(FONT, 9))
        self.h_ver.pack(side="right", padx=10)

        self.nb = nb = ttk.Notebook(root)
        nb.pack(fill="both", expand=True, padx=12, pady=(10, 12))
        nb.add(self._build_main(nb), text="   상품 입력   ")
        for tab, fields in SPEC.items():  # 기본 설정 탭은 처음 열 때 만듦 (시작이 빨라짐)
            holder = ttk.Frame(nb)
            self.lazy_tabs[str(holder)] = (holder, tab, fields)
            nb.add(holder, text=f"  {tab}  ")
        nb.bind("<<NotebookTabChanged>>", lambda e: self.build_lazy_tab())
        self.paint()
        self.refresh_names()
        self.refresh_products()
        root.after(200, self.drain)
        root.protocol("WM_DELETE_WINDOW", self.on_exit)
        if sv_ttk is None:
            self.log("※ 새 테마를 쓰려면 setup.bat 을 한 번 더 실행해 주세요. (지금은 기본 테마)")
        if not shop_id_of(self.shop.get()):
            self.log("▶ 먼저 위쪽 '쇼핑몰 아이디'에 블로그페이 아이디를 넣어 주세요. (주소 xxx.shop.blogpay.co.kr 의 xxx)")
        if not os.path.isdir(self.folder.get().strip()):
            self.log("▶ 먼저 위쪽 [찾기]로 사진 폴더(상품별 폴더가 들어 있는 곳)를 선택해 주세요.")
        if update_repo(self.cfg):
            root.after(1500, lambda: self.check_update(manual=False))

    # ================================================= 테마
    def apply_theme(self, name, first=False):
        self.theme = name
        if name != "simple" and sv_ttk is not None:
            sv_ttk.set_theme(name)
        else:  # 가벼운 기본 테마 (Windows 기본 모양 — 가장 빠름)
            try:
                self.style.theme_use("vista")
            except Exception:
                self.style.theme_use("clam")
            p = PALETTE[name]
            self.style.configure(".", background=p["bg"], foreground=p["text_fg"], fieldbackground=p["text_bg"])
            self.style.configure("TNotebook", background=p["bg"])
            self.style.configure("TNotebook.Tab", padding=(14, 7))
            self.style.map("TNotebook.Tab", background=[("selected", p["panel"])])
            self.style.configure("Accent.TButton", background=p["accent"], foreground="#ffffff")
            for st in ("TFrame", "TLabel", "TLabelframe", "TLabelframe.Label", "TCheckbutton", "TRadiobutton",
                       "TPanedwindow", "Muted.TLabel", "Title.TLabel", "Sel.TLabel", "Switch.TCheckbutton"):
                self.style.configure(st, background=p["bg"], foreground=p["text_fg"])
        for st in (".", "TLabel", "TButton", "TCheckbutton", "TRadiobutton", "TLabelframe.Label", "TNotebook.Tab", "Treeview", "Treeview.Heading"):
            self.style.configure(st, font=(FONT, 10))
        self.style.configure("Treeview", rowheight=28)
        self.style.configure("Big.Accent.TButton", font=(FONT, 11, "bold"), padding=(18, 8))
        self.style.configure("Muted.TLabel", foreground=PALETTE[name]["muted"], font=(FONT, 9))
        self.style.configure("Title.TLabel", font=(FONT, 12, "bold"))
        self.style.configure("Sel.TLabel", foreground=PALETTE[name]["accent"], font=(FONT, 11, "bold"))
        if not first:
            self.paint()

    def paint(self):
        p = PALETTE[self.theme]
        bg = self.style.lookup("TFrame", "background") or p["bg"]
        self.root.configure(bg=bg)
        for w in (self.header, self.h_title, self.h_sub):
            w.configure(bg=p["head_bg"], fg=p["head_fg"]) if w is not self.header else w.configure(bg=p["head_bg"])
        for t in self.texts:
            kw = dict(bg=p["text_bg"], fg=p["text_fg"], relief="flat",
                      highlightthickness=1, highlightbackground=p["border"], highlightcolor=p["accent"],
                      selectbackground=p["accent"], selectforeground="#ffffff")
            if not isinstance(t, tk.Listbox):
                kw.update(insertbackground=p["text_fg"], padx=8, pady=6)
            t.configure(**kw)
        for c in self.canvases:
            c.configure(bg=bg)
        self.h_ver.configure(bg=p["head_bg"], fg=p["head_fg"])
        if hasattr(self, "tree"):
            self.tree.tag_configure("has", foreground=p["ok"])

    def set_theme(self, name):
        if name == self.theme:
            return
        if "simple" in (name, self.theme) and sv_ttk is not None:
            # 가벼운 테마 ↔ 새 테마 전환은 다시 시작해야 깔끔하게 적용됨
            self.cfg["theme"] = name
            save_config(self.cfg)
            if self.runner and self.runner.is_alive():
                self.theme_var.set(self.theme)
                messagebox.showinfo("테마", "다음에 프로그램을 켤 때 적용됩니다.\n(자동 입력 브라우저가 열려 있어 지금은 다시 시작하지 않아요)")
                return
            if messagebox.askyesno("테마", f"'{THEME_NAMES[name]}' 테마는 프로그램을 다시 시작하면 적용됩니다.\n지금 다시 시작할까요?"):
                self.restart()
            else:
                self.theme_var.set(self.theme)
            return
        self.apply_theme(name)
        self.cfg["theme"] = self.theme
        save_config(self.cfg)

    # ================================================= 자동 업데이트
    def check_update(self, manual=False):
        if not update_repo(self.cfg):
            if manual:
                messagebox.showinfo("업데이트", "업데이트 저장소가 아직 설정되지 않았습니다.")
            return

        def work():
            try:
                data = check_update(self.cfg)
            except Exception as e:
                if manual:
                    self.root.after(0, lambda: messagebox.showwarning("업데이트", f"업데이트 정보를 확인하지 못했습니다.\n{e}"))
                return
            if data:
                self.root.after(0, lambda: self.offer_update(data))
            elif manual:
                self.root.after(0, lambda: messagebox.showinfo("업데이트", f"최신 버전입니다. (v{APP_VERSION})"))
        threading.Thread(target=work, daemon=True).start()

    def offer_update(self, data):
        notes = (data.get("notes") or "").strip()
        if not messagebox.askyesno("새 버전이 있습니다",
                                   f"새 버전 v{data.get('version')} 이(가) 있습니다. (지금 v{APP_VERSION})\n\n"
                                   f"{notes}\n\n지금 업데이트할까요? (프로그램이 다시 시작됩니다)"):
            return
        if self.runner and self.runner.is_alive():
            messagebox.showinfo("업데이트", "자동 입력 브라우저가 열려 있습니다.\n[브라우저 닫기]를 누른 뒤 [업데이트 확인]을 다시 눌러 주세요.")
            return
        self.log(f"\n업데이트 v{data.get('version')} 받는 중…")

        def work():
            try:
                apply_update(self.cfg, data, self.log)
            except Exception as e:
                self.root.after(0, lambda: messagebox.showerror("업데이트 실패", f"{e}\n\n기존 버전은 그대로 유지됩니다."))
                return
            self.root.after(0, self.restart)
        threading.Thread(target=work, daemon=True).start()

    def restart(self):
        try:
            self.cfg["settings"] = self.collect_settings()
            save_config(self.cfg)
        except Exception:
            pass
        import subprocess
        subprocess.Popen([sys.executable, os.path.join(APP_DIR, "blogpay_auto.py")], cwd=APP_DIR)
        self.root.destroy()

    def make_text(self, parent, **kw):
        t = tk.Text(parent, font=(FONT, kw.pop("size", 11)), wrap="word", undo=True, **kw)
        self.texts.append(t)
        return t

    # ================================================= 상품 입력 탭
    def _build_main(self, nb):
        frm = ttk.Frame(nb, padding=(14, 12))

        # 쇼핑몰 아이디 + 사진 폴더
        row = ttk.Frame(frm)
        row.pack(fill="x", pady=(0, 10))
        ttk.Label(row, text="쇼핑몰 아이디", style="Title.TLabel").pack(side="left", padx=(0, 8))
        self.shop = tk.StringVar(value=self.cfg.get("shop_id", ""))
        ttk.Entry(row, textvariable=self.shop, width=14).pack(side="left")
        ttk.Label(row, text=".shop.blogpay.co.kr", style="Muted.TLabel").pack(side="left", padx=(4, 20))
        ttk.Label(row, text="사진 폴더", style="Title.TLabel").pack(side="left", padx=(0, 10))
        self.folder = tk.StringVar(value=self.cfg["photo_root"])
        ttk.Entry(row, textvariable=self.folder).pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="찾기", command=self.pick_folder).pack(side="left", padx=(6, 0))

        pane = ttk.PanedWindow(frm, orient="horizontal")  # (아래쪽 실행줄·진행상황을 먼저 배치한 뒤 pack)

        # ---- 왼쪽: 간편 입력 / 붙여넣기
        left = ttk.LabelFrame(pane, text="  ① 상품 정보 입력  ", padding=(8, 6, 8, 8))
        self.lnb = ttk.Notebook(left)
        self.lnb.pack(fill="both", expand=True)

        # [간편 입력] 폴더 클릭 → 상품명 자동, 색상, 사이즈 고르기/직접 쓰기, 가격
        ez = ttk.Frame(self.lnb, padding=(8, 8, 8, 4))
        self.lnb.add(ez, text="  간편 입력  ")
        fl = ttk.Frame(ez); fl.pack(fill="x")
        ttk.Label(fl, text="상품 폴더", style="Title.TLabel").pack(side="left")
        ttk.Label(fl, text="클릭 → 상품명 자동 · ✔ 추가됨", style="Muted.TLabel").pack(side="left", padx=8)
        self.ffilter = tk.StringVar()
        fe = ttk.Entry(fl, textvariable=self.ffilter, width=12)
        fe.pack(side="right")
        ttk.Label(fl, text="검색", style="Muted.TLabel").pack(side="right", padx=4)
        self.ffilter.trace_add("write", lambda *a: self.fill_folder_list())
        lbf = ttk.Frame(ez); lbf.pack(fill="both", expand=True, pady=(4, 6))
        self.flist = tk.Listbox(lbf, height=4, font=(FONT, 10), activestyle="none", exportselection=False,
                                relief="flat", highlightthickness=1)
        fsb = ttk.Scrollbar(lbf, command=self.flist.yview)
        self.flist.configure(yscrollcommand=fsb.set)
        self.flist.pack(side="left", fill="both", expand=True)
        fsb.pack(side="right", fill="y")
        self.flist.bind("<<ListboxSelect>>", lambda e: self.pick_folder_item())
        self.texts.append(self.flist)

        g = ttk.Frame(ez); g.pack(fill="x")
        self.fname, self.fcolor = tk.StringVar(), tk.StringVar()
        ttk.Label(g, text="상품명").grid(row=0, column=0, sticky="w", pady=2)
        ttk.Entry(g, textvariable=self.fname).grid(row=0, column=1, columnspan=7, sticky="ew", pady=2)
        ttk.Label(g, text="색상").grid(row=1, column=0, sticky="w", pady=2)
        self.fcolor_ent = ttk.Entry(g, textvariable=self.fcolor)
        self.fcolor_ent.grid(row=1, column=1, columnspan=7, sticky="ew", pady=2)
        ttk.Label(g, text="사이즈").grid(row=2, column=0, sticky="w", pady=2)
        self.ffrom, self.fto, self.fprice = tk.StringVar(), tk.StringVar(), tk.StringVar()
        szr = ttk.Frame(g); szr.grid(row=2, column=1, columnspan=7, sticky="w", pady=2)
        ttk.Combobox(szr, textvariable=self.ffrom, values=SIZE_CHOICES, width=6).pack(side="left")
        ttk.Label(szr, text="호부터").pack(side="left", padx=(4, 10))
        ttk.Combobox(szr, textvariable=self.fto, values=SIZE_CHOICES, width=6).pack(side="left")
        ttk.Label(szr, text="호까지").pack(side="left", padx=(4, 0))
        ttk.Label(g, text="가격").grid(row=3, column=0, sticky="w", pady=2)
        prr = ttk.Frame(g); prr.grid(row=3, column=1, columnspan=7, sticky="w", pady=2)
        pe = ttk.Entry(prr, textvariable=self.fprice, width=12)
        pe.pack(side="left")
        pe.bind("<Return>", lambda e: self.form_add_row())
        ttk.Label(prr, text="원").pack(side="left", padx=(4, 10))
        ttk.Button(prr, text="+ 사이즈·가격 추가", command=self.form_add_row).pack(side="left")
        g.columnconfigure(7, weight=1)
        g.columnconfigure(1, minsize=10)

        rf = ttk.Frame(ez); rf.pack(fill="x", pady=(4, 2))
        self.frows = []
        self.frow_list = tk.Listbox(rf, height=2, font=(FONT, 10), activestyle="none", relief="flat",
                                    highlightthickness=1)
        self.frow_list.pack(side="left", fill="x", expand=True)
        self.texts.append(self.frow_list)
        ttk.Button(rf, text="선택 삭제", command=self.form_del_row).pack(side="left", padx=(6, 0), anchor="n")
        df = ttk.Frame(ez); df.pack(fill="x", pady=(2, 2))
        ttk.Label(df, text="또는 직접").pack(side="left")
        self.fdirect = tk.StringVar()
        ttk.Entry(df, textvariable=self.fdirect).pack(side="left", fill="x", expand=True, padx=6)
        ab = ttk.Frame(ez); ab.pack(fill="x", pady=(4, 0))
        ttk.Label(ab, text="예) 5,7,9 15000 / 11,13 17000", style="Muted.TLabel").pack(side="left")
        ttk.Button(ab, text="목록에 추가  ▶", style="Accent.TButton", command=self.form_submit).pack(side="right")
        ttk.Button(ab, text="칸 비우기", command=self.form_clear).pack(side="right", padx=6)

        # [붙여넣기] 기존 방식
        pt = ttk.Frame(self.lnb, padding=(8, 8, 8, 4))
        self.lnb.add(pt, text="  붙여넣기  ")
        tip = ttk.Frame(pt); tip.pack(fill="x")
        ttk.Label(tip, text="한 줄에 상품 하나 · 여러 개 나열 OK", style="Muted.TLabel").pack(side="left")
        ttk.Button(tip, text="입력 예시", command=self.show_help).pack(side="right")
        tbox = ttk.Frame(pt); tbox.pack(fill="both", expand=True, pady=(6, 6))
        self.txt = self.make_text(tbox, height=10, width=40)
        sb = ttk.Scrollbar(tbox, command=self.txt.yview)
        self.txt.configure(yscrollcommand=sb.set)
        self.txt.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.txt.insert("1.0", self.cfg.get("last_input") or "")
        self.txt.bind("<<Paste>>", lambda e: self.root.after(60, self.tidy_input))
        self.txt.bind("<KeyRelease>", lambda e: self.schedule_refresh())
        lb = ttk.Frame(pt); lb.pack(fill="x")
        ttk.Button(lb, text="입력 정리 (쉼표 형식으로)", command=self.tidy_input).pack(side="left")
        ttk.Button(lb, text="모두 지우기", command=self.clear_input).pack(side="right")
        pane.add(left, weight=1)

        # ---- 오른쪽: 인식된 상품 + 상품별 설정
        right = ttk.LabelFrame(pane, text="  ② 인식된 상품 · 상품별 상세 설정  ", padding=10)
        cols = ("colors", "price", "detail")
        self.tree = ttk.Treeview(right, columns=cols, show="tree headings", height=4, selectmode="browse")
        self.tree.heading("#0", text="상품명")
        self.tree.heading("colors", text="색상")
        self.tree.heading("price", text="판매가 / 사이즈")
        self.tree.heading("detail", text="상세 문구")
        self.tree.column("#0", width=160, minwidth=120)
        self.tree.column("colors", width=120, minwidth=80)
        self.tree.column("price", width=150, minwidth=100)
        self.tree.column("detail", width=90, minwidth=70, anchor="center", stretch=False)
        self.tree.pack(fill="x")
        self.tree.bind("<<TreeviewSelect>>", lambda e: self.on_select())

        self.sel_label = ttk.Label(right, text="상품을 선택하면 사이즈·가격·상세 문구를 고칠 수 있어요", style="Sel.TLabel")
        self.sel_label.pack(fill="x", pady=(6, 2))
        self.pnb = ttk.Notebook(right)
        self.pnb.pack(fill="both", expand=True)

        # ---- 탭 1: 사이즈 · 가격 · 색상 (인식이 틀렸을 때 직접 고치기)
        sz = ttk.Frame(self.pnb, padding=(8, 8, 8, 4))
        self.pnb.add(sz, text="  사이즈 · 가격 · 색상  ")
        self.color_var = tk.StringVar()
        self.base_var = tk.StringVar()
        top = ttk.Frame(sz); top.grid(row=0, column=0, columnspan=6, sticky="w")
        ttk.Label(top, text="색상").pack(side="left", padx=(0, 8))
        self.color_ent = ttk.Entry(top, textvariable=self.color_var, width=24)
        self.color_ent.pack(side="left")
        self.color_ent.bind("<KeyRelease>", lambda e: self.save_sizes())
        ttk.Label(top, text="판매가").pack(side="left", padx=(18, 8))
        self.base_ent = ttk.Entry(top, textvariable=self.base_var, width=10)
        self.base_ent.pack(side="left")
        self.base_ent.bind("<KeyRelease>", lambda e: self.save_sizes())
        ttk.Label(top, text="원", style="Muted.TLabel").pack(side="left", padx=4)
        gf = ttk.Frame(sz); gf.grid(row=2, column=0, columnspan=6, sticky="nsew", pady=(6, 4))
        self.gtree = ttk.Treeview(gf, columns=("add", "total"), show="tree headings", height=3, selectmode="browse")
        self.gtree.heading("#0", text="사이즈")
        self.gtree.heading("add", text="추가금액")
        self.gtree.heading("total", text="최종 가격")
        self.gtree.column("#0", width=170, minwidth=100)
        self.gtree.column("add", width=80, anchor="e", stretch=False)
        self.gtree.column("total", width=90, anchor="e", stretch=False)
        self.gtree.pack(side="left", fill="both", expand=True)
        self.gtree.bind("<<TreeviewSelect>>", lambda e: self.load_group())
        self.gtree.bind("<Delete>", lambda e: self.del_group())
        gb = ttk.Frame(gf); gb.pack(side="left", fill="y", padx=(8, 0))
        self.gbtns = [ttk.Button(gb, text="선택 삭제", command=self.del_group),
                      ttk.Button(gb, text="모두 비우기", command=self.clear_groups),
                      ttk.Button(gb, text="붙여넣은 값으로", command=self.revert_sizes)]
        for b in self.gbtns:
            b.pack(fill="x", pady=(0, 3))

        rf = ttk.Frame(sz); rf.grid(row=3, column=0, columnspan=6, sticky="w", pady=(2, 0))
        self.sz_from, self.sz_to, self.sz_add = tk.StringVar(), tk.StringVar(), tk.StringVar(value="0")
        self.from_cb = ttk.Combobox(rf, textvariable=self.sz_from, values=SIZE_CHOICES, width=5)
        self.from_cb.pack(side="left")
        ttk.Label(rf, text="호부터").pack(side="left", padx=(4, 8))
        self.to_cb = ttk.Combobox(rf, textvariable=self.sz_to, values=SIZE_CHOICES, width=5)
        self.to_cb.pack(side="left")
        ttk.Label(rf, text="호까지").pack(side="left", padx=(4, 12))
        ttk.Label(rf, text="추가금액").pack(side="left", padx=(0, 4))
        self.add_ent = ttk.Entry(rf, textvariable=self.sz_add, width=7)
        self.add_ent.pack(side="left")
        self.add_ent.bind("<Return>", lambda e: self.add_group())
        ttk.Label(rf, text="원").pack(side="left", padx=(3, 10))
        self.gbtns += [ttk.Button(rf, text="추가", style="Accent.TButton", command=self.add_group),
                       ttk.Button(rf, text="바꾸기", command=lambda: self.add_group(replace=True))]
        self.gbtns[-2].pack(side="left")
        self.gbtns[-1].pack(side="left", padx=6)
        ttk.Label(sz, text="인식이 틀렸을 때만 고치세요 · 사이즈는 비워도 OK (판매가만 등록) · 시작 칸에 '5,7,9'처럼 써도 OK",
                  style="Muted.TLabel").grid(row=4, column=0, columnspan=6, sticky="w", pady=(4, 0))
        sz.columnconfigure(5, weight=1)
        sz.rowconfigure(2, weight=1)

        # ---- 탭 2: 상세 문구 · 대표 이미지
        box = ttk.Frame(self.pnb, padding=(8, 8, 8, 4))
        self.pnb.add(box, text="  상세 문구 · 대표 이미지  ")
        ttk.Label(box, text="상세 문구").grid(row=1, column=0, sticky="nw", padx=(0, 10))
        self.detail = self.make_text(box, height=4, size=10)
        self.detail.grid(row=1, column=1, columnspan=3, sticky="nsew")
        self.detail.bind("<KeyRelease>", lambda e: self.save_extra())
        dh = ttk.Frame(box); dh.grid(row=2, column=1, columnspan=3, sticky="ew", pady=(2, 8))
        ttk.Label(dh, text="비워 두면 '상품명 / 색상 / 사이즈'로 자동 작성돼요", style="Muted.TLabel").pack(side="left")
        ttk.Button(dh, text="자동 문구 보기·고치기", command=self.fill_auto_detail).pack(side="right")

        self.align = tk.StringVar(value="가운데")
        self.pos = tk.StringVar(value="사진 위")
        ttk.Label(box, text="정렬").grid(row=3, column=0, sticky="w")
        af = ttk.Frame(box); af.grid(row=3, column=1, columnspan=3, sticky="w", pady=3)
        for v in ("왼쪽", "가운데", "오른쪽"):
            ttk.Radiobutton(af, text=v, value=v, variable=self.align, command=self.save_extra).pack(side="left", padx=(0, 10))
        ttk.Separator(af, orient="vertical").pack(side="left", fill="y", padx=(6, 14))
        ttk.Label(af, text="위치").pack(side="left", padx=(0, 10))
        for v in ("사진 위", "사진 아래"):
            ttk.Radiobutton(af, text=v, value=v, variable=self.pos, command=self.save_extra).pack(side="left", padx=(0, 10))

        self.main_img = tk.StringVar(value="자동 (첫 번째 사진)")
        ttk.Label(box, text="대표 이미지").grid(row=4, column=0, sticky="w", padx=(0, 10))
        mf = ttk.Frame(box); mf.grid(row=4, column=1, columnspan=3, sticky="w", pady=(6, 0))
        self.main_combo = ttk.Combobox(mf, textvariable=self.main_img, state="readonly", width=18)
        self.main_combo.pack(side="left")
        self.main_combo.bind("<<ComboboxSelected>>", lambda e: self.save_extra())
        ttk.Button(mf, text="모든 상품에 이 문구 적용", command=self.apply_all).pack(side="left", padx=(12, 0))
        ttk.Button(mf, text="초기화", command=self.reset_extra).pack(side="left", padx=6)
        box.columnconfigure(3, weight=1)
        box.rowconfigure(1, weight=1)
        self.set_detail_enabled(False)
        pane.add(right, weight=1)

        # ---- 실행 줄
        run = ttk.Frame(frm, padding=(0, 10, 0, 6))
        self.auto_save = tk.BooleanVar(value=bool(self.cfg.get("auto_save")))
        sw_style = "Switch.TCheckbutton" if sv_ttk is not None else "TCheckbutton"
        ttk.Checkbutton(run, text="자동 저장  (블로그페이 [저장]까지)", variable=self.auto_save, style=sw_style).pack(side="left")
        self.count_label = ttk.Label(run, text="", style="Muted.TLabel")
        self.count_label.pack(side="left", padx=14)
        self.close_btn = ttk.Button(run, text="브라우저 닫기", command=self.close_browser, state="disabled")
        self.close_btn.pack(side="right")
        self.start_btn = ttk.Button(run, text="▶  자동 입력 시작", style="Big.Accent.TButton"
                                    if sv_ttk is not None else "Accent.TButton", command=self.start)
        self.start_btn.pack(side="right", padx=10)

        # ---- 진행 상황
        lf = ttk.LabelFrame(frm, text="  진행 상황  ", padding=8)
        lf.pack(side="bottom", fill="x")
        run.pack(side="bottom", fill="x")
        pane.pack(fill="both", expand=True)
        lbox = ttk.Frame(lf); lbox.pack(fill="both", expand=True)
        self.logbox = self.make_text(lbox, height=4, size=10, state="disabled")
        lsb = ttk.Scrollbar(lbox, command=self.logbox.yview)
        self.logbox.configure(yscrollcommand=lsb.set)
        self.logbox.pack(side="left", fill="both", expand=True)
        lsb.pack(side="right", fill="y")
        return frm

    # ---------------- 인식된 상품 목록
    def schedule_refresh(self):
        if self._refresh_job:
            self.root.after_cancel(self._refresh_job)
        self._refresh_job = self.root.after(500, self.refresh_products)

    def refresh_products(self, force=False):
        self._refresh_job = None
        text = self.txt.get("1.0", "end")
        if not force and text == self._last_text:
            return  # 내용이 그대로면 다시 그리지 않음
        self._last_text = text
        products, _ = parse_products(normalize_text(text)[0])
        self.products = products
        keep = self.current
        self.tree.delete(*self.tree.get_children())
        for p in products:
            ex = self.extras.get(p["name"])
            if ex is None and p["ov"].get("detail_text"):  # 붙여넣은 '상세:' 문구는 미리 채워 둠
                ex = self.extras[p["name"]] = {"detail": p["ov"]["detail_text"],
                                               "align": p["ov"].get("detail_align", self.setting("detail_align")),
                                               "pos": p["ov"].get("detail_pos", self.setting("detail_pos")),
                                               "main": f"{p['main']}번 사진" if p["main"] else ""}
            colors, sizes = self.row_texts(p)
            has = bool(ex and ex.get("detail", "").strip())
            mark = "✔ " + ex["align"] if has else ("공통" if str(self.setting("detail_text")).strip()
                                                   else ("자동" if self.setting("detail_auto") else "-"))
            iid = p["name"] if not self.tree.exists(p["name"]) else f'{p["name"]}#{len(self.tree.get_children())}'
            self.tree.insert("", "end", iid=iid, text=p["name"], values=(colors, sizes, mark),
                             tags=("has",) if has else ())
        self.count_label.configure(text=f"인식된 상품 {len(products)}개" if products else "")
        self.fill_folder_list()
        if keep and self.tree.exists(keep):
            self.tree.selection_set(keep)
        elif not products:
            self.current = None
            self.set_detail_enabled(False)

    def set_detail_enabled(self, on):
        self.detail.configure(state="normal" if on else "disabled")
        self.main_combo.configure(state="readonly" if on else "disabled")
        st = "normal" if on else "disabled"
        for w in [self.color_ent, self.base_ent, self.add_ent, self.from_cb, self.to_cb] + self.gbtns:
            w.configure(state=st)

    # ---------------- 사이즈 · 가격 · 색상 직접 고치기
    def fill_auto_detail(self):
        """자동으로 들어갈 문구를 상세 칸에 채워서 보여 줌 (여기서 고치면 그 문구로 등록)"""
        p = self.product_of(self.current) if self.current else None
        if not p:
            return
        q = dict(p)
        colors, base, groups, _ = self.effective(p)
        q["colors"], q["sizes"] = colors, [x for ss, _ in groups for x in ss]
        self.detail.delete("1.0", "end")
        self.detail.insert("1.0", auto_detail(q))
        self.save_extra()

    def product_of(self, name):
        return next((p for p in self.products if p["name"] == name), None)

    def effective(self, p):
        """붙여넣은 값 + 오른쪽에서 고친 값 → (색상, 판매가, [(사이즈들, 추가금액)], 고쳤는지)"""
        sz = (self.extras.get(p["name"]) or {}).get("sz")
        if sz:
            return sz["colors"], sz["base"], [(list(a), b) for a, b in sz["groups"]], True
        base = p["base"]
        return p["colors"], base, [(list(ss), pr - base) for ss, pr in p["groups"] if ss], False

    def row_texts(self, p):
        colors, base, groups, edited = self.effective(p)
        if base is None:
            txt = "⚠ 가격 없음 — 클릭해서 입력"
        elif not groups:
            txt = f"{base:,}원 · 사이즈 없음"
        else:
            txt = f"{base:,}원 · " + ",".join(s for ss, _ in groups for s in ss)
            if len(txt) > 28:
                txt = txt[:27] + "…"
        return ("✎ " if edited else "") + (",".join(colors) or "-"), ("✎ " if edited else "") + txt

    def update_row(self):
        p = self.product_of(self.current)
        if not p:
            return
        for iid in self.tree.get_children():
            if self.tree.item(iid, "text") == self.current:
                vals = list(self.tree.item(iid, "values"))
                vals[0], vals[1] = self.row_texts(p)
                self.tree.item(iid, values=vals)

    def load_sizes(self, p):
        colors, base, groups, _ = self.effective(p)
        self.cur_groups = [[list(ss), a] for ss, a in groups]
        self.color_var.set(", ".join(colors))
        self.base_var.set(f"{base:,}" if base is not None else "")
        self.pad_sizes = any(len(s) == 2 and s.startswith("0") for ss, _ in groups for s in ss)
        self.show_groups()

    def show_groups(self, select=None):
        self.gtree.delete(*self.gtree.get_children())
        base = int(num(self.base_var.get()) or 0)
        for i, (ss, a) in enumerate(self.cur_groups):
            self.gtree.insert("", "end", iid=str(i), text=",".join(ss), values=(f"+{a:,}", f"{base + a:,}원"))
        if select is not None and self.gtree.exists(str(select)):
            self.gtree.selection_set(str(select))
            self.gtree.see(str(select))

    def save_sizes(self):
        if not self.current:
            return
        p = self.product_of(self.current)
        b = num(self.base_var.get())
        base = int(float(b)) if b else None
        colors = [c for c in COLOR_SPLIT.split(self.color_var.get().translate(FULLWIDTH).strip()) if c]
        groups = [[list(ss), int(a)] for ss, a in self.cur_groups]
        ex = self.extras.setdefault(self.current, {})
        ex.pop("sz", None)
        if p:
            o_colors, o_base, o_groups, _ = self.effective(p)
            if colors == o_colors and base == o_base and groups == [[list(a), b] for a, b in o_groups]:
                self.update_row()
                self.show_groups_totals()
                return  # 붙여넣은 값과 같으면 '고침' 표시 안 함
        ex["sz"] = {"colors": colors, "base": base, "groups": groups}
        self.update_row()
        self.show_groups_totals()

    def show_groups_totals(self):
        base = int(num(self.base_var.get()) or 0)
        for i, (ss, a) in enumerate(self.cur_groups):
            if self.gtree.exists(str(i)):
                self.gtree.item(str(i), values=(f"+{a:,}", f"{base + a:,}원"))

    def load_group(self):
        sel = self.gtree.selection()
        if not sel:
            return
        ss, a = self.cur_groups[int(sel[0])]
        try:
            is_range = len(ss) > 1 and ss == size_range(ss[0], ss[-1], self.pad_sizes)
        except ValueError:
            is_range = False
        if is_range:
            self.sz_from.set(ss[0]); self.sz_to.set(ss[-1])
        else:
            self.sz_from.set(",".join(ss)); self.sz_to.set("")
        self.sz_add.set(f"{a:,}")

    def add_group(self, replace=False):
        if not self.current:
            return
        try:
            sizes = size_range(self.sz_from.get(), self.sz_to.get(), self.pad_sizes)
        except ValueError as e:
            messagebox.showwarning("사이즈", str(e))
            return
        a = num(self.sz_add.get())
        add = int(float(a)) if a else 0
        sel = self.gtree.selection()
        idx = int(sel[0]) if replace and sel else None
        if replace and idx is None:
            messagebox.showinfo("사이즈", "바꿀 줄을 목록에서 먼저 클릭해 주세요.")
            return
        if not num(self.base_var.get()):
            messagebox.showinfo("사이즈", "판매가(가장 싼 사이즈 가격)를 먼저 입력해 주세요.")
            self.base_ent.focus_set()
            return
        moved = []
        for i, g in enumerate(self.cur_groups):  # 다른 줄에 같은 사이즈가 있으면 이 줄로 옮김
            if i == idx:
                continue
            keep = [s for s in g[0] if nospace(s).lstrip("0") not in [nospace(x).lstrip("0") for x in sizes]]
            moved += [s for s in g[0] if s not in keep]
            g[0] = keep
        if idx is not None:
            self.cur_groups[idx] = [sizes, add]
        else:
            self.cur_groups.append([sizes, add])
            idx = len(self.cur_groups) - 1
        target = self.cur_groups[idx]
        self.cur_groups = [g for g in self.cur_groups if g[0]]
        self.cur_groups.sort(key=lambda g: (g[1], SIZE_ORDER(g[0][0])))
        self.show_groups(select=self.cur_groups.index(target))
        self.save_sizes()
        if moved:
            self.log(f"[{self.current}] 사이즈 {','.join(moved)} 은(는) 다른 줄에 있어서 새 줄로 옮겼습니다.")
        self.sz_from.set(""); self.sz_to.set(""); self.sz_add.set("0")

    def del_group(self):
        sel = self.gtree.selection()
        if sel:
            del self.cur_groups[int(sel[0])]
            self.show_groups()
            self.save_sizes()

    def clear_groups(self):
        if self.cur_groups and messagebox.askyesno("사이즈", "이 상품의 사이즈 목록을 모두 비울까요?"):
            self.cur_groups = []
            self.show_groups()
            self.save_sizes()

    def revert_sizes(self):
        if self.current:
            (self.extras.get(self.current) or {}).pop("sz", None)
            p = self.product_of(self.current)
            if p:
                self.load_sizes(p)
            self.update_row()

    def on_select(self):
        sel = self.tree.selection()
        if not sel:
            return
        name = self.tree.item(sel[0], "text")
        self.current = name
        self.set_detail_enabled(True)
        ex = self.extras.get(name) or {}
        ex = {"detail": ex.get("detail", ""), "align": ex.get("align") or self.setting("detail_align"),
              "pos": ex.get("pos") or self.setting("detail_pos"), "main": ex.get("main", "")}
        self.sel_label.configure(text=f"선택한 상품:  {name}")
        p = self.product_of(name)
        if p:
            self.load_sizes(p)
        self.detail.delete("1.0", "end")
        self.detail.insert("1.0", ex.get("detail", ""))
        self.align.set(ex.get("align") or "가운데")
        self.pos.set(ex.get("pos") or "사진 위")
        # 대표 이미지 선택지: 폴더 안 번호 사진
        choices = ["자동 (첫 번째 사진)"]
        folder = os.path.join(self.folder.get().strip(), match_folder(name) or name)
        try:
            numbered, _ = folder_images(folder)
            choices += [f"{numkey(os.path.basename(x))}번 사진" for x in numbered]
        except Exception:
            pass
        self.main_combo.configure(values=choices)
        self.main_img.set(ex.get("main") if ex.get("main") in choices else choices[0])

    def save_extra(self):
        if not self.current:
            return
        self.extras.setdefault(self.current, {}).update(
            detail=self.detail.get("1.0", "end").strip(), align=self.align.get(), pos=self.pos.get(),
            main="" if self.main_img.get().startswith("자동") else self.main_img.get())
        has = bool(self.extras[self.current]["detail"])
        for iid in self.tree.get_children():
            if self.tree.item(iid, "text") == self.current:
                vals = list(self.tree.item(iid, "values"))
                vals[2] = "✔ " + self.align.get() if has else "-"
                self.tree.item(iid, values=vals, tags=("has",) if has else ())

    def apply_all(self):
        if not self.current:
            return
        self.save_extra()
        src = self.extras[self.current]
        for p in self.products:
            ex = self.extras.setdefault(p["name"], {"main": ""})
            ex.update(detail=src["detail"], align=src["align"], pos=src["pos"])
        self.refresh_products(force=True)
        self.log(f"상세 문구·정렬을 상품 {len(self.products)}개에 모두 적용했습니다.")

    def reset_extra(self):
        if self.current:
            ex = self.extras.get(self.current) or {}
            for k in ("detail", "align", "pos", "main"):
                ex.pop(k, None)
            self.on_select()
            self.refresh_products(force=True)

    def clear_input(self):
        self.txt.delete("1.0", "end")
        self.extras.clear()
        self.refresh_products()

    # ================================================= 기본 설정 탭
    def _build_settings_tab(self, nb, tab, fields):
        sf = ScrollFrame(nb)
        self.canvases.append(sf.canvas)
        g = sf.inner
        ttk.Label(g, text=tab, style="Title.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(g, text="모든 상품에 적용되는 기본값 · 오른쪽 회색 글씨는 상품별로 바꿀 때 쓰는 이름",
                  style="Muted.TLabel").grid(row=1, column=0, columnspan=3, sticky="w", pady=(2, 14))
        st = self.cfg["settings"]
        for i, (key, label, kind, choices, default, aliases) in enumerate(fields, start=2):
            val = st.get(key, default)
            if kind == "check":
                v = tk.BooleanVar(value=bool(val))
                style = "Switch.TCheckbutton" if sv_ttk is not None else "TCheckbutton"
                ttk.Checkbutton(g, text=label, variable=v, style=style).grid(row=i, column=0, columnspan=2, sticky="w", pady=5)
            else:
                ttk.Label(g, text=label, justify="left").grid(row=i, column=0, sticky="nw", padx=(0, 18), pady=5)
                if kind == "combo":
                    v = tk.StringVar(value=str(val))
                    ttk.Combobox(g, textvariable=v, values=choices, state="readonly", width=32).grid(row=i, column=1, sticky="w", pady=5)
                elif kind == "text":
                    w = self.make_text(g, height=5, width=52, size=10)
                    w.insert("1.0", val or "")
                    w.grid(row=i, column=1, sticky="w", pady=5)
                    v = w
                else:
                    v = tk.StringVar(value=str(val))
                    ttk.Entry(g, textvariable=v, width=50).grid(row=i, column=1, sticky="w", pady=5)
            if aliases:
                ttk.Label(g, text=f"{aliases[0]}: 값", style="Muted.TLabel").grid(row=i, column=2, sticky="w", padx=12)
            self.vars[key] = v
        n = len(fields) + 2
        bar = ttk.Frame(g); bar.grid(row=n, column=0, columnspan=3, sticky="w", pady=(18, 0))
        ttk.Button(bar, text="기본값 저장", style="Accent.TButton", command=self.save_settings).pack(side="left")
        ttk.Label(bar, text="   [자동 입력 시작]을 누를 때도 자동 저장됩니다", style="Muted.TLabel").pack(side="left")
        return sf

    def build_lazy_tab(self):
        cur = self.nb.select()
        if cur in self.lazy_tabs:
            holder, tab, fields = self.lazy_tabs.pop(cur)
            sf = self._build_settings_tab(holder, tab, fields)
            sf.pack(fill="both", expand=True)
            self.paint()

    def setting(self, key):
        v = self.vars.get(key)
        if v is None:
            return self.cfg["settings"].get(key, FIELD[key][4])
        return v.get("1.0", "end").strip() if isinstance(v, tk.Text) else v.get()

    def collect_settings(self):
        s = dict(default_settings())
        s.update(self.cfg.get("settings", {}))  # 아직 열지 않은 탭은 저장된 값 그대로
        for key, v in self.vars.items():
            s[key] = v.get("1.0", "end").strip() if isinstance(v, tk.Text) else v.get()
        return s

    def save_settings(self):
        self.cfg["settings"] = self.collect_settings()
        save_config(self.cfg)
        self.log("기본 설정을 저장했습니다.")
        self.refresh_products(force=True)

    def show_help(self):
        messagebox.showinfo("입력 예시", (
            "[한 줄에 상품 하나 — 여러 개를 줄줄이 붙여넣기]\n"
            "상품명, 네이비, 오트밀, 5,7,9,11 19200, 13,15,17 22400\n"
            "상품명, 핑크, 블랙, 5,7,9,11 15000, 13,15,17 17000\n"
            "상품명, 아이보리, 19900      ← 사이즈 없이 가격만 써도 됩니다\n\n"
            "· 상품명은 사진 폴더 이름으로 알아봅니다 ('(기)' 생략, 띄어쓰기 달라도 OK)\n"
            "· 붙여넣으면 오른쪽 '인식된 상품'에 목록이 생깁니다.\n"
            "· [간편 입력] 탭에서는 폴더를 클릭 → 색상 → 사이즈·가격만 넣고 [목록에 추가]를 누르면 됩니다.\n"
            "· 상세 문구는 비워 두면 '상품명 / 색상 / 사이즈'로 자동 작성됩니다.\n"
            "· 상품을 클릭해서 상세 문구, 정렬, 위치, 대표 이미지를 고르세요.\n"
            "· 사이즈·가격·색상이 잘못 인식됐으면 [사이즈 · 가격 · 색상] 탭에서 고치세요.\n"
            "  예) 판매가 19,200 → 5호부터 11호까지 +0 [추가] → 13호부터 17호까지 +3,200 [추가]\n"
            "  고친 상품은 목록에 ✎ 표시가 붙습니다.\n\n"
            "[여러 줄로 쓰기 — 상품 사이에 빈 줄]\n"
            "상품명\n네이비,오트밀\n05,07,09,11 19,200\n13,15,17 22,400\n\n"
            "[필요할 때만 — 이 상품만 기본값과 다르게 '항목: 값']\n"
            "검색키워드: 후드,아동후드      이전판매가: 25,000\n"
            "배송: 무료 / 배송: 4,000       적립금: 3%\n"
            "입력: 이름각인 3,000           추가: 양말 흰색,검정 2,000\n"
            "재고: 네이비/05 10             품절: 오트밀/17\n"
            "카테고리: 출산/육아 > 유아의류 > 티셔츠"))

    # ================================================= 공통
    def pick_folder(self):
        d = filedialog.askdirectory(initialdir=self.folder.get() or None)
        if d:
            self.folder.set(os.path.normpath(d))
            self.refresh_names()
            self.refresh_products(force=True)

    def refresh_names(self):
        root = self.folder.get().strip()
        try:
            KNOWN_NAMES[:] = sorted(d for d in os.listdir(root) if os.path.isdir(os.path.join(root, d)))
        except Exception:
            KNOWN_NAMES[:] = []
        self.fill_folder_list()

    # ---------------- 간편 입력
    def fill_folder_list(self):
        if not hasattr(self, "flist"):
            return
        f = nospace(self.ffilter.get()).lower()
        have = {nospace(p["name"]) for p in getattr(self, "products", [])}
        sel = self.flist.curselection()
        keep = self.flist_names[sel[0]] if sel and sel[0] < len(getattr(self, "flist_names", [])) else None
        self.flist_names = [n for n in KNOWN_NAMES if f in nospace(n).lower()]
        self.flist.delete(0, "end")
        for n in self.flist_names:
            self.flist.insert("end", ("✔  " if nospace(n) in have else "     ") + n)
        if keep in self.flist_names:
            i = self.flist_names.index(keep)
            self.flist.selection_set(i)
            self.flist.see(i)
        if not KNOWN_NAMES:
            self.flist.insert("end", "  위쪽 [찾기]로 사진 폴더를 고르면 상품 폴더가 여기에 나와요")

    def pick_folder_item(self):
        sel = self.flist.curselection()
        if sel and sel[0] < len(getattr(self, "flist_names", [])):
            self.fname.set(self.flist_names[sel[0]])
            self.fcolor_ent.focus_set()

    def show_form_rows(self):
        self.frow_list.delete(0, "end")
        for ss, pr in self.frows:
            label = (f"{ss[0]}~{ss[-1]}호" if len(ss) > 2 else ",".join(ss) + ("호" if ss and ss[-1].isdigit() else "")) \
                if ss else "사이즈 없음"
            self.frow_list.insert("end", f"  {label}   ·   {pr:,}원      ({','.join(ss) or '-'})")

    def form_add_row(self):
        a = num(self.fprice.get())
        if not a:
            messagebox.showinfo("가격", "가격을 입력해 주세요.")
            return
        sizes = []
        if self.ffrom.get().strip():
            try:
                sizes = size_range(self.ffrom.get(), self.fto.get())
            except ValueError as e:
                messagebox.showwarning("사이즈", str(e))
                return
        key = lambda x: nospace(x).lstrip("0")
        for r in self.frows:  # 같은 사이즈가 다른 줄에 있으면 새 줄로 옮김
            r[0] = [x for x in r[0] if key(x) not in {key(y) for y in sizes}]
        self.frows = [r for r in self.frows if r[0] or not sizes] + [[sizes, int(float(a))]]
        self.frows.sort(key=lambda r: (r[1], SIZE_ORDER(r[0][0]) if r[0] else 0))
        self.show_form_rows()
        self.ffrom.set(""); self.fto.set(""); self.fprice.set("")

    def form_del_row(self):
        sel = self.frow_list.curselection()
        if sel:
            del self.frows[sel[0]]
            self.show_form_rows()

    def form_clear(self, keep_name=False):
        if not keep_name:
            self.fname.set("")
        self.fcolor.set(""); self.fdirect.set(""); self.fprice.set("")
        self.ffrom.set(""); self.fto.set("")
        self.frows = []
        self.show_form_rows()

    def form_submit(self):
        name = self.fname.get().strip()
        if not name:
            messagebox.showinfo("상품명", "왼쪽 폴더 목록에서 상품을 클릭하거나 상품명을 입력해 주세요.")
            return
        lines = [name]
        colors = [c for c in COLOR_SPLIT.split(self.fcolor.get().translate(FULLWIDTH).strip()) if c]
        if colors:
            lines.append(",".join(colors))
        if num(self.fprice.get()):  # '+ 추가'를 안 눌렀어도 칸에 있는 값은 넣어 줌
            self.form_add_row()
        rows = [(list(a), b) for a, b in self.frows]
        for part in re.split(r"\s*[/;]\s*(?=[^/;]*\d{4,}|[^/;]*\d,\d{3})", self.fdirect.get().translate(FULLWIDTH).strip()):
            if not part.strip():
                continue
            kind = parse_line(part)
            if kind[0] != "size":
                messagebox.showwarning("직접 입력", f"'{part}' 을(를) 사이즈·가격으로 읽지 못했어요.\n예) 5,7,9,11 19200")
                return
            rows.append((kind[1], kind[2]))
        if not rows:
            messagebox.showinfo("가격", "가격을 넣어 주세요. (사이즈는 고르지 않아도 됩니다)")
            return
        for ss, pr in rows:
            lines.append(f"{','.join(ss)} {pr:,}" if ss else f"가격 {pr:,}")
        if any(nospace(p["name"]) == nospace(name) for p in self.products) and \
                not messagebox.askyesno("상품 추가", f"'{name}' 은(는) 이미 목록에 있어요. 한 번 더 추가할까요?"):
            return
        cur = self.txt.get("1.0", "end").rstrip()
        self.txt.delete("1.0", "end")
        self.txt.insert("1.0", (cur + "\n\n" if cur else "") + "\n".join(lines) + "\n")
        self.refresh_products(force=True)
        self.log(f"목록에 추가: {' / '.join(lines)}")
        self.form_clear()
        sel = self.flist.curselection()  # 다음 폴더로 이동
        if sel and sel[0] + 1 < len(self.flist_names):
            self.flist.selection_clear(0, "end")
            self.flist.selection_set(sel[0] + 1)
            self.flist.see(sel[0] + 1)
            self.pick_folder_item()

    def log(self, msg):
        self.q.put(msg)

    def drain(self):
        while not self.q.empty():
            msg = self.q.get()
            self.logbox.configure(state="normal")
            self.logbox.insert("end", msg + "\n")
            self.logbox.see("end")
            self.logbox.configure(state="disabled")
        self.root.after(200, self.drain)

    def tidy_input(self):
        self.refresh_names()
        text = self.txt.get("1.0", "end")
        new, changes = normalize_text(text)
        if changes:
            self.txt.delete("1.0", "end")
            self.txt.insert("1.0", new)
            self.log(f"입력 정리: {len(changes)}건")
            for c in changes:
                self.log("  " + c)
        self.refresh_products()
        return new

    def start(self):
        text = self.tidy_input()
        products, errors = parse_products(text)
        for e in errors:
            self.log("✖ " + e)
        if not products:
            self.log("입력된 상품이 없습니다.")
            return
        if not shop_id_of(self.shop.get()):
            self.log("✖ 위쪽 '쇼핑몰 아이디'를 먼저 입력해 주세요. (블로그페이 주소 xxx.shop.blogpay.co.kr 의 xxx)")
            return
        self.cfg["shop_id"] = shop_id_of(self.shop.get())
        self.shop.set(self.cfg["shop_id"])
        settings = self.collect_settings()
        if not settings.get("pay_1"):
            self.log("✖ 결제수단 '신용카드'는 블로그페이 필수 항목입니다. [결제수단] 탭에서 켜 주세요.")
            return
        # 오른쪽 패널에서 고른 상품별 상세 설정 반영
        for p in products:
            ex = self.extras.get(p["name"])
            if not ex:
                continue
            if ex.get("detail", "").strip():
                p["ov"]["detail_text"] = ex["detail"]
                p["ov"]["detail_align"] = ex.get("align", "가운데")
                p["ov"]["detail_pos"] = ex.get("pos", "사진 위")
            if ex.get("main"):
                p["main"] = re.sub(r"\D", "", ex["main"])
            if ex.get("sz"):  # 오른쪽에서 직접 고친 사이즈·가격·색상
                sz = ex["sz"]
                p["colors"] = sz["colors"]
                if sz["base"] is not None:
                    set_groups(p, sz["base"], sz["groups"])  # 사이즈 없이 판매가만 있어도 OK
                else:
                    p["groups"], p["base"] = [], None
        for p in [p for p in products if p["base"] is None]:
            self.log(f"✖ [{p['name']}] 가격이 없어서 건너뜁니다. 가격을 넣어 주세요. (사이즈는 없어도 됩니다)")
            products.remove(p)
        for p in products:  # 상세 문구가 비어 있으면 상품명/색상/사이즈로 자동 작성
            if not p["ov"].get("detail_text", "").strip() and not str(settings.get("detail_text", "")).strip() \
                    and settings.get("detail_auto", True):
                p["ov"]["detail_text"] = auto_detail(p)
        if not products:
            return
        auto = self.auto_save.get()
        if auto and not messagebox.askyesno("자동 저장 확인",
                                            f"상품 {len(products)}개를 블로그페이에 바로 저장합니다.\n진행할까요?"):
            return
        self.cfg.update(photo_root=self.folder.get().strip(), last_input=text.strip(),
                        auto_save=auto, settings=settings)
        save_config(self.cfg)
        self.log(f"\n상품 {len(products)}개 입력을 시작합니다.")
        self.start_btn.configure(state="disabled")
        self.close_btn.configure(state="disabled")
        if self.runner is None or self.runner.closed or not self.runner.is_alive():
            self.runner = Runner(self.log, self.cfg, self.job_done)
            self.runner.start()
        self.runner.submit((products, settings, auto))

    def job_done(self):
        self.root.after(0, lambda: (self.start_btn.configure(state="normal"),
                                    self.close_btn.configure(state="normal")))

    def close_browser(self):
        if self.runner and self.runner.is_alive():
            self.runner.stop()
        self.close_btn.configure(state="disabled")

    def on_exit(self):
        try:
            self.cfg["settings"] = self.collect_settings()
            self.cfg["auto_save"] = self.auto_save.get()
            if shop_id_of(self.shop.get()):
                self.cfg["shop_id"] = shop_id_of(self.shop.get())
            save_config(self.cfg)
        except Exception:
            pass
        self.close_browser()
        self.root.after(1500, self.root.destroy)


if __name__ == "__main__":
    try:  # 고해상도 화면에서 글자가 흐려지지 않게
        from ctypes import windll
        windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    def _report(exc_type, exc, tb):
        msg = "".join(traceback.format_exception(exc_type, exc, tb))
        try:
            with open(os.path.join(APP_DIR, "error.log"), "a", encoding="utf-8") as f:
                f.write(msg + "\n")
        except Exception:
            pass
        try:
            messagebox.showerror("오류", f"문제가 생겼습니다.\n\n{exc}\n\n(자세한 내용: error.log)")
        except Exception:
            pass
    sys.excepthook = _report
    try:
        root = tk.Tk()
        root.report_callback_exception = _report
        App(root)
        root.mainloop()
    except Exception:
        _report(*sys.exc_info())
