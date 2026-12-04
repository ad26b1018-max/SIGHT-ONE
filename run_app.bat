@echo off
title Sight One - Assistive Studio & IVR Study Line
echo ========================================================
echo   Launching Sight One Assistive Platform...
echo   Includes:
echo     [1] Model 1: Classroom Studio (PC / Laptop)
echo     [2] Model 2: Keypad Phone Study Line (IVR)
echo ========================================================
cd /d "%~dp0model1_classroom_studio"
streamlit run sight_one_app.py
pause
