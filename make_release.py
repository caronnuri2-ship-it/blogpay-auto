# -*- coding: utf-8 -*-
"""
업데이트 배포용 version.json 만들기 (배포하는 사람만 사용)

사용법:
  1) blogpay_auto.py 맨 위의 APP_VERSION 숫자를 올립니다. (예: 3.3.0 → 3.3.1)
  2) 이 파일을 실행:  python make_release.py "이번 변경 내용"
  3) 이 폴더의 release 폴더 안 파일 전부를 GitHub 저장소에 올립니다(덮어쓰기).
     → 배포받은 프로그램이 다음에 켜질 때 "새 버전이 있습니다" 창이 뜹니다.
"""
import hashlib
import json
import os
import re
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = ["blogpay_auto.py", "setup_helper.py", "run.bat", "README.txt"]

src = open(os.path.join(HERE, "blogpay_auto.py"), encoding="utf-8").read()
version = re.search(r'APP_VERSION\s*=\s*"([^"]+)"', src).group(1)
compile(src, "blogpay_auto.py", "exec")  # 문법 오류가 있으면 여기서 멈춤
notes = sys.argv[1] if len(sys.argv) > 1 else ""

out = os.path.join(HERE, "release")
os.makedirs(out, exist_ok=True)
files = {}
for f in FILES:
    p = os.path.join(HERE, f)
    if os.path.exists(p):
        shutil.copy2(p, os.path.join(out, f))
        files[f] = hashlib.sha256(open(p, "rb").read()).hexdigest()
with open(os.path.join(out, "version.json"), "w", encoding="utf-8") as fp:
    json.dump({"version": version, "notes": notes, "files": files}, fp, ensure_ascii=False, indent=2)
print(f"v{version} 배포 파일을 만들었습니다 → {out}")
print("release 폴더 안의 파일을 모두 GitHub 저장소에 올리세요.")
