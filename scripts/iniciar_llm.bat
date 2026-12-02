@echo off
rem Modelo de lenguaje libre LOCAL para NEURO AGENT CORE (llama.cpp, opcional).
rem Si no se inicia, el asistente usa su red local de intenciones (modo alternativo).
rem Rutas por defecto (cambie con variables de entorno antes de llamar):
rem   NEURO_LLAMA_DIR   carpeta con llama-server.exe        (D:\neuro_runtime\llama)
rem   NEURO_LLM_GGUF    modelo .gguf                         (Qwen2.5-0.5B-Instruct Q4_K_M, Apache 2.0)
rem En el equipo de 16 GB use un modelo mayor (p. ej. qwen2.5-1.5b-instruct-q4_k_m.gguf).
rem En el .env del proyecto: NEURO_LLM_ENABLED=1 y NEURO_LLM_URL=http://127.0.0.1:8081
if "%NEURO_LLAMA_DIR%"=="" set "NEURO_LLAMA_DIR=D:\neuro_runtime\llama"
if "%NEURO_LLM_GGUF%"=="" set "NEURO_LLM_GGUF=D:\neuro_runtime\modelos\qwen2.5-0.5b-instruct-q4_k_m.gguf"
if not exist "%NEURO_LLAMA_DIR%\llama-server.exe" (
  echo [ERROR] No existe %NEURO_LLAMA_DIR%\llama-server.exe
  exit /b 1
)
if not exist "%NEURO_LLM_GGUF%" (
  echo [ERROR] No existe el modelo %NEURO_LLM_GGUF%
  exit /b 1
)
rem Solo escucha en 127.0.0.1: no queda expuesto a la red. -t 2 hilos y 2048 de contexto: cabe en 4 GB.
"%NEURO_LLAMA_DIR%\llama-server.exe" -m "%NEURO_LLM_GGUF%" --host 127.0.0.1 --port 8081 -c 2048 -t 2 --no-webui
