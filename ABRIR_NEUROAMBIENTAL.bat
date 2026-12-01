@echo off
setlocal EnableExtensions
chcp 65001 >nul
title NEUROAMBIENTAL IA - Abrir
rem ==========================================================================================
rem  Abre NEUROAMBIENTAL IA en cualquier computadora con Windows, en un solo paso:
rem    1. Si este .bat esta suelto, descarga (clona) el proyecto desde GitHub a su lado.
rem       Si esta dentro del proyecto, lo actualiza (git pull, solo avance rapido).
rem    2. Instala o actualiza las dependencias de Python y compila la interfaz cuando hace falta.
rem    3. Aplica las migraciones de la base local (solo anaden tablas; nunca borran datos).
rem    4. La primera vez, crea el usuario administrador (pide la contrasena sin mostrarla).
rem    5. Inicia el servidor y abre http://127.0.0.1:8000
rem  Requisitos (gratuitos): Git, Python 3.12+ y Node.js 20+ (para compilar la interfaz).
rem  Supabase es opcional: copie su archivo .env a la carpeta del proyecto (nunca se sube a GitHub).
rem ==========================================================================================

set "REPO_URL=https://github.com/yisus-98q/neuroambiental-ia.git"
set "AQUI=%~dp0"

rem --- 0. Requisitos ---------------------------------------------------------------------
set "FALTA="
where git >nul 2>nul || set "FALTA=%FALTA% [Git: https://git-scm.com/download/win]"
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY set "FALTA=%FALTA% [Python: https://www.python.org/downloads/ - marque Add to PATH]"
where npm >nul 2>nul || set "FALTA=%FALTA% [Node.js: https://nodejs.org/]"
if defined FALTA (
  echo [ERROR] Falta instalar:%FALTA%
  echo Instale lo indicado, cierre esta ventana y vuelva a abrir el .bat.
  pause
  exit /b 1
)

rem --- 1. Obtener o actualizar el proyecto ---------------------------------------------------
if exist "%AQUI%backend\app\main.py" (
  set "RAIZ=%AQUI:~0,-1%"
) else (
  set "RAIZ=%AQUI%neuroambiental-ia"
)
if not exist "%RAIZ%\backend\app\main.py" (
  echo === Descargando el proyecto desde GitHub en "%RAIZ%" ===
  git clone "%REPO_URL%" "%RAIZ%" || goto :error
) else (
  echo === Actualizando el proyecto desde GitHub ===
  pushd "%RAIZ%"
  git pull --ff-only || echo [AVISO] No se pudo actualizar - hay cambios locales o no hay internet. Se usa la version actual.
  popd
)

rem --- 1b. Datos traidos de otro equipo: carpeta "llevar" junto a este .bat ----------------------
rem  Solo se copian si en este equipo todavia NO existen; nunca se sobrescriben datos locales.
if exist "%AQUI%llevar\.env" if not exist "%RAIZ%\.env" (
  copy /y "%AQUI%llevar\.env" "%RAIZ%\.env" >nul
  echo [OK] Configuracion .env copiada desde la carpeta llevar.
)
if exist "%AQUI%llevar\data\neuroambiental.db" if not exist "%RAIZ%\data\neuroambiental.db" (
  echo === Copiando sus datos desde la carpeta llevar - base de datos y archivos cargados ===
  robocopy "%AQUI%llevar\data" "%RAIZ%\data" /E /NFL /NDL /NJH /NJS /NP >nul
  if errorlevel 8 goto :error
)

rem --- 1c. Supabase (opcional): la clave se pega aqui y NUNCA se sube a GitHub ------------------
if exist "%RAIZ%\.env" goto :sin_env
if exist "%RAIZ%\.sin_supabase" goto :sin_env
echo.
echo === Supabase - opcional ===
echo Para conectar la replica en la nube, pegue su clave SECRETA y pulse Enter.
echo La encuentra en supabase.com - proyecto neuroambiental-ia - Project Settings - API Keys - Secret keys.
echo Deje vacio y pulse Enter para continuar sin Supabase. No se volvera a preguntar.
set "SBKEY="
set /p "SBKEY=Clave sb_secret_... : "
if not defined SBKEY (
  > "%RAIZ%\.sin_supabase" echo Supabase omitido. Borre este archivo para que el .bat vuelva a preguntar.
  goto :sin_env
)
if not "%SBKEY:~0,10%"=="sb_secret_" (
  echo [AVISO] La clave no empieza por sb_secret_ : no se guarda. Vuelva a abrir el .bat para intentarlo.
  goto :sin_env
)
> "%RAIZ%\.env" echo # Configuracion local. Este archivo esta en .gitignore: nunca se sube a GitHub.
>> "%RAIZ%\.env" echo SUPABASE_URL=https://oafcotkacqkhiibzcvax.supabase.co
>> "%RAIZ%\.env" echo SUPABASE_SECRET_KEY=%SBKEY%
set "SBKEY="
echo [OK] Supabase configurado en "%RAIZ%\.env".
:sin_env

set "BACKEND=%RAIZ%\backend"
set "FRONTEND=%RAIZ%\frontend"
set "PYTHONPATH=%BACKEND%\.deps;%BACKEND%"
set "PYTHONUTF8=1"
pushd "%RAIZ%"
for /f %%h in ('git rev-parse HEAD') do set "COMMIT=%%h"
popd

rem --- 2a. Dependencias de Python (solo si cambiaron) -------------------------------------
set "MARCA_PY=%BACKEND%\.deps\.instalado"
set "REQ_HASH="
for /f "delims=" %%h in ('certutil -hashfile "%BACKEND%\requirements.txt" SHA256 ^| findstr /v ":"') do if not defined REQ_HASH set "REQ_HASH=%%h"
set "PREV_HASH="
if exist "%MARCA_PY%" set /p PREV_HASH=<"%MARCA_PY%"
if not "%REQ_HASH%"=="%PREV_HASH%" (
  echo === Instalando dependencias de Python en backend\.deps - solo la primera vez o si cambian ===
  %PY% -m pip install --disable-pip-version-check --target "%BACKEND%\.deps" --upgrade -r "%BACKEND%\requirements.txt" || goto :error
  > "%MARCA_PY%" echo %REQ_HASH%
)

rem --- 2b. Interfaz: compilar solo si la version cambio -----------------------------------
set "MARCA_WEB=%FRONTEND%\dist\.commit"
set "PREV_WEB="
if exist "%MARCA_WEB%" set /p PREV_WEB=<"%MARCA_WEB%"
if not "%COMMIT%"=="%PREV_WEB%" (
  echo === Compilando la interfaz ===
  pushd "%FRONTEND%"
  call npm install --no-fund --no-audit || (popd & goto :error)
  call npm run build || (popd & goto :error)
  popd
  > "%MARCA_WEB%" echo %COMMIT%
)

rem --- 3. Base de datos local --------------------------------------------------------------
if not exist "%RAIZ%\data" mkdir "%RAIZ%\data"
set "PRIMERA_VEZ="
if not exist "%RAIZ%\data\neuroambiental.db" set "PRIMERA_VEZ=1"
pushd "%BACKEND%"
%PY% -m app.cli migrate || (popd & goto :error)

rem --- 4. Primer administrador ------------------------------------------------------------
if defined PRIMERA_VEZ (
  echo.
  echo === Primera vez en este equipo: cree el usuario administrador ===
  %PY% -m app.cli create-admin --username admin
)

rem --- 5. Iniciar --------------------------------------------------------------------------
if not exist "%RAIZ%\.env" echo [INFO] Sin archivo .env: funciona en local. Para Supabase, copie su .env a "%RAIZ%".
echo.
echo NEUROAMBIENTAL IA en http://127.0.0.1:8000   (cierre esta ventana o pulse Ctrl+C para detener)
start "" http://127.0.0.1:8000
%PY% -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1
popd
exit /b 0

:error
echo.
echo [ERROR] No se pudo completar. Revise el mensaje anterior.
pause
exit /b 1
