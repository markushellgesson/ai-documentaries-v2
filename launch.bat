@echo off
:: ============================================================
::  AI Documentaries - launch.bat
::  Dubbelklicka for att starta server + webblasare.
::  Anropas ocksa av sig sjalv med argumentet SERVER for att
::  kora i det synliga serverfonstret.
:: ============================================================

if /i "%~1"=="SERVER" goto :SERVER_MODE

:: ============================================================
::  LAUNCHER-LAGE  (kors nar du dubbelklickar)
:: ============================================================
setlocal
set "PROJECT_DIR=%~dp0"
set "SELF=%~f0"
set "PORT=8000"
set "URL=http://localhost:%PORT%"

cd /d "%PROJECT_DIR%"

echo.
echo  === AI Documentaries - Launcher ===
echo.

:: Kontrollera Python
where python >nul 2>&1
if errorlevel 1 (
    echo  FEL: Python hittades inte i PATH.
    echo  Installera Python och se till att det ar i PATH.
    echo.
    pause
    exit /b 1
)
for /f "tokens=*" %%v in ('python --version 2^>^&1') do echo  Python: %%v

:: Kontrollera och installera beroenden
echo.
echo  [1/3] Kontrollerar beroenden...
python -m pip install -e . -q --disable-pip-version-check
if errorlevel 1 (
    echo.
    echo  VARNING: pip install returnerade ett fel - fortsatter anda.
    echo  Kolla serverfonstret om nagot inte startar korrekt.
)
echo        Beroenden OK.

:: Starta synligt serverfonstret
echo.
echo  [2/3] Startar serverfonstret...
start "AI Documentaries - Server" "%SELF%" SERVER

:: Polla tills servern svarar
echo.
echo  [3/3] Vantar pa servern pa port %PORT%...
set /a TRIES=0
:WAIT_LOOP
    set /a TRIES+=1
    if %TRIES% GTR 40 (
        echo.
        echo  TIMEOUT: Servern svarade inte inom 40 sekunder.
        echo  Kolla serverfonstret for felmeddelanden.
        echo  Oppnar %URL% anda - ladda om sidan nar servern ar klar.
        goto :OPEN
    )
    timeout /t 1 /nobreak >nul
    curl -s -o nul -w "%%{http_code}" "%URL%" 2>nul | findstr /r "^200" >nul
    if not errorlevel 1 goto :OPEN
    set /p =.< nul
    goto :WAIT_LOOP

:OPEN
echo.
echo  Servern ar redo. Oppnar %URL% i webblasaren...
echo.
start "" "%URL%"
endlocal
exit /b 0


:: ============================================================
::  SERVER-LAGE  (kors i det synliga serverfonstret)
:: ============================================================
:SERVER_MODE
title AI Documentaries - Server  [http://localhost:8000]
cd /d "%~dp0"

echo.
echo  ================================================================
echo    AI DOCUMENTARIES  --  Server
echo  ================================================================
echo    URL      : http://localhost:8000
echo    Katalog  : %CD%
echo    Loggniva : INFO  (alla requests loggas)
echo    Reload   : PA  (andras i src/ startar om automatiskt)
echo  ================================================================
echo.
echo  Startar uvicorn...
echo.

python -m uvicorn ai_docs.main:app ^
    --host 0.0.0.0 ^
    --port 8000 ^
    --reload ^
    --reload-dir src ^
    --log-level info ^
    --access-log

:: Hamnar har om servern kraschade eller stangdes
set "EXIT_CODE=%ERRORLEVEL%"
echo.
echo  ================================================================
if %EXIT_CODE% EQU 0 (
    echo    Servern stangdes normalt  [exitkod: %EXIT_CODE%]
) else (
    echo    !!! SERVERN KRASCHADE  [exitkod: %EXIT_CODE%] !!!
    echo.
    echo    Rulla upp i det har fonstret for att se felmeddelandet.
    echo    Vanliga orsaker:
    echo      - Port 8000 redan upptagen  ^(kors: netstat -ano ^| findstr 8000^)
    echo      - Syntaxfel i koden        ^(se traceback ovan^)
    echo      - Saknad .env-fil          ^(kopiera .env.example till .env^)
)
echo.
echo    Tryck valfri tangent for att stanga det har fonstret.
echo  ================================================================
echo.
pause >nul
goto :EOF
