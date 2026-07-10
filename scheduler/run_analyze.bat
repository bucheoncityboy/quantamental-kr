@echo off
cd /d C:\Users\PC\desktop\ai\엔진
call venv\Scripts\activate.bat
python main.py analyze >> logs\pipeline_%DATE:~0,4%%DATE:~5,2%%DATE:~8,2%.log 2>&1
