# NEUROAMBIENTAL IA · Informe de consolidación (30 nov – 1 dic 2026)

Estado verificado con pruebas automáticas. Se separa lo **implementado y probado** de lo **parcial** y lo **pendiente**.

## Implementado y probado

| Componente | Qué hace | Prueba |
|---|---|---|
| Supabase | Réplica central (25 tablas, PostGIS, RLS en todas, lectura por rol, escritura solo del backend), Storage privado, sincronización idempotente | Pruebas con cliente simulado + 2 sincronizaciones reales |
| Dashboard | Diseño según la referencia: cabecera por secciones, barra lateral corta, vidrio blanco/verde, fotografía de fondo | Compilación + revisión en navegador |
| Modo Analítica e Investigación | Por usuario en el servidor; no concede permisos; auditado | `test_lab.py` |
| NEURO LAB | Overview, Dataset Lab (registro y licencias), Training, Experiment Manager, Validation, Model Registry, Notebooks, Voice Notes, Agente, 3D, Reports, Automatización, Hardware | `test_lab.py`, `test_fases_pendientes.py` |
| Training Core | Un motor; plantillas por dominio (rockfall, landslide, huayco, ambiental, terreno, agua, construcción, visión) | `test_fases_pendientes.py` |
| Experiment Manager | Campañas ≤ 1.000 en cola secuencial, pausa/reanudación, límites por perfil, comparación con avisos de fuga espacial | `test_campaigns.py` |
| NEURO AGENT CORE | Red neuronal local de intenciones (MLP), 25 herramientas ejecutables con rol y confirmación (más la delegación al asistente de consultas), plan de varios pasos, trazabilidad, memoria de proyecto | `test_agent.py` (23/23 frases no vistas) |
| NEUROVOICE | Agente por voz y texto, escucha activa «NEURO», Voice Notes con transcripción y audio local con consentimiento | `test_agent.py`, `test_fases_pendientes.py` |
| Laboratorio 3D de escenarios | Ciudad sintética vóxel, caída de rocas, huayco, inundación, deslizamiento, polvo visual, medidas hipotéticas, comparador A–E, exposición, ciclo de luz | `test_escenarios.py` |
| NEUROVISION | Análisis OpenCV existente + exportación de atributos a NEURODATA + registro honesto de motores (YOLO AGPL no adoptado) | `test_vision_consolidation.py` |
| n8n | Conector opcional, registro de workflows, ejecución con confirmación, eventos firmados e idempotentes | `test_n8n.py` (sin instancia real) |
| Despliegue | `ABRIR_NEUROAMBIENTAL.bat` (clona, instala, compila, migra, pide la clave de Supabase sin subirla) | Ejecución real en carpeta limpia |

## Parcial

- **Detección con clases, segmentación semántica y clasificación de imágenes**: requieren imágenes anotadas, un modelo con licencia compatible y validación.
- **Proveedor LLM externo**: adaptador preparado; no se usa sin autorización de gasto.
- **Notebook Lab**: solo registro de lectura.
- **Idiomas de voz**: español; quechua y aimara sin voz disponible en el navegador.

## Pendiente (depende de terceros)

- Migraciones en la base local real: esperar a que la rama `feature/neuro-rock-lab` incorpore las nuevas revisiones.
- n8n real: `N8N_URL`, `N8N_API_KEY`, `N8N_WEBHOOK_SECRET`.
- Power BI, DAX y SQL: no hay archivos en el repositorio.

## Limitaciones científicas (permanentes)

Ningún modelo está validado. Los escenarios 3D son **ilustrativos y no calibrados**. Las alertas son experimentales y no
sustituyen a INDECI, COEN ni a las autoridades. La cantidad de experimentos no es evidencia de calidad.
