@echo off
chcp 65001 >nul
setlocal EnableDelayedExpansion
cd /d "%~dp0"
title 블로그페이 자동등록 - 간편 설치
echo.
echo  ==============================================
echo    블로그페이 상품 자동 등록 - 간편 설치
echo  ==============================================
echo.

call :findpy
if defined PY goto havepy

echo  [1/3] 파이썬이 없어서 설치합니다. (1~3분)
set "PYINST="
rem 이 폴더에 파이썬 설치 파일(python-3.12.x-amd64.exe)을 넣어 두면 인터넷 없이 그것으로 설치
for %%F in ("%~dp0python-3.12*-amd64.exe") do set "PYINST=%%~fF"
if defined PYINST (
  echo        폴더 안의 설치 파일 사용: !PYINST!
) else (
  echo        인터넷에서 받는 중...
  set "PYINST=%TEMP%\python-3.12.8-amd64.exe"
  curl -L --fail -o "!PYINST!" https://www.python.org/ftp/python/3.12.8/python-3.12.8-amd64.exe
)
if exist "!PYINST!" (
  "!PYINST!" /quiet InstallAllUsers=0 PrependPath=1 Include_tcltk=1 Include_launcher=1 Include_test=0
) else (
  echo  다운로드에 실패해서 winget 으로 설치를 시도합니다...
  winget install -e --id Python.Python.3.12 --scope user --silent --accept-package-agreements --accept-source-agreements
)
call :findpy
if not defined PY (
  echo.
  echo  [실패] 파이썬을 자동으로 설치하지 못했습니다.
  echo  https://www.python.org/downloads/ 에서 직접 설치한 뒤 이 파일을 다시 실행하세요.
  echo  설치 첫 화면 맨 아래 "Add python.exe to PATH" 를 꼭 체크하세요.
  pause
  exit /b 1
)

:havepy
echo  [1/3] 파이썬 확인: !PY!
> python_path.txt echo !PY!

echo  [2/3] 필요한 부품 설치 중...
"!PY!" -m pip install --disable-pip-version-check -q --no-index --find-links "%~dp0wheels" playwright pillow sv-ttk 2>nul
if errorlevel 1 (
  echo        동봉 파일로 설치가 안 되어 인터넷에서 받습니다...
  "!PY!" -m pip install --disable-pip-version-check -q playwright pillow sv-ttk
)
if errorlevel 1 (
  echo.
  echo  [실패] 부품 설치에 실패했습니다. 인터넷 연결을 확인하고 다시 실행하세요.
  pause
  exit /b 1
)

echo  [3/3] 크롬 확인 및 바탕화면 바로가기 만들기...
"!PY!" "%~dp0setup_helper.py"
echo.
echo  ==============================================
echo    설치 완료!
echo    바탕화면의 [블로그페이 자동등록] 아이콘으로 실행하세요.
echo    (또는 이 폴더의 run.bat)
echo  ==============================================
pause
exit /b 0


:findpy
set "PY="
for %%C in ("%LocalAppData%\Programs\Python\Python312\python.exe" "%LocalAppData%\Programs\Python\Python313\python.exe" "%LocalAppData%\Programs\Python\Python311\python.exe" "%ProgramFiles%\Python312\python.exe") do (
  if not defined PY if exist "%%~C" (
    "%%~C" -c "import sys,tkinter;sys.exit(0 if sys.version_info>=(3,10) else 1)" >nul 2>nul && set "PY=%%~C"
  )
)
if not defined PY (
  for /f "delims=" %%i in ('py -3 -c "import sys,tkinter;print(sys.executable)" 2^>nul') do set "PY=%%i"
)
if not defined PY (
  for /f "delims=" %%i in ('python -c "import sys,tkinter;print(sys.executable)" 2^>nul') do set "PY=%%i"
)
exit /b 0
