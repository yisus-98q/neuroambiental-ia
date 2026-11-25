# NEURO ROCKFALL: parámetros

Todo parámetro se declara como `{"valor", "unidad", "fuente", "tipo_fuente", "rango"?}`. `tipo_fuente` ∈ usuario, literatura, medicion, calibracion, constante. **No hay valores por defecto ocultos:** en modo científico un parámetro ausente bloquea la ejecución; en modo demostración se rellena con el preset publicado, se lista en el informe («rellenados») y el resultado se etiqueta DEMOSTRACIÓN · ESCENARIO NO CALIBRADO.

## Parámetros físicos

| Clave | Unidad | Rango físico admitido | Preset ilustrativo (editable) | Rango de dispersión del preset |
|---|---|---|---|---|
| forma | categoría | esfera, cubo, elipsoide | esfera | — |
| dimensiones_m | m | 0,05–20 por eje | [1,0] (diámetro) | 0,5–1,5 m |
| densidad_kg_m3 | kg/m3 | 1000–3500 | 2650 | 2500–2800 |
| restitucion_normal (Rn) | adimensional | 0–1 | 0,35 | 0,25–0,45 |
| friccion_impacto (μi) | adimensional | 0–2 | 0,5 | 0,3–0,7 |
| friccion_rodadura (μr = tan φr) | adimensional | 0–2 | 0,45 | 0,35–0,6 |
| gravedad_m_s2 | m/s2 | 9,7–9,9 | 9,81 | — |
| velocidad_inicial_m_s | m/s | 0–40 | 0 (reposo) | 0–1 |
| direccion_inicial | «pendiente» o azimut ° | 0–360 | pendiente | — |
| altura_inicial_m | m | 0–200 | 0 | — |

La masa no se introduce: se deriva de forma, dimensiones y densidad (sin incoherencias).

## Parámetros numéricos (también explícitos y en el informe)

| Clave | Unidad | Rango | Preset |
|---|---|---|---|
| paso_tiempo_s | s | 0,0005–0,05 | 0,01 |
| tiempo_maximo_s | s | 1–600 | 120 |
| velocidad_parada_m_s | m/s | 0,01–1 | 0,1 |
| velocidad_min_rebote_m_s | m/s | 0,05–3 | 0,5 |
| muestreo_s | s | 0,01–2 (≥ paso) | 0,1 |

Constantes del motor declaradas en `rockfall.py` y en el informe: tolerancia de penetración 10⁻⁶ m, 40 iteraciones de bisección, criterio de estancamiento (2 s, 0,5 m, 2 m/s).

## Origen de los valores del preset

Los coeficientes de contacto son **SUPUESTOS EXPERIMENTALES**: órdenes de magnitud citados en la literatura de revisión, a verificar en la fuente y a calibrar:

- Dorren, L.K.A. (2003). A review of rockfall mechanics and modelling approaches. *Progress in Physical Geography* 27(1), 69–87.
- Guzzetti, F., Crosta, G., Detti, R., Agliardi, F. (2002). STONE: a computer program for the three-dimensional simulation of rock-falls. *Computers & Geosciences* 28(9), 1079–1093.

La densidad de 2650 kg/m³ corresponde a rocas graníticas o granodioríticas típicas; **no hay ensayo local**. El diámetro de 1 m es ilustrativo: no hay inventario de tamaños de bloque en la zona. No se asigna un coeficiente a un tipo de roca sin evidencia.

## Dispersión

Solo varían los parámetros con `rango` (uniforme), el eje mayor de las dimensiones (forma constante) y el punto de inicio (uniforme en un círculo de `radio_m`). Semilla explícita (`numpy.random.default_rng(seed)`); la misma semilla y la misma configuración dan un resultado idéntico (SHA-256), lo que se comprueba con `POST /runs/{id}/reproduce`.

## Cómo calibrar (cuando haya datos)

1. Registrar en NEURODATA trayectorias observadas (puntos de salida y de depósito, tamaño del bloque) o ensayos de caída.
2. Ajustar Rn, μi y μr minimizando el error del alcance y del ángulo de alcance; declararlos con `tipo_fuente = "calibracion"` y el id del registro.
3. Usar un DEM de 1–5 m. Con el GLO-30 actual el validador mantiene ESCENARIO NO CALIBRADO.
4. Contrastar con eventos **independientes** antes de hablar de validación.
