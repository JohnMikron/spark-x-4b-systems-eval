@echo off
setlocal
cd /d "%~dp0"

echo [WebSocketTelemetry] Starting WebSocket telemetry server...

rem Start the Python WebSocket telemetry engine in the background.
start /b python telemetry_websocket_server.py

rem Give the server a moment to bind the port before opening the browser.
timeout /t 2 /nobreak >nul

start "" "http://127.0.0.1:8910/dashboard"

echo [WebSocketTelemetry] WebSocket server running in the background.
echo [WebSocketTelemetry] Dashboard opened to http://127.0.0.1:8910/dashboard
pause
