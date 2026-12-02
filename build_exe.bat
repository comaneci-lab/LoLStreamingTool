@echo off
setlocal
pushd "%~dp0"
if errorlevel 1 (
    echo Failed to open the project directory.
    pause
    exit /b 1
)

python --version >nul 2>&1
if errorlevel 1 (
    echo Python was not found. Install Python or activate the project virtual environment.
    goto :error
)

python -m PyInstaller --version >nul 2>&1
if errorlevel 1 (
    echo PyInstaller was not found in the current Python environment.
    echo Install the project requirements and PyInstaller, then run this file again.
    goto :error
)

python -m PyInstaller LoLStreamingToolv2.spec
if errorlevel 1 goto :error

echo.
echo Build completed: dist\LoLStreamingToolv2\LoLStreamingToolv2.exe
echo Copy settings and keys into dist\LoLStreamingToolv2\_internal before running.
popd
pause
exit /b 0

:error
echo.
echo Build failed.
popd
pause
exit /b 1
