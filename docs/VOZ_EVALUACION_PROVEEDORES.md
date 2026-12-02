# NEUROVOICE · Evaluación de proveedores de voz (STT y TTS)

Estado: **arquitectura preparada; voz definitiva pendiente** (se elige al final, tras comprobar todo el sistema).
Fecha: 2026-12-02. Equipo de referencia: laptop de 16 GB (perfil «estándar»); el equipo de 4 GB no sirve para modelos de voz locales.

> **Qué está medido y qué no.** Lo único *medido* en este proyecto es lo que hace la página «Prueba comparativa de voz»
> (NEUROVOICE → latencia hasta que suena y duración, con una frase fija, en el equipo donde se abra). Las cifras de tamaño de
> modelo y memoria de la tabla son las que **declaran los proyectos de origen** (según recuerda quien escribe esto; hay que
> **verificarlas** al instalar). **No se ha instalado ni medido ninguna alternativa local.** No se inventó ninguna latencia.

## Arquitectura (ya implementada)

```
FloatingAssistant (núcleo conversacional)  ──usa──►  SttProvider / TtsProvider   (assistant/voice/types.ts)
                                                         ├─ webSpeech.ts   · STT del navegador + TTS speechSynthesis   (implementados)
                                                         └─ <nuevo>.ts     · Vosk / Whisper local / Piper … (se añade a voice/index.ts)
```

- Cambiar de proveedor = implementar la interfaz y registrarlo en `voice/index.ts`; el asistente y el agente no cambian.
- El texto reconocido entra al **mismo** agente (`/api/neurovoice/agent`); la esfera se sincroniza con el estado real
  (escuchando, interpretando, respondiendo…) y con pulsos reales de la voz (`onBoundary`) y del micrófono.
- Evitar que el micrófono oiga al asistente: se corta la escucha continua mientras habla y se reanuda al terminar.
- Pruebas: `frontend/tests/voiceProviders.test.ts` (contrato con un reconocedor/sintetizador simulados, 8 pruebas).
  **El micrófono real no se ha probado** (hay que hablar y, con Web Speech, enviar audio a Google).

## Candidatos

| Etapa | Candidato | Tipo | Licencia (verificar) | Requisitos declarados por el origen (verificar) | Calidad / latencia | Estado aquí |
|---|---|---|---|---|---|---|
| STT | Web Speech API del navegador | navegador (audio a Google) | servicio gratuito de Google, sin contrato propio | solo Chrome/Edge y conexión | calidad en español peruano **desconocida**; latencia no medida | **implementado** |
| STT | Vosk (local) | local, sin internet | Apache-2.0 | modelo pequeño de español de decenas de MB; el grande, del orden de 1–2 GB | calidad media; latencia baja en CPU; **no medidas aquí** | no instalado |
| STT | Whisper / whisper.cpp / faster-whisper | local | MIT | modelos de ~75 MB (tiny) a ~3 GB (large); memoria desde ~1 GB hasta ~10 GB según el modelo | la mejor calidad de la lista; latencia de segundos en CPU con modelos medianos; **no medidas aquí** | no instalado |
| TTS | `speechSynthesis` (voces del sistema) | local | licencia de las voces del sistema operativo | ninguno | depende de las voces instaladas; se mide en la página comparativa | **implementado** |
| TTS | Piper | local | **verificar**: el repositorio original era MIT, pero la versión mantenida pasó a **GPL-3** (el proyecto prohíbe GPL, ver `AGENTS.md`); cada voz tiene su propia licencia | voces de decenas de MB; corre en CPU | calidad buena para un modelo local; latencia no medida | no instalado; **bloqueado hasta aclarar la licencia** |
| TTS | Coqui TTS / XTTS | local | biblioteca MPL-2.0; el modelo XTTS usa una licencia **no comercial** | varios GB; GPU recomendada | alta calidad, pesado; no medido | no recomendado sin aclarar licencia |
| STT/TTS | Servicios en la nube de pago (Google, Azure, Amazon, ElevenLabs…) | nube | propietaria | clave de API y pago por uso | alta calidad | **no autorizado** (el texto o el audio saldrían del equipo; `AGENTS.md`: sin servicios externos sin permiso expreso) |

## Cómo se elegirá la voz definitiva (fase H final)

1. Con todo el sistema ya verificado, abrir NEUROVOICE → «Prueba comparativa de voz» en la **laptop de 16 GB** y probar cada voz en español disponible con la misma frase.
2. Anotar latencia y duración (medidas) y la calidad percibida (1–5) por al menos dos personas.
3. Si se quiere un reconocedor local: instalar **un** candidato (Vosk o Whisper pequeño) en una carpeta aparte, escribir su proveedor
   `SttProvider` y comparar con 20 frases grabadas del vocabulario del proyecto; medir tasa de error y latencia reales antes de decidir.
4. Para una voz local de mayor calidad: aclarar primero la licencia exacta del motor y de la voz; sin eso no se incorpora.
5. Decidir y registrar la elección en este documento con sus mediciones; dejar el proveedor anterior como respaldo.

## Límites actuales

- Español de Perú: la precisión del reconocimiento es desconocida (no se ha probado el micrófono). Quechua y aimara no tienen voz disponible.
- Web Speech envía el audio a Google: por eso el micrófono exige consentimiento explícito en cada sesión.
- No hay detección de inicio/fin de voz propia: se usa la del reconocedor del navegador.
