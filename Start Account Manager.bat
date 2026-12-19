@echo off
where pyw >nul 2>nul
if errorlevel 1 (
    echo Python is not installed. Get it from python.org, then run this again.
    pause
    exit /b 1
)
start "" pyw "%~dp0account_manager.pyw"
