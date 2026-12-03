@echo off
rem ======================================================================
rem  VU3INI YourVoice - release build
rem
rem    build_release.bat            build the version in VERSION
rem    build_release.bat patch      bump 1.0.0 -> 1.0.1, then build
rem    build_release.bat minor      bump 1.0.1 -> 1.1.0, then build
rem    build_release.bat major      bump 1.1.0 -> 2.0.0, then build
rem
rem  Needs (build machine only, not end users): Python 3.11+, uv, git,
rem  bun and Inno Setup 6.3+. Internet is needed to vendor dependencies.
rem  Output: dist\VU3INI_YourVoice_Installer_v<VERSION>.zip
rem
rem  Set VU3INI_BUILD_DIR to change the staging folder. Keep it short:
rem  Windows refuses to load DLLs from paths over 260 characters.
rem ======================================================================
setlocal EnableExtensions
cd /d "%~dp0"

rem ---- host Python (only runs the build scripts) ----------------------
set "HOSTPY="
where py >nul 2>&1 && py -3.11 -c "import sys" >nul 2>&1 && set "HOSTPY=py -3.11"
if not defined HOSTPY where python >nul 2>&1 && set "HOSTPY=python"
if not defined HOSTPY ( echo [ERROR] Python 3.11+ not found. & goto :fail )

rem ---- version ----------------------------------------------------------
if /I "%~1"=="patch" set "BUMP=patch"
if /I "%~1"=="minor" set "BUMP=minor"
if /I "%~1"=="major" set "BUMP=major"
if defined BUMP (
  %HOSTPY% scripts\bump_version.py %BUMP% || goto :fail
)
set /p VERSION=<VERSION
set "VERSION=%VERSION: =%"
echo.
echo ==== Building VU3INI YourVoice v%VERSION%

if not defined VU3INI_BUILD_DIR set "VU3INI_BUILD_DIR=%SystemDrive%\VU3INI_build"
set "PAYLOAD=%VU3INI_BUILD_DIR%\payload"
set "DIST=%~dp0dist"
set "RUNTIMEPY=%PAYLOAD%\runtime\python.exe"

rem ---- tools --------------------------------------------------------------
set "ISCC="
for %%I in ("%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" "%ProgramFiles%\Inno Setup 6\ISCC.exe" "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe") do (
  if exist "%%~I" set "ISCC=%%~I"
)
if not defined ISCC for /f "delims=" %%I in ('where iscc 2^>nul') do set "ISCC=%%I"
if not defined ISCC ( echo [ERROR] Inno Setup 6 not found. Install it from https://jrsoftware.org/isdl.php & goto :fail )
for %%T in (uv git bun) do (
  where %%T >nul 2>&1 || ( echo [ERROR] %%T not found on PATH. & goto :fail )
)

rem ---- 1. vendor everything -------------------------------------------
echo.
echo ==== [1/7] Vendoring runtime, wheels, FFmpeg, VoiceStudio and models
%HOSTPY% scripts\vendor.py --build-dir "%VU3INI_BUILD_DIR%" || goto :fail

rem ---- 2. tests ---------------------------------------------------------
echo.
echo ==== [2/7] Running the verification test suite (offline)
set "VU3INI_PAYLOAD=%PAYLOAD%"
set "VU3INI_E2E=1"
"%RUNTIMEPY%" -I -m pytest tests -q -p no:cacheprovider || goto :fail
set "VU3INI_PAYLOAD="
set "VU3INI_E2E="

rem ---- 3. verify payload ------------------------------------------------
echo.
echo ==== [3/7] Verifying the bundled payload
%HOSTPY% scripts\verify_before_zip.py payload --build-dir "%VU3INI_BUILD_DIR%" --deep || goto :fail

rem ---- 4. installer texts ----------------------------------------------
echo.
echo ==== [4/7] Writing installer licence pages
%HOSTPY% scripts\installer_texts.py || goto :fail

rem ---- 5. compile installer -------------------------------------------
echo.
echo ==== [5/7] Compiling the Windows installer (this takes a while)
if exist "%DIST%\VU3INI_YourVoice_Setup_v%VERSION%*" del /q "%DIST%\VU3INI_YourVoice_Setup_v%VERSION%*"
"%ISCC%" /Qp "/DMyAppVersion=%VERSION%" "/DPayloadDir=%PAYLOAD%" "/DOutputDir=%DIST%" installer\VU3INI_YourVoice.iss || goto :fail

rem ---- 6. verify installer --------------------------------------------
echo.
echo ==== [6/7] Verifying the installer
%HOSTPY% scripts\verify_before_zip.py installer --dist "%DIST%" || goto :fail

rem ---- 7. zip -----------------------------------------------------------
echo.
echo ==== [7/7] Packing VU3INI_YourVoice_Installer_v%VERSION%.zip
%HOSTPY% scripts\make_zip.py --dist "%DIST%" || goto :fail
%HOSTPY% scripts\verify_before_zip.py zip --dist "%DIST%" || goto :fail

echo.
echo ==== Done: %DIST%\VU3INI_YourVoice_Installer_v%VERSION%.zip
endlocal
exit /b 0

:fail
echo.
echo ==== BUILD FAILED. See the messages above.
endlocal
exit /b 1
