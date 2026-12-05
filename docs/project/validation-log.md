# Registro de validación externa

Este registro conserva evidencia útil para el roadmap, no instrucciones de
producto. Los ejemplos se redactan de forma agregada y saneada: no registrar
CUPS, credenciales, contratos completos, lecturas individuales, tokens ni
respuestas originales. Los archivos de lecturas normalizadas también son datos
privados y no deben versionarse.

## Entradas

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
