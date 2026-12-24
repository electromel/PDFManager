@echo off
REM ===================================================================
REM  env.bat - Prepare l'environnement Python du projet (.venv)
REM  Appele par build.bat et lancer_sans_build.bat.
REM
REM  L'environnement est recree si requirements.txt a change, ou si le
REM  dossier a ete copie ou deplace (.venv contient des chemins absolus).
REM ===================================================================
cd /d "%~dp0"
REM Chemin complet : lance depuis Git Bash, "find" designerait l'outil Unix.
set "FIND=%SystemRoot%\System32\find.exe"
fc /b requirements.txt ".venv\requirements.txt" >nul 2>&1 || goto create
"%FIND%" /I "%~dp0.venv" ".venv\pyvenv.cfg" >nul 2>&1 || goto create
exit /b 0

:create
echo Creation de l'environnement Python (.venv)...
if exist ".venv" rmdir /S /Q ".venv"
if exist ".venv" ping -n 3 127.0.0.1 >nul
if exist ".venv" rmdir /S /Q ".venv"
python -m venv .venv
if errorlevel 1 goto no_python
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt
if errorlevel 1 goto err_deps
copy /Y requirements.txt ".venv\requirements.txt" >nul
exit /b 0

:no_python
echo ERREUR : Python introuvable. Installez Python 3.10 ou plus recent.
exit /b 1

:err_deps
echo ERREUR lors de l'installation des dependances.
exit /b 1
