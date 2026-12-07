# Registro de validación externa

Este registro conserva evidencia útil para el roadmap, no instrucciones de
producto. Los ejemplos se redactan de forma agregada y saneada: no registrar
CUPS, credenciales, contratos completos, lecturas individuales, tokens ni
respuestas originales. Los archivos de lecturas normalizadas también son datos
privados y no deben versionarse.

## Entradas

### 2026-12-07 — Datadis, descarga de agosto

- **Tipo:** resultado comunicado por el usuario de una validación local.
- **Resultado:** el usuario informó que la descarga de agosto de 2025 terminó
  correctamente. No se comunicaron conteos de lecturas, calidad ni endpoints
  concretos.
- **Conclusión:** evidencia de una ejecución exitosa, sin datos suficientes
  para afirmar cobertura completa o calidad horaria.
- **Privacidad:** no se conservaron lecturas, identificadores, credenciales ni
  respuestas originales.

### 2026-12-07 — CNMC, simulación PVPC

- **Tipo:** resultado comunicado por el usuario de una validación live
  iniciada localmente.
- **Resultado:** el simulador CNMC aceptó la curva saneada de julio de 2025 y
  devolvió una estimación con total y componentes de energía y potencia. Se
  reutilizó el export local; no se hicieron nuevas peticiones a Datadis.
- **Conclusión:** confirma que la carga y el cálculo de CNMC completaron para
  esta curva. No demuestra paridad con una factura real ni confirma la
  semántica de las etiquetas horarias originales de Datadis. Los importes
  exactos no se conservan.
- **Privacidad:** no se registraron CUPS, código postal, potencias, lecturas,
  importes exactos ni respuestas originales.

### 2026-12-07 — Datadis, consumo de julio

- **Tipo:** resultado comunicado por el usuario de una consulta manual local.
- **Resultado:** la consulta del 1 al 31 de julio de 2025 devolvió 744
  intervalos; cada día tuvo 24 y todos se clasificaron como medidos. No se
  consultaron contratos ni demanda máxima.
- **Conclusión:** la consulta de consumo volvió a responder tras los errores
  500 observados en la web. El recuento confirma cobertura horaria completa
  para ese mes y suministro. Al ser una exportación normalizada, no confirma
  si la etiqueta `date/time` original de Datadis significa inicio o fin del
  intervalo.
- **Privacidad:** no se conservaron lecturas, identificadores, credenciales ni
  respuestas originales.

### 2026-12-06 — Datadis y rango histórico amplio

- **Tipo:** resultados comunicados por el usuario de consultas manuales locales.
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
- **Seguimiento DST:** el usuario consultó del 1 de febrero al 30 de abril de
  2025 y obtuvo 2135 intervalos; el parser anterior dejó sin timestamp la
  etiqueta del 30 de marzo a las `03:00`. Con la hipótesis actual de hora de
  inicio, reprocesar localmente las etiquetas del export produce 2135 marcas
  únicas y consecutivas, y esa fila queda en `03:00+02:00`. La continuidad
  comprueba el mapeo elegido, pero no demuestra por sí sola la semántica del
  endpoint. El export no conserva la calidad original de la fila antes
  irresuelta.
- **Privacidad:** no se conservaron credenciales, CUPS, respuestas originales
  ni rutas locales de exportación.

### 2026-12-05 — Datadis y preparación de CNMC

- **Tipo:** validación manual iniciada localmente.
- **Resultado:** autenticación y consulta de suministros completadas; la
  consulta de contratos devolvió un registro. La petición siguiente, de
  consumo, recibió HTTP 429.
- **CNMC:** no se realizó ninguna petición; la ejecución se detuvo antes de la
  transmisión.
- **Conclusión:** no es evidencia de una consulta de consumo completada ni de
  un contrato CNMC. No repetir mientras siga vigente el rate limit.
- **Privacidad:** no conservar identificadores, potencias, curva, credenciales
  ni respuesta sin sanear de esa cuenta.

### Noviembre de 2026 — muestra Datadis de consumo

- **Tipo:** consulta manual local de dos días; sin consulta asociada de
  contrato o demanda máxima.
- **Resultado agregado:** se observaron 48 intervalos; 46 se etiquetaron como
  medidos y 2 no pudieron asociarse a un instante inequívoco.
- **Conclusión:** muestra limitada a ese rango y cuenta; no valida cobertura
  completa, otras distribuidoras, backfill, límites ni el significado de todos
  los límites de día.
- **Privacidad:** se conserva solo el recuento agregado; no se incluyen fechas
  exactas, lecturas, CUPS ni respuestas.

### Pruebas automatizadas offline

- **Resultado comunicado antes de esta migración documental:** 69 pruebas
  pasaron; Ruff y mypy pasaron.
- **Alcance relevante:** pruebas con HTTP simulado, persistencia por recurso,
  rate limits en consumo/demanda máxima y reproceso de Recorder con datos
  sintéticos.
- **Límite:** no valida Datadis ni CNMC en vivo. Esta entrada no sustituye la
  ejecución local de los comandos actuales; véase [desarrollo](../development.md).

## Plantilla para una nueva entrada

Añadir una sección con fecha, tipo de prueba, resultado agregado, conclusión,
próximo paso y declaración de privacidad. Indicar explícitamente:

- qué servicios se consultaron y cuáles no;
- qué parte del flujo se completó antes de un fallo;
- si el resultado fue mock, desarrollo local o servicio externo;
- cualquier incertidumbre restante.

No añadir salidas crudas de terminal, respuestas HTTP, capturas de cuenta,
CUPS, credenciales ni archivos de lecturas.
