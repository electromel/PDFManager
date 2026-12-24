@echo off
REM ===================================================================
REM  telecharger_langues.bat
REM  Telecharge des modeles de langue dans tessdata\ et controle leur
REM  empreinte. build.bat les embarque ensuite dans l'application.
REM
REM    telecharger_langues.bat            anglais et francais
REM    telecharger_langues.bat deu ita    langues au choix, par leur code
REM ===================================================================
setlocal
cd /d "%~dp0"
call "%~dp0env.bat"
if errorlevel 1 goto failed
set "WANTED=%*"
if not defined WANTED set "WANTED=eng fra"
".venv\Scripts\python.exe" -m pdf_manager.core.languages tessdata %WANTED%
if errorlevel 1 goto failed
echo.
echo Modeles presents dans tessdata\ :
dir /b "tessdata\*.traineddata"
pause
exit /b 0

:failed
pause
exit /b 1
