# Registro de validación externa

Este registro conserva evidencia útil para el roadmap, no instrucciones de
producto. Resume pruebas de desarrollo con muestras reales sin fechas exactas,
rangos consultados, recuentos, valores de consumo, importes ni identificadores.
No registrar CUPS, credenciales, contratos completos, lecturas individuales,
tokens ni respuestas originales. Los archivos de lecturas normalizadas también
son datos privados y no deben versionarse. Las pruebas se describen en voz
colectiva, sin atribuir la ejecución a una persona concreta.

## Entradas

### Datadis — configuración inicial

- **Tipo:** prueba de desarrollo con una muestra real.
- **Resultado:** la entrada no completó la carga y la interfaz informó de una
  limitación del proveedor. También se observó un fallo al restaurar la etiqueta
  temporal de una lectura; el mismo error se reprodujo offline durante el
  cambio de horario estacional.
- **Conclusión:** hemos corregido localmente la restauración de timestamps ISO
  en la zona de Home Assistant y la comparación de instantes UTC, con una
  regresión sintética. Esto no resuelve la limitación del proveedor: no se
  identificaron el endpoint ni el cooldown. No reintentar hasta actualizar el
  código y dejar pasar el cooldown.
- **Privacidad:** no se registraron CUPS, credenciales, lecturas ni respuestas
  originales.

### CNMC — simulación con export corregido

- **Tipo:** simulación de desarrollo controlada con una curva real.
- **Resultado:** CNMC aceptó el export corregido y completó la estimación. Frente
  a la simulación anterior con un export previo a la corrección temporal,
  cambiaron los componentes de energía y el total; el componente de potencia se
  mantuvo.
- **Conclusión:** hemos verificado que el export corregido se carga y que la
  simulación de CNMC termina para esta curva. Junto con la comparación web/API y
  la regresión offline parser→CSV CNMC, esto respalda el mapeo temporal
  implementado, pero no demuestra paridad con una factura ni valida otros
  períodos, días de cambio DST o límites de retención/consulta.
- **Privacidad:** no se registraron identificadores, potencias, lecturas,
  importes ni respuestas originales.

### Datadis — comparación entre la API y la visualización web

- **Tipo:** comparación local de una muestra real con la visualización web de
  Datadis.
- **Resultado:** las etiquetas horarias de ambas representaciones coincidieron
  para los intervalos comparables; el cierre del día en la web correspondió a
  la etiqueta de medianoche de la misma fecha en la API.
- **Conclusión:** la muestra respalda que `timeCurve.date/time` marca el fin
  del intervalo y que la API representa el cierre diario como medianoche de la
  misma fecha. La evidencia corresponde a una sola muestra y no es un contrato
  oficial ni demuestra el comportamiento de otras distribuidoras.
- **Privacidad:** no se conservaron lecturas, identificadores, credenciales ni
  respuestas originales; solo se registra el resultado agregado.

### CNMC — simulación PVPC anterior a la corrección temporal

- **Tipo:** simulación de desarrollo controlada con una curva real.
- **Resultado:** el simulador CNMC aceptó una curva y devolvió una estimación con
  componentes de energía y potencia. Se reutilizó un export previo a la
  corrección temporal; no se hicieron nuevas peticiones a Datadis.
- **Conclusión:** confirma que la carga y el cálculo de CNMC completaron para
  esa curva bajo la interpretación temporal anterior, pero no valida que
  estuviera alineada con los intervalos reales ni demuestra paridad con una
  factura. Esta ejecución queda reemplazada como evidencia de alineación
  temporal por la simulación corregida.
- **Privacidad:** no se registraron identificadores, potencias, lecturas,
  importes ni respuestas originales.

### Datadis — consulta de consumo de un mes completo

- **Tipo:** consulta local controlada con una muestra real.
- **Resultado:** el parser clasificó las lecturas del período como medidas y
  proporcionó cobertura horaria completa. No se consultaron contratos ni
  demanda máxima.
- **Conclusión:** la consulta volvió a responder tras errores observados en la
  web. La evidencia se limita a ese período y suministro. Por sí sola, la
  exportación no confirma la semántica de `date/time`; la comparación
  web/API registrada arriba aporta evidencia adicional.
- **Privacidad:** no se conservaron lecturas, identificadores, credenciales ni
  respuestas originales.

### Datadis — consulta histórica amplia y cambio de horario estacional

- **Tipo:** consultas locales controladas con una muestra real.
- **Resultado:** una consulta de rango amplio fue limitada por el proveedor. En
  una prueba histórica distinta, el parser dejó una etiqueta del cambio de
  horario estacional sin timestamp; reprocesar localmente las etiquetas
  produjo una secuencia continua bajo la hipótesis temporal de esa prueba.
- **Conclusión:** la limitación no permite distinguir un rate limit vigente de
  un rechazo asociado al rango. La continuidad por sí sola no demuestra la
  semántica del endpoint; la comparación web/API posterior aporta evidencia
  adicional. No repetir la consulta amplia hasta confirmar que se puede
  reintentar. El export no conserva la calidad original de la fila irresuelta.
- **Privacidad:** no se conservaron credenciales, CUPS, respuestas originales
  ni rutas locales de exportación.

### Datadis — autenticación y preparación de CNMC

- **Tipo:** validación local controlada con una muestra real.
- **Resultado:** la autenticación y la consulta de suministros completaron; la
  consulta de contratos devolvió un registro. La consulta siguiente, de
  consumo, fue limitada por el proveedor.
- **CNMC:** no se realizó ninguna petición; la ejecución se detuvo antes de la
  transmisión.
- **Conclusión:** no es evidencia de una consulta de consumo completada ni de
  un contrato CNMC. No repetir mientras siga vigente la limitación.
- **Privacidad:** no se conservaron identificadores, potencias, curva,
  credenciales ni respuestas sin sanear.

### Datadis — muestra limitada de consumo

- **Tipo:** consulta local controlada de un período corto con una muestra real;
  sin consulta asociada de contrato o demanda máxima.
- **Resultado agregado:** la mayoría de los intervalos se clasificaron como
  medidos; una pequeña parte no pudo asociarse a un instante inequívoco.
- **Conclusión:** muestra limitada a un período y suministro de prueba; no
  valida cobertura completa, otras distribuidoras, backfill, límites ni el
  significado de todos los límites de día.
- **Privacidad:** solo se conserva este resultado cualitativo; no se incluyen
  fechas, recuentos, lecturas, CUPS ni respuestas.

## Plantilla para una nueva entrada

Añadir una sección con un título descriptivo, tipo de prueba, resultado
agregado, conclusión, próximo paso y declaración de privacidad. Indicar
explícitamente:

- qué servicios se consultaron y cuáles no;
- qué parte del flujo se completó antes de un fallo;
- si el resultado fue mock, desarrollo local o servicio externo;
- cualquier incertidumbre restante.

No añadir fechas exactas, rangos, métricas precisas, salidas crudas de
terminal, respuestas HTTP, capturas identificables, CUPS, credenciales ni
archivos de lecturas. Mantener únicamente detalles técnicos que ayuden a
entender la decisión o el trabajo pendiente.
