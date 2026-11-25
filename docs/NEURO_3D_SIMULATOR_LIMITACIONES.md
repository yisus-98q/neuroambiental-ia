# NEURO 3D SIMULATOR: limitaciones

1. **No predice desprendimientos.** Calcula consecuencias de un desprendimiento SUPUESTO (punto, tamaño y condiciones iniciales elegidos por el usuario). No dice si ni cuándo ocurrirá.
2. **Modelo de masa concentrada.** Sin rotación, sin forma en el contacto, sin fragmentación ni deformación del suelo. Los bloques muy alargados o que se rompen no están representados.
3. **Resolución del DEM (≈30–35 m).** Escarpes, canales, bermas y cambios de pendiente de pocos metros no existen en el GLO-30. Las trayectorias siguen la pendiente media y el alcance puede estar muy sesgado. Por eso todo resultado es un ESCENARIO NO CALIBRADO.
4. **Error vertical del DEM.** La especificación declara < 4 m (LE90); en laderas empinadas y sombras de radar puede ser mayor.
5. **Coeficientes sin calibrar.** Rn, μi y μr son supuestos de la literatura. El alcance es muy sensible a μr.
6. **Obstáculos sin física.** Árboles, viviendas, muros y barreras no detienen ni desvían bloques. Una vivienda no es una protección; un árbol no detiene una roca; una barrera dibujada no demuestra protección.
7. **Exposición ≠ impacto ≠ vulnerabilidad ≠ riesgo.** Se informa qué elementos están dentro de la zona alcanzada; no se estima daño ni riesgo.
8. **Frecuencia de paso ≠ probabilidad.** Es la fracción de trayectorias simuladas que cruzan una celda, condicionada a la dispersión declarada.
9. **Resolución de los resultados.** Las zonas alcanzadas se dan por celda del DEM; no son más precisas que una celda.
10. **Capas de obstáculos.** OSM es cartografía voluntaria, incompleta y sin alturas en la mayoría de edificios. Las celdas de WorldCover de 10 m indican cobertura arbórea, no árboles individuales; su exactitud local no se ha evaluado.
11. **Geología.** La litología de INGEMMET no interviene: no hay propiedades de materiales documentadas.
12. **Sin validación.** No hay trayectorias ni depósitos observados en NEURODATA. Pasar las pruebas de software no es una validación científica.
13. **Criterios numéricos.** La parada por estancamiento y la corrección disipativa son decisiones numéricas, declaradas y probadas, que eliminan oscilaciones o ganancias de energía artificiales.
14. **Servicios externos.** Overpass (OSM) se satura con frecuencia: el sistema reintenta y prueba un espejo; si no responde, lo informa (502) y no inventa datos.
15. **Verificación visual pendiente.** La interfaz compila y sus funciones geométricas tienen pruebas, pero en esta sesión no se pudo comprobar en el navegador con un usuario de prueba (ver el informe final).
