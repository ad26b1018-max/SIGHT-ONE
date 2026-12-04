@echo off
title Sight One - IVR Study Line (Model 2)
echo ========================================================
echo   Sight One IVR Study Line (2G Keypad Phone System)
echo ========================================================
echo [1] Run Interactive Keypad Phone Call Simulator (Test immediately)
echo [2] Start Twilio Flask IVR Server
echo [3] Generate Lesson Data from Whiteboard Image
echo ========================================================
set /p choice="Enter choice (1, 2, or 3): "

cd /d "%~dp0"
if "%choice%"=="1" (
    python ivr_simulator.py
) else if "%choice%"=="2" (
    python ivr_server.py
) else if "%choice%"=="3" (
    python generate_lesson.py
) else (
    echo Invalid choice. Starting simulator...
    python ivr_simulator.py
)
pause
