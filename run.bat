@echo off
setlocal
cd /d "%~dp0"

set VENV_PY=.venv\Scripts\python.exe
set PIP_DISABLE_PIP_VERSION_CHECK=1

if not exist "%VENV_PY%" (
echo Creating virtual environment...
py -m venv .venv
if errorlevel 1 goto venv_error
)

"%VENV_PY%" -m pip --version >nul 2>nul
if errorlevel 1 (
echo Existing virtual environment has a broken pip install. Rebuilding .venv...
py -m venv --clear .venv
if errorlevel 1 goto venv_error
)

"%VENV_PY%" -m ensurepip --upgrade
if errorlevel 1 goto pip_error

"%VENV_PY%" -m pip install --no-warn-script-location -r requirements.txt
if errorlevel 1 goto maybe_run

"%VENV_PY%" main.py
goto end

:maybe_run
echo.
echo Dependency installation reported an error. Checking whether the required packages are already usable...
"%VENV_PY%" -c "import PyQt6, dotenv, google.genai, httpx"
if errorlevel 1 goto install_error
echo Required packages are importable, starting the app anyway.
"%VENV_PY%" main.py
goto end

:venv_error
echo.
echo Could not create the virtual environment. Make sure Python is installed and the "py" launcher works.
goto fail

:pip_error
echo.
echo Could not bootstrap pip inside .venv.
goto fail

:install_error
echo.
echo Could not install dependencies. Close any Python or pip windows using this folder, then rerun this file.
echo If the same pip lock error appears again, delete the local code_exam_trainer\.venv folder and rerun run.bat.
goto fail

:fail
pause
exit /b 1

:end
pause
