# NEURO ROCKFALL: modelo físico

**Tipo de modelo:** trayectoria de un bloque de **masa concentrada** (lumped mass) con contacto, rebote, fricción y rodadura. No es un modelo de cuerpo rígido (sin rotación ni forma en el contacto), ni de fragmentación, ni de interacción con obstáculos.

## Sistema de referencia y terreno

- Sistema local métrico: x al este, y al norte, z = elevación (m). Origen en la esquina suroeste de la ventana.
- dx = Δlon · 111 320 · cos φc, dy = Δlat · 110 574, con φc la latitud central de la ventana (≤ 16 km de lado; error de usar un único cos φ < 0,05 %).
- Superficie: interpolación **bilineal** del DEM a resolución completa (nunca la malla visual). La normal se obtiene del gradiente exacto de esa superficie.

## Ecuaciones (unidades SI)

**Vuelo** (solo gravedad, sin rozamiento del aire), integración exacta para aceleración constante:

p(t+Δt) = p + v·Δt + ½·g·Δt²  v(t+Δt) = v + g·Δt

**Detección de contacto:** si el paso atraviesa la superficie, el instante de contacto τ ∈ [0, Δt] se halla por bisección (40 iteraciones) sobre f(τ) = z(τ) − S(x(τ), y(τ)). El bloque se sitúa en la superficie: la penetración queda por debajo de 10⁻⁶ m en las pruebas.

**Impacto** con normal n, vn = v·n < 0, vt = v − vn·n:

v'n = −Rn · vn  |v't| = max(0, |vt| − μi·(1 + Rn)·|vn|)

(Restitución normal y fricción de Coulomb como impulso, limitada a detener el deslizamiento.) Si v'n < velocidad_min_rebote, el bloque pasa a rodar o deslizar.

**Rodadura/deslizamiento** sobre el plano tangente (sin rotación): g_n = g·n, g_t = g − g_n·n

a = g_t − μr·|g_n|·v̂  (Euler semi-implícito; la fricción no invierte el movimiento)

- **Despegue:** si la superficie cae por debajo de la trayectoria balística desde el punto (cambio convexo), el bloque vuelve a vuelo.
- Al pasar a una celda de otra inclinación se elimina la componente normal de la velocidad. Si ajustar la posición a la superficie subiera la energía potencial unos milímetros (cambio cóncavo), se reduce la cinética para que **la energía mecánica nunca aumente** (corrección disipativa, contada en el informe).

**Energía cinética:** E = ½·m·v², con m = ρ·V, y V según la forma (esfera π/6·d³, cubo a³, elipsoide π/6·a·b·c).

## Condiciones de parada

| Motivo | Condición |
|---|---|
| `detenido` | v < velocidad_parada y \|g_t\| ≤ μr·\|g_n\| (la fricción retiene el bloque) |
| `detenido_en_depresion` | Rodando, < 0,5 m de desplazamiento y < 2 m/s durante 2 s (fondo de una depresión en V del DEM, donde una masa puntual oscilaría indefinidamente) |
| `sale_del_area` | Sale de la ventana analizada |
| `sin_dato` | Alcanza una celda sin elevación |
| `tiempo_maximo` | Supera el tiempo máximo declarado |

## Comprobaciones automáticas por ejecución

Energía mecánica que no crece (tolerancia 10⁻⁶ relativa), penetración máxima, valores finitos y número de correcciones disipativas. Se guardan en el resultado y en el informe.

## Lo que el modelo NO hace

- No predice si ni cuándo habrá un desprendimiento: el punto, la masa y las condiciones iniciales son supuestos del usuario.
- No modela rotación, forma, rotura del bloque ni deformación del suelo.
- No modela árboles, muros, viviendas ni barreras: solo se visualizan y se usan para medir exposición.
- No convierte energía en daño (no hay modelo de vulnerabilidad).
