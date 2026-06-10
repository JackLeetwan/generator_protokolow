@echo off

rem Znajdz dzialajace polecenie Python (pomija stub Windows Store)
set PYTHON_CMD=

py -c "import sys" >nul 2>&1
if %errorlevel%==0 set PYTHON_CMD=py

if "%PYTHON_CMD%"=="" (
    python -c "import sys" >nul 2>&1
    if %errorlevel%==0 set PYTHON_CMD=python
)

if "%PYTHON_CMD%"=="" (
    python3 -c "import sys" >nul 2>&1
    if %errorlevel%==0 set PYTHON_CMD=python3
)

if "%PYTHON_CMD%"=="" (
    echo BLAD: Python nie jest zainstalowany.
    echo.
    echo Windows znalazl "python", ale to tylko skrot do Microsoft Store - nie prawdziwy Python.
    echo.
    echo Rozwiazanie:
    echo  1. Pobierz Python 3 ze strony: https://www.python.org/downloads/
    echo  2. Podczas instalacji KONIECZNIE zaznacz: "Add Python to PATH"
    echo  3. Uruchom ten skrypt ponownie
    echo.
    pause
    exit /b 1
)

echo Znaleziono Python: %PYTHON_CMD%
echo.

echo Instalowanie PyInstaller...
%PYTHON_CMD% -m pip install -r requirements_build.txt
if errorlevel 1 (
    echo.
    echo BLAD: Nie udalo sie zainstalowac zaleznosci.
    pause
    exit /b 1
)

echo.
echo Budowanie pliku EXE...
if exist apteka_generator.spec (
    %PYTHON_CMD% -m PyInstaller apteka_generator.spec
) else (
    %PYTHON_CMD% -m PyInstaller ^
      --onefile ^
      --windowed ^
      --name apteka_generator ^
      apteka_generator.py
)

echo.
if exist dist\apteka_generator.exe (
    echo Sukces! Plik gotowy: dist\apteka_generator.exe
) else (
    echo BLAD: Plik EXE nie zostal utworzony.
)
pause
