# Registro de validación externa

Este registro conserva evidencia útil para el roadmap, no instrucciones de
producto. Los ejemplos se redactan de forma agregada y saneada: no registrar
CUPS, credenciales, contratos completos, lecturas individuales, tokens ni
respuestas originales. Los archivos de lecturas normalizadas también son datos
privados y no deben versionarse. Las pruebas se describen en voz colectiva,
sin atribuir la ejecución a una persona concreta; las muestras de instalaciones
reales se identifican como datos del usuario de pruebas.

## Entradas

### 2026-12-07 — Datadis, configuración inicial de Home Assistant

- **Tipo:** primera configuración live de la integración con datos del usuario
  de pruebas.
- **Resultado:** la entrada no completó la carga y la interfaz informó de un
  límite de Datadis. Los logs también mostraron un fallo al restaurar la
  etiqueta temporal de una lectura; el mismo error se reprodujo offline con
  una lectura válida durante el pliegue DST de Europe/Madrid. La entrada se
  deshabilitó para detener los reintentos.
- **Conclusión:** el código local ahora restaura los timestamps ISO en la zona
  de Home Assistant y compara instantes UTC, con una regresión sintética. Esto
  no resuelve el límite del proveedor: no se identificaron el endpoint ni el
  cooldown. No reintentar hasta actualizar el código y dejar pasar el cooldown.
- **Privacidad:** no se registraron CUPS, credenciales, lecturas ni respuestas
  originales.

### 2026-12-07 — CNMC, simulación con export corregido

- **Tipo:** simulación live controlada del proyecto con datos del usuario de
  pruebas.
- **Resultado:** CNMC aceptó el export corregido v3 de julio de 2025 y completó
  la estimación. Frente a la simulación anterior con el export previo a la
  corrección temporal, cambiaron el total y el componente de energía; el
  componente de potencia se mantuvo igual.
- **Conclusión:** queda verificado que el export corregido se carga y que la
  simulación de CNMC termina para esta curva. Junto con la comparación web/API
  de agosto y la regresión offline parser→CSV CNMC, respalda el mapeo temporal
  implementado, pero no demuestra paridad con una factura ni valida otros
  períodos, días de cambio DST o límites de retención/consulta.
- **Privacidad:** no se registraron CUPS, código postal, potencias, lecturas,
  importes exactos ni respuestas originales.

### 2026-12-07 — Datadis, descarga de agosto

- **Tipo:** comparación local de una muestra de los datos del usuario de
  pruebas con la visualización web de Datadis.
- **Resultado:** la exportación normalizada del mes contiene 744 filas. En el
  JSON web del 1 de agosto había 24 filas, 14 con consumo informado. Las 13
  filas web etiquetadas `01:00`–`23:00` coincidieron exactamente por fecha/hora
  y valor con la API normalizada; la fila web `24:00` coincidió con la fila API
  `00:00` de la misma fecha, no con la medianoche del día siguiente.
- **Conclusión:** la muestra confirma que esas etiquetas identifican el fin
  del intervalo y que la API representa el cierre `24:00` como `00:00` en la
  misma fecha. La evidencia corresponde a una muestra/suministro y no es un
  contrato oficial ni demuestra el comportamiento de otras distribuidoras.
- **Privacidad:** no se conservaron lecturas, identificadores, credenciales ni
  respuestas originales; solo se registra el resultado agregado.

### 2026-12-07 — CNMC, simulación PVPC

- **Tipo:** simulación live controlada del proyecto con datos del usuario de
  pruebas.
- **Resultado:** el simulador CNMC aceptó la curva saneada de julio de 2025 y
  devolvió una estimación con total y componentes de energía y potencia. Se
  reutilizó el export anterior a la corrección temporal; no se hicieron nuevas
  peticiones a Datadis. Esta ejecución queda reemplazada como evidencia de
  alineación temporal por la simulación corregida registrada arriba.
- **Conclusión:** confirma que la carga y el cálculo de CNMC completaron para
  esta curva bajo la interpretación temporal anterior, pero no valida que
  estuviera alineada con los intervalos reales ni paridad con una factura.
- **Privacidad:** no se registraron CUPS, código postal, potencias, lecturas,
  importes exactos ni respuestas originales.

### 2026-12-07 — Datadis, consumo de julio

- **Tipo:** consulta local controlada del proyecto con datos del usuario de
  pruebas.
- **Resultado:** la consulta del 1 al 31 de julio de 2025 devolvió 744
  intervalos; cada día tuvo 24 y todos se clasificaron como medidos. No se
  consultaron contratos ni demanda máxima.
- **Conclusión:** la consulta de consumo volvió a responder tras los errores
  500 observados en la web. El recuento confirma cobertura horaria completa
  para ese mes y suministro. Por sí sola, la exportación no confirma la
  semántica de `date/time`; la comparación posterior de agosto se registra
  arriba.
- **Privacidad:** no se conservaron lecturas, identificadores, credenciales ni
  respuestas originales.

### 2026-12-06 — Datadis y rango histórico amplio

- **Tipo:** consultas locales controladas del proyecto con datos del usuario de
  pruebas.
- **Resultado:** la consulta del 1 al 7 de enero de 2025 completó y normalizó
  168 intervalos; el parser de entonces etiquetó 161 como medidos y 7 como
  irresolubles. La consulta del 1 de enero de 2025 al 4 de diciembre de 2026
  recibió HTTP 429 en el endpoint de consumo.
- **Conclusión:** el cliente envía una sola petición de consumo, con límites
  mensuales (`2025/01` a `2026/12`), no una petición por mes. El 429 por sí
  solo no permite distinguir un rate limit aún vigente de un rechazo asociado
  al rango amplio. En la exportación semanal, cada fecha tiene etiquetas
  `01:00`–`23:00` seguidas de `00:00`. La interpretación anterior de `00:00`
  como cierre del día produjo una serie continua, pero el timestamp lo
  calculaba el propio parser y no demostraba la semántica del campo original.
  La implementación actual trata las etiquetas como inicio provisionalmente.
  No repetir la consulta amplia hasta confirmar que se puede reintentar.
- **Seguimiento DST:** la consulta local del 1 de febrero al 30 de abril de
  2025 devolvió 2135 intervalos; el parser utilizado entonces dejó sin
  timestamp la
  etiqueta del 30 de marzo a las `03:00`. Con la hipótesis actual de hora de
  inicio usada en esa prueba, reprocesar localmente las etiquetas del export
  produjo 2135 marcas únicas y consecutivas, y esa fila quedó en `03:00+02:00`.
  La continuidad por sí sola no demuestra la semántica del endpoint; la
  comparación web/API posterior se registra arriba. El export no conserva la
  calidad original de la fila que quedó irresuelta.
- **Privacidad:** no se conservaron credenciales, CUPS, respuestas originales
  ni rutas locales de exportación.

### 2026-12-05 — Datadis y preparación de CNMC

- **Tipo:** validación local controlada del proyecto con datos del usuario de
  pruebas.
- **Resultado:** autenticación y consulta de suministros completadas; la
  consulta de contratos devolvió un registro. La petición siguiente, de
  consumo, recibió HTTP 429.
- **CNMC:** no se realizó ninguna petición; la ejecución se detuvo antes de la
  transmisión.
- **Conclusión:** no es evidencia de una consulta de consumo completada ni de
  un contrato CNMC. No repetir mientras siga vigente el rate limit.
- **Privacidad:** no se conservaron identificadores, potencias, curva,
  credenciales ni respuesta sin sanear de los datos del usuario de pruebas.

### Noviembre de 2026 — muestra Datadis de consumo

- **Tipo:** consulta local controlada de dos días con datos del usuario de
  pruebas; sin consulta asociada de contrato o demanda máxima.
- **Resultado agregado:** se observaron 48 intervalos; 46 se etiquetaron como
  medidos y 2 no pudieron asociarse a un instante inequívoco.
- **Conclusión:** muestra limitada a ese rango y suministro de prueba; no
  valida cobertura completa, otras distribuidoras, backfill, límites ni el
  significado de todos los límites de día.
- **Privacidad:** se conserva solo el recuento agregado; no se incluyen fechas
  exactas, lecturas, CUPS ni respuestas.

## Plantilla para una nueva entrada

Añadir una sección con fecha, tipo de prueba, resultado agregado, conclusión,
próximo paso y declaración de privacidad. Indicar explícitamente:

- qué servicios se consultaron y cuáles no;
- qué parte del flujo se completó antes de un fallo;
- si el resultado fue mock, desarrollo local o servicio externo;
- cualquier incertidumbre restante.

No añadir salidas crudas de terminal, respuestas HTTP, capturas identificables,
CUPS, credenciales ni archivos de lecturas.
