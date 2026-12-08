@echo off
setlocal
set "EXE=%~dp0bin\codesym.exe"
if not exist "%EXE%" (
    set "EXE=%~dp0..\..\target\release\codesym.exe"
)
if not exist "%EXE%" (
    if defined CARGO_TARGET_DIR (
        set "EXE=%CARGO_TARGET_DIR%\release\codesym.exe"
    )
)
if not exist "%EXE%" (
    echo [codesym] release binary not found. Run: cargo build --release 1>&2
    exit /b 3
)
if "%~1"=="" (
    "%EXE%" --help
    exit /b %ERRORLEVEL%
)
"%EXE%" %*
exit /b %ERRORLEVEL%
