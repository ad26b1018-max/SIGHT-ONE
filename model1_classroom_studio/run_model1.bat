@echo off
title Sight One - Accessible Classroom Studio (Model 1)
echo ========================================================
echo   Starting Sight One Classroom Studio (Streamlit)...
echo   Accessibility: High Contrast, Earcons, Audio Tutoring
echo ========================================================
cd /d "%~dp0"
streamlit run sight_one_app.py
pause
