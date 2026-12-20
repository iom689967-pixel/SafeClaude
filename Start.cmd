@echo off
setlocal DisableDelayedExpansion
where py.exe >nul 2>&1
if errorlevel 1 goto python
py -3 -I -B "%~dp0install.py" --menu
goto done
:python
where python.exe >nul 2>&1
if errorlevel 1 goto missing
python.exe -I -B "%~dp0install.py" --menu
goto done
:missing
echo Python 3.9+ required. Visit https://www.python.org/downloads/
pause
exit /b 1
:done
if errorlevel 1 (
    pause
    exit /b 1
)
exit /b 0
