@echo off
setlocal EnableExtensions DisableDelayedExpansion
chcp 65001 >nul
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
cd /d "%~dp0.."
if not "%RENPYLENS_ACTION%"=="build" if not "%RENPYLENS_ACTION%"=="prompt_lab" if not defined RENPYLENS_DESKTOP if exist "%CD%\RenpyLens.exe" goto portable_desktop
set "RENPYLENS_SELECTED_PYTHON="

rem RENPYLENS_PYTHON accepts a full path to a specific interpreter.
if not defined RENPYLENS_PYTHON goto auto_detect
call :try_python "%RENPYLENS_PYTHON%"
goto python_selected

:auto_detect
if "%RENPYLENS_ACTION%"=="build" call :try_python "%CD%\.venv-build\Scripts\python.exe"
for %%P in ("%CD%\.venv\Scripts\python.exe" "%CD%\venv\Scripts\python.exe" "%VIRTUAL_ENV%\Scripts\python.exe" "%CONDA_PREFIX%\python.exe") do call :try_python "%%~P"

rem Retain support for Conda installations outside the standard locations.
if defined CONDA_BAT for %%C in ("%CONDA_BAT%") do for %%R in ("%%~dpC..") do call :try_conda "%%~fR"
if defined CONDA_EXE for %%C in ("%CONDA_EXE%") do for %%R in ("%%~dpC." "%%~dpC..") do call :try_conda "%%~fR"
for %%C in (conda.exe conda.bat) do call :try_conda_command "%%~$PATH:C"
for %%R in ("%USERPROFILE%" "%LOCALAPPDATA%" "%ProgramData%" "%ProgramFiles%" "%SystemDrive%\") do (
    for %%D in (miniconda3 anaconda3 miniforge3) do call :try_conda "%%~R\%%D"
)
for %%P in (python.exe python3.exe) do call :try_python "%%~$PATH:P"
if defined RENPYLENS_SELECTED_PYTHON goto python_selected
for /f "delims=" %%P in ('py -3 -c "import sys; print(sys.executable)" 2^>nul') do call :try_python "%%P"

:python_selected
if not defined RENPYLENS_SELECTED_PYTHON (
    if defined RENPYLENS_PYTHON if exist "%RENPYLENS_PYTHON%" "%RENPYLENS_PYTHON%" "src\desktop_launcher.py" --check-source-python
    echo [ERROR] A compatible Python 3.11+ runtime was not found.
    echo Use an environment matching the required native plugins, or set RENPYLENS_PYTHON explicitly.
    pause
    exit /b 1
)

rem Conda DLLs also need to be discoverable without an activated Prompt.
for %%P in ("%RENPYLENS_SELECTED_PYTHON%") do set "RENPYLENS_PYTHON_DIR=%%~dpP"
set "PATH=%RENPYLENS_PYTHON_DIR%;%RENPYLENS_PYTHON_DIR%Scripts;%RENPYLENS_PYTHON_DIR%Library\bin;%PATH%"
set "RENPYLENS_PYTHON=%RENPYLENS_SELECTED_PYTHON%"
if "%RENPYLENS_ACTION%"=="build" goto build
if "%RENPYLENS_ACTION%"=="prompt_lab" (
    "%RENPYLENS_SELECTED_PYTHON%" "scripts\prompt_lab.py" %*
    exit /b
)

echo Python: "%RENPYLENS_SELECTED_PYTHON%"
"%RENPYLENS_SELECTED_PYTHON%" "src\desktop_launcher.py" %*
set "RENPYLENS_EXIT_CODE=%ERRORLEVEL%"
if not "%RENPYLENS_EXIT_CODE%"=="0" pause
exit /b %RENPYLENS_EXIT_CODE%

:portable_desktop
start "" /B "%CD%\RenpyLens.exe" %*
exit /b %ERRORLEVEL%

:build
echo Building RenpyLens portable desktop and ZIP...
echo Python: "%RENPYLENS_SELECTED_PYTHON%"
"%RENPYLENS_SELECTED_PYTHON%" build.py %*
set "RENPYLENS_EXIT_CODE=%ERRORLEVEL%"
echo.
if "%RENPYLENS_EXIT_CODE%"=="0" (
    echo [OK] Build finished successfully.
) else (
    echo [ERROR] Build failed. Exit code: %RENPYLENS_EXIT_CODE%
)
pause
exit /b %RENPYLENS_EXIT_CODE%

:try_python
if defined RENPYLENS_SELECTED_PYTHON exit /b 0
if "%~1"=="" exit /b 0
if not exist "%~1" exit /b 0
if "%RENPYLENS_ACTION%"=="build" (
    "%~1" -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>&1
) else (
    "%~1" "src\desktop_launcher.py" --check-source-python >nul 2>&1
)
if errorlevel 1 exit /b 0
set "RENPYLENS_SELECTED_PYTHON=%~f1"
exit /b 0

:try_conda
call :try_python "%~1\envs\renpylens\python.exe"
call :try_python "%~1\python.exe"
exit /b 0

:try_conda_command
if "%~1"=="" exit /b 0
for %%R in ("%~dp1." "%~dp1..") do call :try_conda "%%~fR"
exit /b 0
