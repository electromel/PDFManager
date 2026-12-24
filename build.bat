@echo off
REM ===================================================================
REM  build.bat - Generation de l'executable autonome de PDF Manager
REM
REM    build.bat         double-clic : attend une touche a la fin
REM    build.bat auto    sans pause (lancement automatique)
REM
REM  Pre-requis : Python 3.10+, Tesseract-OCR copie dans tesseract\
REM  Sortie     : dist\PDFManager\PDFManager.exe
REM
REM  L'executable n'est livre que si les tests passent, puis si
REM  l'executable lui-meme reussit son autotest.
REM ===================================================================
setlocal
cd /d "%~dp0"
set "AUTO=%~1"

REM Sortie toujours dans le dossier du depot principal (meme depuis un worktree)
set "OUTDIR=C:\Users\reyna\OneDrive\Documents\Claude\PDFManager\dist"
REM PyInstaller genere d'abord dans un dossier LOCAL (hors OneDrive) : ecrire
REM directement dans dist\ (synchronise) peut produire un exe incomplet
REM (base_library.zip manquant -> "Failed to start embedded python
REM interpreter!"). La sortie est ensuite copiee vers dist\ via robocopy.
set "WORKDIR=%TEMP%\GPDF_build"
set "STAGEDIR=%TEMP%\GPDF_dist"
set "REPORT=%TEMP%\GPDF_autotest.txt"
set "PY=.venv\Scripts\python.exe"
REM Chemin complet : lance depuis Git Bash, "find" designerait l'outil Unix.
set "FIND=%SystemRoot%\System32\find.exe"

if not exist "tesseract\tesseract.exe" goto no_tess
for %%L in (eng fra) do call :model %%L
if not exist "tessdata\eng.traineddata" goto no_model

echo.
echo [1/5] Environnement Python...
call "%~dp0env.bat"
if errorlevel 1 goto failed

echo.
echo [2/5] Tests...
"%PY%" tests\run.py
if errorlevel 1 goto err_tests

echo.
echo [3/5] Generation de l'executable (dossier local)...
if exist "%STAGEDIR%\PDFManager" rmdir /S /Q "%STAGEDIR%\PDFManager" >nul 2>&1
REM Date de build affichee dans la barre de titre (fichier genere, non versionne)
powershell -NoProfile -Command "'BUILD_DATE = \"' + (Get-Date -Format 'dd/MM/yyyy HH:mm') + '\"' | Set-Content -Encoding ASCII 'pdf_manager\_build_info.py'"
"%PY%" -m PyInstaller PDFManager.spec --noconfirm --clean --log-level WARN --distpath "%STAGEDIR%" --workpath "%WORKDIR%"
if errorlevel 1 goto err_build
if not exist "%STAGEDIR%\PDFManager\_internal\base_library.zip" goto err_incomplete

echo.
echo [4/5] Autotest de l'executable...
if exist "%REPORT%" del "%REPORT%"
start "" /wait "%STAGEDIR%\PDFManager\PDFManager.exe" --autotest "%REPORT%"
set "RESULT=%ERRORLEVEL%"
if exist "%REPORT%" type "%REPORT%"
if not "%RESULT%"=="0" goto err_autotest

echo.
echo [5/5] Copie vers dist\PDFManager...
call :close_app
if errorlevel 1 goto err_running
robocopy "%STAGEDIR%\PDFManager" "%OUTDIR%\PDFManager" /MIR /R:5 /W:2 /NFL /NDL /NJH /NP >nul
REM robocopy : code retour inferieur a 8 = succes.
if errorlevel 8 goto err_copy
if not exist "%OUTDIR%\PDFManager\_internal\base_library.zip" goto err_copy

echo.
echo Termine.
echo Executable : %OUTDIR%\PDFManager\PDFManager.exe
echo Lancement par double-clic, sans installation.
echo.
if /I not "%AUTO%"=="auto" pause
exit /b 0

REM ------------------------------------------------------------ outils --
:model
REM Modele de langue : copie depuis Tesseract, sinon telechargement.
if exist "tessdata\%1.traineddata" exit /b 0
if not exist "tessdata" mkdir "tessdata"
for %%D in ("tesseract\tessdata" "C:\Program Files\Tesseract-OCR\tessdata") do if not exist "tessdata\%1.traineddata" if exist "%%~D\%1.traineddata" copy /Y "%%~D\%1.traineddata" "tessdata\%1.traineddata" >nul
if exist "tessdata\%1.traineddata" exit /b 0
powershell -NoProfile -Command "try { Invoke-WebRequest -UserAgent 'Mozilla/5.0' -Uri 'https://cdn.jsdelivr.net/gh/tesseract-ocr/tessdata_fast@main/%1.traineddata' -OutFile 'tessdata\%1.traineddata' } catch {}"
exit /b 0

:close_app
REM Fermeture demandee normalement, jamais forcee : PDF Manager propose alors
REM d'enregistrer les documents modifies. Attente maximale : deux minutes.
tasklist /FI "IMAGENAME eq PDFManager.exe" /NH 2>nul | "%FIND%" /I "PDFManager.exe" >nul || exit /b 0
echo PDF Manager est ouvert : fermeture demandee.
echo S'il vous pose une question, repondez-y : la copie attend.
taskkill /IM PDFManager.exe >nul 2>&1
for /L %%N in (1,1,60) do (
    tasklist /FI "IMAGENAME eq PDFManager.exe" /NH 2>nul | "%FIND%" /I "PDFManager.exe" >nul || exit /b 0
    ping -n 3 127.0.0.1 >nul
)
exit /b 1

REM ------------------------------------------------------------ erreurs --
:no_tess
echo ERREUR : tesseract\tesseract.exe introuvable.
echo Copiez le contenu de Tesseract-OCR dans le dossier tesseract\ puis relancez.
echo Voir README.md, section "Tesseract".
goto failed

:no_model
echo ERREUR : modele de langue tessdata\eng.traineddata introuvable.
goto failed

:err_tests
echo ERREUR : des tests echouent, l'executable n'est pas genere.
goto failed

:err_build
echo ERREUR lors de la generation PyInstaller.
goto failed

:err_incomplete
echo ERREUR : sortie PyInstaller incomplete (base_library.zip manquant).
echo Relancez build.bat ; si cela persiste, verifiez l'antivirus.
goto failed

:err_autotest
echo ERREUR : l'executable genere ne passe pas son autotest.
echo La version presente dans dist\ n'a pas ete remplacee.
goto failed

:err_running
echo ERREUR : PDF Manager est toujours ouvert. Fermez-le puis relancez build.bat.
goto failed

:err_copy
echo ERREUR lors de la copie vers dist\PDFManager.
echo Fermez l'application si elle est ouverte, mettez OneDrive en pause,
echo puis relancez build.bat.
goto failed

:failed
if /I not "%AUTO%"=="auto" pause
exit /b 1
