@echo off
cd /d D:\projects\brain2v2\ShipV1
start "Brain2 Server" /min ..\.venv\Scripts\python.exe -B main.py serve --host 127.0.0.1 --port 8765
timeout /t 5 /nobreak >nul
start "Brain2 Tunnel" /min "C:\Program Files (x86)\cloudflared\cloudflared.exe" tunnel run brain2
