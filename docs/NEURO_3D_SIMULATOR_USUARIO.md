# NEURO 3D SIMULATOR: guía de uso

Menú → **NEURO 3D SIMULATOR** (`#/simulador`). Necesita un DEM descargado en NEURO 3D LAB.

## 1. Explorar el terreno

- **Panel izquierdo (Capas):** elija el DEM, la representación **Vóxel** o **Científico**, las curvas de nivel y la exageración vertical. Ambos modos usan las mismas coordenadas: cambiar de modo no cambia ningún cálculo.
- **Visor:** arrastre para rotar, rueda para acercar. Un clic sobre el terreno elige el **punto de inicio**.
- **Propiedades:** elevación del DEM físico, pendiente, orientación, rugosidad (TRI), curvatura y la validación del DEM (con sus advertencias).

## 2. Objetos del territorio (opcional)

- **Estimar descarga** calcula el tamaño del recorte de OpenStreetMap y ESA WorldCover alrededor del punto. Solo se descarga si pulsa **Descargar N MB** (rol analista).
- Marque las capas para verlas y filtre vegetación, viviendas, vías y muros. Colores con leyenda.
- **Los objetos no detienen bloques.** Solo sirven para ver y medir exposición.

## 3. Parámetros

Pestaña **Parámetros**: modo **Demostración** (rellena lo que falte con el preset y lo etiqueta) o **Científico** (exige todos los parámetros). Cada valor muestra su unidad y su fuente; al editarlo pasa a «usuario». Los rangos definen la dispersión. Trayectorias, semilla, radio de inicio y tamaño de la ventana.

## 4. Ejecutar y reproducir

- **Ejecutar** (barra inferior): crea una versión del escenario y la simula. La barra muestra el progreso; **Cancelar** detiene el trabajo.
- **Reproducir / Pausar / Reiniciar:** animación de las rocas en el tiempo de simulación (no repite el cálculo).
- Colores de las trayectorias por **velocidad** o **energía**, con leyenda; **vectores** de velocidad en modo científico; **zona alcanzada** por celda del DEM (frecuencia de paso, velocidad P95 o energía P95). La frecuencia de paso **no es una probabilidad**.
- **Resultados:** estadísticas, comprobaciones físicas, exposición, incertidumbre y limitaciones; descarga del informe (.md) y de los resultados (.json).
- **Procedencia:** DEM, capas, motor, semilla, estado científico y sus motivos.

## 5. Comparar escenarios (A–D)

1. Elija el punto y dibuje al menos una **barrera hipotética** (Dibujar barrera → clics → Guardar; altura en m).
2. Marque las capas OSM y WorldCover.
3. **Crear y ejecutar A–D:** A sin obstáculos, B con vegetación, C con construcciones y muros, D con C + barreras. Mismos parámetros, semilla y punto.
4. La comparación indica qué cambió, qué quedó constante y si la física es idéntica. **Una diferencia visual no demuestra una mejora de seguridad.** D se etiqueta ESCENARIO DE DISEÑO NO VALIDADO.

También puede comparar dos simulaciones cualesquiera en «Comparar escenarios».

## 6. Preguntar a NEUROVOICE

Con el simulador abierto, el asistente responde sobre la simulación activa: «¿Qué estoy viendo?», «¿Dónde comienza la caída?», «¿Qué velocidad alcanza?», «¿Qué energía tiene el bloque?», «¿Qué viviendas están dentro de la zona alcanzada?», «¿Qué cambia si agrego una barrera?», «¿Qué datos se utilizaron?», «¿Qué limitaciones tiene?», y explica exposición, impacto, vulnerabilidad y riesgo. Si no hay simulación, lo dice: no inventa valores.

## 7. Equipo de 4 GB

Active el modo ligero (rendimiento) del sistema: menos vóxeles, malla de 256 px, ≤ 50 trayectorias dibujadas y sin sombras. La física no cambia. El perfil ligero admite hasta 200 trayectorias por escenario y un trabajo pesado a la vez; si falta memoria, el sistema lo dice y no arranca el trabajo.

## Roles

Lector: consultar todo. Analista: además ejecutar, descargar obstáculos y crear escenarios.
