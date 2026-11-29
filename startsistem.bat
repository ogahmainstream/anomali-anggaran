@echo off
title Anomali Anggaran - Server Lokal (Port 7860)
cd /d "%~dp0"

echo ======================================================================
echo ANOMALI ANGGARAN: SERVER LOKAL PORTAL PENGAWASAN PUBLIK
echo ======================================================================
echo.

if not exist "venv\Scripts\python.exe" (
    echo [ERROR] Virtual environment lokal tidak ditemukan di:
    echo %~dp0venv\Scripts\python.exe
    echo.
    echo Pastikan venv lokal telah terpasang dengan benar sebelum menjalankan sistem.
    echo.
    pause
    exit /b 1
)

echo [1/3] Lingkungan virtual lokal terverifikasi.
echo [2/3] Menyiapkan pemantau kesiapan server di latar belakang...

start "" /b "venv\Scripts\python.exe" -c "import socket, time, webbrowser; f = lambda: next((True for _ in range(60) if not time.sleep(0.6) and socket.socket().connect_ex(('127.0.0.1', 7860)) == 0), False); f() and webbrowser.open('http://127.0.0.1:7860/')"

echo [3/3] Memulai server Uvicorn (FastAPI + YOLOv8 + SQLite)...
echo.
echo ======================================================================
echo STATUS: Server sedang berjalan di http://127.0.0.1:7860/
echo PETUNJUK: Peramban (browser) akan terbuka otomatis setelah server siap.
echo MATIKAN: Tekan Ctrl + C pada jendela ini atau tutup jendela untuk berhenti.
echo ======================================================================
echo.

".\venv\Scripts\python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port 7860

echo.
echo Server telah dinonaktifkan.
pause
