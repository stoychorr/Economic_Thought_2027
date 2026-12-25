@echo off
rem Builds nacid_viewer.exe from nacid_viewer_gui.py. Double-click this file and wait a few minutes.
rem Run it again whenever you change nacid_viewer_gui.py or nacid_audit_app.py.
rem Everything the build says goes to build_log.txt in this folder.
setlocal
cd /d "%~dp0"
title Building nacid_viewer.exe

for %%F in (nacid_viewer_gui.py nacid_audit_app.py nacid_viewer.ico nacid_viewer.png nacid_viewer.spec) do (
    if not exist "%%F" (
        echo %%F is missing. Keep every file of the kit in this one folder.
        goto :fail
    )
)

rem ---- find a Python that has Tk. The test also skips the empty "python" shortcut of the Microsoft Store.
set "PY="
py -3 -c "import tkinter" >nul 2>nul
if not errorlevel 1 set "PY=py -3"
if not defined PY (
    python -c "import tkinter" >nul 2>nul
    if not errorlevel 1 set "PY=python"
)
if not defined PY (
    echo Python was not found.
    echo If you use Anaconda, open "Anaconda Prompt", go to this folder with cd and type build_viewer_exe.bat
    goto :fail
)

rem ---- same pandas as the one your scripts already run on, so the exe behaves like the script
set "PANDAS=pandas"
for /f "delims=" %%V in ('%PY% -c "import pandas;print(pandas.__version__)" 2^>nul') do set "PANDAS=pandas==%%V"

echo [1/3] Preparing a small, clean Python environment in .build_env
if not exist ".build_env\Scripts\python.exe" %PY% -m venv .build_env >nul 2>nul
set "VPY=.build_env\Scripts\python.exe"
if not exist "%VPY%" set "VPY=%PY%"
%VPY% -c "import tkinter" >nul 2>nul
if errorlevel 1 set "VPY=%PY%"
if "%VPY%"=="%PY%" echo       A clean environment could not be made, your main Python is used instead.

echo [2/3] Installing PyInstaller, %PANDAS% and openpyxl. The first run downloads about 60 MB.
echo ==== %date% %time% pip ==== > build_log.txt
%VPY% -m pip install --disable-pip-version-check pyinstaller "%PANDAS%" openpyxl >> build_log.txt 2>&1
if errorlevel 1 (
    echo pip could not install the packages. Check the internet connection and try again.
    call :tail
    goto :fail
)

if exist nacid_viewer.exe del /q nacid_viewer.exe >nul 2>nul
if exist nacid_viewer.exe (
    echo nacid_viewer.exe is open. Close the viewer and run this file again.
    goto :fail
)

echo [3/3] Building nacid_viewer.exe
echo       This takes one to five minutes and the window stays quiet meanwhile. Please wait.
set "NACID_VIEWER_FOLDER="
echo ==== %date% %time% single file ==== >> build_log.txt
%VPY% -m PyInstaller --noconfirm --clean --distpath . --workpath .build_tmp nacid_viewer.spec >> build_log.txt 2>&1
rem antivirus removes a file a moment after it is written, so look twice
ping -n 5 127.0.0.1 >nul
if exist nacid_viewer.exe goto :single_ok

echo.
echo       The single-file exe could not be made, or it was removed right after it was made.
echo       The usual cause is antivirus, which distrusts freshly built single-file programs.
echo       Building the folder version instead. Again a few quiet minutes.
set "NACID_VIEWER_FOLDER=1"
echo ==== %date% %time% folder ==== >> build_log.txt
%VPY% -m PyInstaller --noconfirm --clean --distpath . --workpath .build_tmp nacid_viewer.spec >> build_log.txt 2>&1
ping -n 5 127.0.0.1 >nul
if exist "nacid_viewer_app\nacid_viewer.exe" goto :folder_ok
call :tail
goto :fail

:single_ok
rmdir /s /q .build_tmp >nul 2>nul
echo.
echo Done. nacid_viewer.exe is in
echo     %cd%
echo You can move or copy the exe anywhere, it needs nothing else next to it.
echo.
pause
exit /b 0

:folder_ok
rmdir /s /q .build_tmp >nul 2>nul
echo.
echo Done. The program is the folder
echo     %cd%\nacid_viewer_app
echo Start nacid_viewer.exe inside it. Keep the folder whole, you can move it anywhere.
echo For the desktop, right-click the exe and choose Send to, Desktop.
echo.
pause
exit /b 0

:tail
echo.
echo ---- last lines of build_log.txt ----
%VPY% -c "import io,sys;sys.stdout.write(''.join(io.open('build_log.txt',errors='replace').readlines()[-25:]))"
echo ---- end ----
exit /b 0

:fail
echo.
echo The build did not finish. The lines above say why, the full story is in build_log.txt in this folder.
echo.
pause
exit /b 1
