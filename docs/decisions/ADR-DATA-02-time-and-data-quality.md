# ADR-DATA-02: Semántica temporal y calidad de datos

- **Estado:** aceptada; semántica observada en una muestra, contrato privado
  aún no confirmado para todas las distribuidoras
- **Registrado:** 2026-12-07
- **Tipo:** datos

## Contexto

Las lecturas de consumo pueden ser medidas, estimadas o de calidad no conocida.
La documentación pública describe consumo horario agregado (`mi1`–`mi25`),
pero no documenta la semántica de `timeCurve` en la API privada. Una
comparación autorizada de una descarga web con la exportación normalizada de
la API confirmó que las etiquetas de la muestra identifican el fin del
intervalo.

## Decisión

- Tratar `timeCurve.date/time` como etiqueta del fin del intervalo, según la
  muestra observada. En ella, `01:00` representa el intervalo que empieza a
  `00:00`; Datadis representa el cierre `24:00` como `00:00` en la misma fecha.
- Mantener el modelo interno normalizado al inicio del intervalo: `timestamp`,
  `local_date` y `local_time` identifican ese inicio. El adaptador conserva por
  separado `source_date` y `source_time` para no perder la etiqueta original.
- Convertir el fin a inicio restando una hora real en UTC, no una hora de reloj
  local; así el intervalo que termina a las `03:00` tras el salto de primavera
  comienza a la `01:00` local anterior al cambio.
- Mantener `timestamp=None` y `local_time=None` cuando el fin ambiguo o
  inexistente no permite determinar un inicio inequívoco. No asignar pliegues
  repetidos por orden de respuesta.
- Importar a estadísticas de consumo medido solo lecturas que el proveedor
  etiqueta como reales y que tengan timestamp inequívoco.
- No reemplazar lecturas estimadas, faltantes, inválidas o no disponibles por
  cero. Un cero explícito del proveedor o de un sensor es un dato válido.
- El día se considera completo según el número de intervalos horarios esperado
  en su calendario local, incluidas jornadas de 23/25 horas, y la presencia de
  cada entrada configurada.
- Una simulación que requiere curva completa rechaza faltantes, datos estimados
  y tiempos ambiguos; no los rellena.

## Alternativas consideradas

- Usar el fin del intervalo como timestamp interno: no se adopta porque los
  cálculos tarifarios y las estadísticas internas consumen el timestamp de
  inicio; CNMC ya convierte ese inicio a su etiqueta de fin. La etiqueta de
  origen se conserva aparte para facilitar la comparación con Datadis.
- Asignar una zona horaria/offset a una hora repetida según orden de respuesta:
  descartado porque la respuesta no aporta evidencia suficiente.
- Tratar campos opcionales ausentes como cero: descartado porque cambia la
  semántica de consumo, cobertura e impuestos.

## Consecuencias y límites

- La semántica de fin está confirmada por comparación para una muestra y
  suministro, no es una garantía contractual de la API privada ni de todas las
  distribuidoras.
- Las lecturas antiguas del Store que preceden a `consumption_time_role` y las
  exportaciones saneadas schema v2 se migran reinterpretando sus campos locales
  como etiquetas Datadis de fin. El Store nuevo persiste el inicio normalizado,
  la marca temporal con offset y las etiquetas fuente.
- Las estadísticas de Recorder que ya se hubieran importado con la hipótesis
  anterior no se corrigen por cambiar el Store; deben reprocesarse desde las
  lecturas normalizadas si existen. En la prueba local comunicada anteriormente
  no se habían importado esas estadísticas.
- La cobertura y el resultado CNMC pueden ser parciales o no estar disponibles
  aunque se conserve una lectura local.
- Las tarifas diarias se distribuyen según las horas reales del día local; el
  resultado sigue sujeto a las reglas de estimación del
  [ADR-ECON-01](ADR-ECON-01-market-tariff-calculation.md).

## Evidencia

- `models.py` conserva `timestamp=None` y estados de calidad explícitos.
- `coordinator.py` filtra estadísticas a datos medidos con timestamp válido.
- En la comparación del 2026-12-07, 13 etiquetas web `01:00`–`23:00`
  coincidieron en valor con la misma fecha/hora de la exportación de API; la
  fila web `24:00` coincidió con la fila API `00:00` de esa fecha. Los valores
  no se conservaron. Esto respalda el significado de fin para esa muestra.
- La descarga consultada documenta la API pública agregada y `mi1`–`mi25`;
  no especifica `timeCurve.date/time` de la API privada.
- Pruebas sintéticas cubren las etiquetas de fin `00:00`/`24:00`, el salto de
  primavera y el pliegue repetido de otoño.
