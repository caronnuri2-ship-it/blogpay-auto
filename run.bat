@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "PY="
if exist python_path.txt set /p PY=<python_path.txt
if not defined PY (
  where py >nul 2>nul && (set "PY=py") || (set "PY=python")
)
if not exist "blogpay_auto.py" (
  echo 프로그램 파일이 없습니다. 압축을 모두 푼 폴더에서 실행하세요.
  pause
  exit /b 1
)
rem 검은 창 없이 실행 (pythonw). 없으면 일반 실행
set "PYW=%PY:python.exe=pythonw.exe%"
if exist "%PYW%" (
  start "" "%PYW%" "%~dp0blogpay_auto.py"
) else (
  "%PY%" "%~dp0blogpay_auto.py"
  if errorlevel 1 pause
)
