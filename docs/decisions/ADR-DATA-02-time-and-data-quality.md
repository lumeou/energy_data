# ADR-DATA-02: Semántica temporal y calidad de datos

- **Estado:** aceptada como hipótesis de trabajo; pendiente de confirmar para
  el endpoint privado de Datadis
- **Registrado:** 2026-12-06
- **Tipo:** datos

## Contexto

Las lecturas de consumo pueden ser medidas, estimadas o de calidad no conocida.
La fecha y hora del endpoint privado no declaran de forma inequívoca en la
documentación disponible si marcan el inicio o el fin del intervalo. Una
descarga de la documentación pública describe consumo horario agregado
(`mi1`–`mi25`), pero no resuelve la semántica de `timeCurve`.

## Decisión

- Tratar `date` y `time` de cada lectura como el inicio del intervalo horario,
  hasta obtener evidencia directa que contradiga esta hipótesis.
- `timestamp` es el instante de inicio con zona horaria; `local_date` y
  `local_time` representan el mismo inicio en hora local. Para una hora válida,
  ambos formatos deben coincidir exactamente al convertir la zona.
- Interpretar `00:00` como el inicio del día indicado; la última lectura del
  día empieza a las `23:00` y termina a las `24:00` del calendario local.
- Mantener `timestamp=None` para inicios locales ambiguos o inexistentes por
  DST; no asignar pliegues repetidos por orden de respuesta.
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

- Interpretar la hora recibida como fin del intervalo: no se adopta porque la
  documentación disponible no lo confirma y hacía que `timestamp` y la hora
  local describieran momentos distintos.
- Asignar una zona horaria/offset a una hora repetida según orden de respuesta:
  descartado porque la respuesta no aporta evidencia suficiente.
- Tratar campos opcionales ausentes como cero: descartado porque cambia la
  semántica de consumo, cobertura e impuestos.

## Consecuencias y límites

- La convención de inicio es una hipótesis de implementación, no una garantía
  contractual de la API privada. Se debe revisar ante documentación específica
  del endpoint o una fixture saneada que indique explícitamente el extremo del
  intervalo.
- Las marcas de tiempo de lecturas ya guardadas se vuelven a derivar de
  `local_date`/`local_time` al cargarlas. Las estadísticas de Recorder creadas
  con la interpretación experimental anterior no se eliminan automáticamente
  y requieren una estrategia de migración antes de reutilizar esa historia.
- La cobertura y el resultado CNMC pueden ser parciales o no estar disponibles
  aunque se conserve una lectura local.
- Las tarifas diarias se distribuyen según las horas reales del día local; el
  resultado sigue sujeto a las reglas de estimación del
  [ADR-ECON-01](ADR-ECON-01-market-tariff-calculation.md).

## Evidencia

- `models.py` conserva `timestamp=None` y estados de calidad explícitos.
- `coordinator.py` filtra estadísticas a datos medidos con timestamp válido.
- En las muestras comunicadas por el usuario, las lecturas son horarias y
  `00:00` aparece entre las etiquetas de cada fecha. La continuidad de la serie
  no demuestra por sí sola si la API etiqueta el inicio o el fin.
- La descarga consultada documenta la API pública agregada y `mi1`–`mi25`;
  no especifica `timeCurve.date/time` de la API privada.
- Pruebas sintéticas cubren el límite `00:00`, el salto de primavera y el
  pliegue repetido de otoño.
