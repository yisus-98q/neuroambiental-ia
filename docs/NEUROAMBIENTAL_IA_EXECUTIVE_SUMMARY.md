# NEUROAMBIENTAL IA — Resumen ejecutivo

**Fecha:** 2026-12-02 · **Versión auditada:** commit `4626627` (`master`) · Informe completo:
`docs/NEUROAMBIENTAL_IA_FINAL_TECHNICAL_AUDIT.md`

## En una frase

Es una plataforma local, que funciona y está bien probada, para **organizar datos ambientales, estudiar el terreno,
simular escenarios de peligro y comprobar honestamente si un modelo predice algo**. Todavía **no tiene ningún
modelo validado** y sus simulaciones son **ilustrativas, no predicciones**.

## Estado verificado hoy

| Aspecto | Resultado |
|---|---|
| Pruebas del backend | **390 pasan, 0 fallan, 1 omitida** (prevista) |
| Pruebas del frontend | **23/23**, sin errores de tipos, compila |
| Pruebas automáticas en GitHub | Correctas (backend y frontend) |
| Trabajos en segundo plano | Sobreviven a recargar la página y a un **reinicio real del servidor** (16/16 experimentos, sin duplicados) |
| Modelos entrenados y registrados en la instalación real | **0** |
| Modelos validados científicamente | **0** |
| Única validación geográfica independiente | Muestra que la pendiente **no** predice los eventos en zonas nuevas (AUC 0,43–0,46) |
| Secretos en Git (todo el historial) | Ninguno encontrado |
| Visibilidad del repositorio | **PÚBLICO** (el encargo pide privado) → decisión pendiente |
| Despliegue en internet | Bloqueado (plan de Railway y acceso a Vercel) |

## Qué está operativo, qué es experimental y qué falta

- **OPERATIONAL:** inicio de sesión y roles, carga de datos con procedencia, análisis de terreno, cola de trabajos
  persistente, agente con herramientas, voz Piper (vía API).
- **EXPERIMENTAL:** simulador de caída de rocas y fracturamiento, NEUROSIM (agua, sedimentos, estabilidad de laderas),
  NEURO 3D LAB (5 fenómenos ilustrativos), laboratorio ROCK LAB (1 569 experimentos), módulo volcánico (sin API).
- **PARTIALLY OPERATIONAL:** entrenamiento de modelos (el código funciona; no hay modelo registrado), Sentinel-2/NDVI,
  visión por computador clásica, catálogo de predicciones, LLM local (calidad pobre).
- **BLOCKED:** automatización n8n (sin configurar), nube.
- **PLANNED:** geología avanzada, minería, industria, InSAR/Sentinel-1, alertas automáticas, la parte «neural» del
  fracturamiento.
- **No se encontraron pantallas de maqueta:** todas las páginas usan datos reales del backend.

## Prioridades

1. **P0:** decidir si el repositorio debe ser privado y revisar la licencia de los resultados derivados de INGEMMET
   que hoy están publicados.
2. **P1:** entrenar y registrar un primer modelo real (marcado como experimental) en el equipo de 16 GB; elegir
   hosting si se quiere acceso remoto; confirmar la licencia de la imagen de fondo.
3. **P2:** modelo de lenguaje más grande (1,5B–3B), linter en el CI, descriptores desactualizados, checkpoints de
   entrenamiento, prueba de voz en el navegador.
4. **P3:** limpieza de ramas y temporales, módulos planificados.

---

## Explicación para personas sin formación técnica

**¿Qué es?** Un programa que se instala en una computadora y se usa desde el navegador. Reúne en un solo lugar
información sobre el territorio (mapas de altura del terreno, imágenes de satélite, registros de deslizamientos) y
herramientas para analizarla.

**¿Qué problema quiere resolver?** En zonas de montaña como el Callejón de Huaylas, las caídas de rocas, los
deslizamientos y los huaycos ponen en riesgo a personas, carreteras y viviendas. Saber **dónde** es más probable que
ocurran ayuda a planificar. Pero equivocarse es peligroso en los dos sentidos: alarmar sin motivo o dar una falsa
sensación de seguridad. Por eso la plataforma insiste en separar lo que se **observó**, lo que se **calculó** y lo que
solo se **imaginó**.

**¿Cómo entran los datos?** El usuario sube archivos (tablas, mapas, imágenes), o el sistema descarga datos públicos
gratuitos: el relieve del satélite Copernicus y las imágenes Sentinel-2. Cada archivo guarda de dónde vino, su licencia
y si es real o simulado.

**¿Cómo aprende una red neuronal?** Como un estudiante que mira muchos ejemplos. Se le muestran lugares donde **sí**
hubo deslizamientos y lugares donde (suponemos) no, con datos como la pendiente o la altura. Ajusta sus «pesos» hasta
acertar con esos ejemplos. Lo importante es examinarla con **lugares que nunca vio**. Si solo acierta con lo que ya
conocía, memorizó en vez de aprender. En este proyecto, con 724 ejemplos, los modelos sencillos (regresión logística,
bosques aleatorios) funcionaron **mejor** que la red neuronal.

**¿Qué hacen las simulaciones?** Son como una maqueta animada: «si una roca de este tamaño cae desde aquí, ¿hasta
dónde llega?». Sirven para entender y comparar escenarios, **no** para saber si va a ocurrir ni cuándo.

**¿Para qué sirven los mapas?** Para ver todo sobre el territorio real: capas de datos, zonas analizadas y resultados,
y el terreno en 3D.

**¿Cómo se comunica el asistente?** Se le habla o se le escribe en español. Entiende órdenes como «muéstrame el mapa»
o «lanza una simulación» y pide confirmación antes de cambiar algo. Responde con una voz femenina generada en la propia
computadora (Piper). Para preguntas abiertas puede usar un pequeño modelo de lenguaje local; hoy sus respuestas son
lentas y poco precisas.

**Ejemplo completo con lo que hoy funciona de verdad**

1. El usuario indica el área escribiendo sus coordenadas (un recuadro) en NEURO 3D LAB. *(Funciona. Dibujarla con
   el ratón sobre el mapa no está implementado.)*
2. La plataforma descarga el relieve de Copernicus para esa área. *(Funciona; necesita internet.)*
3. Calcula pendiente, curvatura y otras variables del terreno. *(Funciona.)*
4. Evalúa la susceptibilidad con el inventario de INGEMMET y muestra el AUC y su incertidumbre, incluido el aviso de
   si el resultado depende de un sesgo. *(Funciona; el resultado actual dice que no es fiable fuera de la zona de
   entrenamiento.)*
5. Muestra los resultados en el mapa y en 3D. *(Funciona.)*
6. Permite explorar un escenario 3D de caída de rocas o huayco con la etiqueta «SYNTHETIC / EXPERIMENTAL / NOT FIELD
   VALIDATED». *(Funciona.)*
7. Predecir con un modelo entrenado y validado para esa zona. *(**Planificado**: hoy no existe ese modelo.)*

**Lo que puede esperar:** organización ordenada de datos, análisis reproducibles, simulaciones didácticas y una
honestidad explícita sobre la incertidumbre.

**Lo que NO puede garantizar:** predecir cuándo o dónde ocurrirá un desastre, reemplazar estudios geotécnicos ni la
opinión de especialistas, ni una exactitud determinada. **No es un sistema de alerta temprana.**
