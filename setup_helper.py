# -*- coding: utf-8 -*-
"""setup.bat 에서 호출: 크롬 확인(없으면 전용 브라우저 설치) + 바탕화면 바로가기 생성"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def find_chrome():
    cands = [os.path.join(os.environ.get(v, ""), r"Google\Chrome\Application\chrome.exe")
             for v in ("ProgramFiles", "ProgramFiles(x86)", "LocalAppData")]
    return next((c for c in cands if os.path.isfile(c)), None)


chrome = find_chrome()
marker = os.path.join(HERE, "use_chromium.txt")
if chrome:
    print(f"        크롬 확인: {chrome}")
    if os.path.exists(marker):
        os.remove(marker)
else:
    print("        크롬이 없어서 프로그램 전용 브라우저를 설치합니다. (1~2분)")
    r = subprocess.run([sys.executable, "-m", "playwright", "install", "chromium"])
    if r.returncode == 0:
        open(marker, "w").write("1")
        print("        전용 브라우저 설치 완료")
    else:
        print("        [주의] 전용 브라우저 설치 실패 — 구글 크롬을 설치한 뒤 다시 실행하세요.")

# 바탕화면 바로가기 (run.bat)
try:
    target = os.path.join(HERE, "run.bat")
    ps = ("$d=[Environment]::GetFolderPath('Desktop');"
          "$s=(New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $d '블로그페이 자동등록.lnk'));"
          f"$s.TargetPath='{target}';$s.WorkingDirectory='{HERE}';"
          "$s.IconLocation='%SystemRoot%\\System32\\shell32.dll,43';$s.WindowStyle=7;$s.Save()")
    subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print("        바탕화면에 [블로그페이 자동등록] 바로가기를 만들었습니다.")
except Exception:
    print("        (바로가기는 만들지 못했습니다. 이 폴더의 run.bat 으로 실행하세요.)")
