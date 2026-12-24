@echo off
REM ===================================================================
REM  lancer_sans_build.bat
REM  Lance l'application depuis les sources, sans generer d'executable.
REM  L'OCR demande un Tesseract portable dans tesseract\ (ou installe).
REM ===================================================================
setlocal
cd /d "%~dp0"
call "%~dp0env.bat"
if errorlevel 1 pause & exit /b 1
".venv\Scripts\python.exe" run.py %*
