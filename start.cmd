@echo off
setlocal EnableExtensions

set "WORKDIR=%~dp0"
if "%WORKDIR:~-1%"=="\" set "WORKDIR=%WORKDIR:~0,-1%"
cd /d "%WORKDIR%"

set "PORT=8004"
set "ACTION=start"

:parse_args
if "%~1"=="" goto :dispatch
if /i "%~1"=="-start" goto :act_start
if /i "%~1"=="--start" goto :act_start
if /i "%~1"=="-stop" goto :act_stop
if /i "%~1"=="--stop" goto :act_stop
if /i "%~1"=="-restart" goto :act_restart
if /i "%~1"=="--restart" goto :act_restart
if /i "%~1"=="-port" goto :set_port
if /i "%~1"=="--port" goto :set_port
if /i "%~1"=="-p" goto :set_port
if /i "%~1"=="-h" goto :usage
if /i "%~1"=="--help" goto :usage
if "%~1"=="/?" goto :usage
echo Unknown option: %~1
goto :usage

:act_start
set "ACTION=start"
shift
goto :parse_args

:act_stop
set "ACTION=stop"
shift
goto :parse_args

:act_restart
set "ACTION=restart"
shift
goto :parse_args

:set_port
if "%~2"=="" (
    echo Error: Missing value for %~1
    goto :usage
)
set "PORT=%~2"
shift
shift
goto :parse_args

:usage
echo Usage: %~nx0 [-start ^| -stop ^| -restart] [-port ^<port^>]
echo   -start         Start the server in the background (default)
echo   -stop          Stop the running server on the given port
echo   -restart       Stop and start the server on the given port
echo   -port ^<port^>   Port to listen on (default: 8004)
exit /b 1

:dispatch
set "PYTHON=%WORKDIR%\.venv\Scripts\python.exe"
if not exist "%PYTHON%" set "PYTHON=python"
set "PID_FILE=%TEMP%\home-office-banking-server-%PORT%.pid"
set "LOG_OUT=%TEMP%\home-office-banking-server-%PORT%.out.log"
set "LOG_ERR=%TEMP%\home-office-banking-server-%PORT%.err.log"

if /i "%ACTION%"=="start" goto :do_start
if /i "%ACTION%"=="stop" goto :do_stop
if /i "%ACTION%"=="restart" goto :do_restart
goto :usage

:do_start
call :start_server
exit /b %ERRORLEVEL%

:do_stop
call :stop_server
exit /b %ERRORLEVEL%

:do_restart
call :stop_server
powershell -NoProfile -Command "$deadline = (Get-Date).AddSeconds(5); while ((Get-Date) -lt $deadline) { if (-not (Get-NetTCPConnection -LocalPort %PORT% -State Listen -ErrorAction SilentlyContinue)) { break }; Start-Sleep -Milliseconds 200 }"
call :start_server
exit /b %ERRORLEVEL%

:stop_server
set "STOPPED=0"

if not exist "%PID_FILE%" goto :stop_by_port
set "PID="
set /p PID=<"%PID_FILE%"
if defined PID (
    taskkill /PID %PID% /T /F >nul 2>&1
    if not errorlevel 1 (
        echo Stopped server process ^(PID %PID%^).
        set "STOPPED=1"
    )
)
del /f /q "%PID_FILE%" >nul 2>&1

:stop_by_port
for /f "usebackq delims=" %%a in (`powershell -NoProfile -Command "Get-NetTCPConnection -LocalPort %PORT% -State Listen -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess -Unique"`) do (
    if not "%%a"=="0" (
        taskkill /PID %%a /T /F >nul 2>&1
        if not errorlevel 1 (
            echo Stopped process listening on port %PORT% ^(PID %%a^).
            set "STOPPED=1"
        )
    )
)

if "%STOPPED%"=="0" echo No server running on port %PORT%.
exit /b 0

:start_server
set "EXISTING_PID="
for /f "usebackq delims=" %%a in (`powershell -NoProfile -Command "Get-NetTCPConnection -LocalPort %PORT% -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty OwningProcess"`) do set "EXISTING_PID=%%a"
if defined EXISTING_PID goto :already_running

del /f /q "%PID_FILE%" >nul 2>&1
powershell -NoProfile -Command "$p = Start-Process -FilePath '%PYTHON%' -ArgumentList '-m','uvicorn','web.app:app','--host','127.0.0.1','--port','%PORT%' -WorkingDirectory '%WORKDIR%' -WindowStyle Hidden -RedirectStandardOutput '%LOG_OUT%' -RedirectStandardError '%LOG_ERR%' -PassThru; if ($p) { Set-Content -Path '%PID_FILE%' -Value $p.Id -Encoding ASCII }"

set "NEW_PID="
if exist "%PID_FILE%" set /p NEW_PID=<"%PID_FILE%"
if not defined NEW_PID (
    echo Failed to launch server process.
    exit /b 1
)

powershell -NoProfile -Command "$deadline = (Get-Date).AddSeconds(15); while ((Get-Date) -lt $deadline) { if (Get-NetTCPConnection -LocalPort %PORT% -State Listen -ErrorAction SilentlyContinue) { exit 0 }; if (-not (Get-Process -Id %NEW_PID% -ErrorAction SilentlyContinue)) { exit 1 }; Start-Sleep -Milliseconds 250 }; if (Get-Process -Id %NEW_PID% -ErrorAction SilentlyContinue) { exit 0 } else { exit 1 }"
if errorlevel 1 (
    echo Failed to start server. Check logs:
    echo   %LOG_ERR%
    del /f /q "%PID_FILE%" >nul 2>&1
    exit /b 1
)

echo Server started on http://127.0.0.1:%PORT% (PID %NEW_PID%).
echo Logs: %LOG_OUT%
echo       %LOG_ERR%
exit /b 0

:already_running
echo.
echo Hinweis: Der Server laeuft bereits auf http://127.0.0.1:%PORT% (PID %EXISTING_PID%).
echo Zum Neustarten bitte "%~nx0 -restart" verwenden.
echo.
powershell -NoProfile -Command "$c = (Get-CimInstance Win32_Process -Filter ('ProcessId=' + $PID)).ParentProcessId; $gp = (Get-CimInstance Win32_Process -Filter ('ProcessId=' + $c)).ParentProcessId; if ((Get-Process -Id $gp -ErrorAction SilentlyContinue).ProcessName -eq 'explorer') { exit 0 } else { exit 1 }" >nul 2>&1
if not errorlevel 1 pause
exit /b 1
