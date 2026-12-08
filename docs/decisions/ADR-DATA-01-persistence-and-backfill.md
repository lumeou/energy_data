# ADR-DATA-01: Persistencia y recuperación del backfill

- **Estado:** aceptada (registro retrospectivo)
- **Registrado:** 2026-12-05
- **Tipo:** arquitectura, datos

## Contexto

La sincronización solicita contratos, consumo y demanda máxima de Datadis.
Un rate limit posterior no debe descartar datos ya obtenidos. Recorder contiene
las estadísticas medidas y los históricos de precio seleccionados, mientras
que el cálculo requiere conservar lecturas normalizadas para reprocesar y
reanudar la sincronización.

## Decisión

- Usar el `Store` nativo de Home Assistant por Config Entry para persistir los
  modelos normalizados de contrato, consumo y demanda máxima; no crear una
  base de datos propia para el MVP.
- Persistir cada recurso exitoso antes de pedir el siguiente. Mantener el
  cursor de sincronización de consumo y demanda máxima por separado, además de
  un marcador de contratos.
- Reanudar desde el último cursor correcto con tres días de solapamiento para
  permitir correcciones recientes. Combinar las lecturas de forma idempotente.
- Si ya existe un Store local, restaurarlo durante el refresco inicial y no
  contactar con el proveedor al arrancar o recargar Home Assistant. Dejar las
  consultas para el intervalo diario o una acción explícita. Una entrada nueva
  sin Store conserva la carga inicial.
- Ofrecer una resincronización completa explícita que empieza en el límite
  histórico declarado por el proveedor. Mantener las respuestas en memoria y
  sustituir cachés y cursores en una única persistencia solo después de que
  todas las consultas terminen correctamente; cualquier fallo conserva el
  estado anterior completo. No se reintenta automáticamente.
- Si una resincronización completa falla y existe una instantánea local válida,
  el coordinador mantiene esa instantánea disponible y el botón propaga el
  fallo de la acción. La caché anterior no se presenta como una sincronización
  completada.
- Al completar una resincronización completa, reconstruir las estadísticas de
  Recorder desde el histórico reemplazado para retirar filas con timestamps
  antiguos.
- Un fallo no mueve el cursor de ese recurso. No se considera recuperable una
  respuesta parcial que el proveedor no entregó.
- Usar Recorder para estadísticas propias de consumo y lectura del histórico
  de entidades de precio; el botón de reproceso consulta esas fuentes locales
  y no contacta con Datadis.
- No guardar respuestas crudas, credenciales ni tokens en el histórico de
  proveedor.

## Alternativas consideradas

- Persistir todo solo en Recorder: no sirve como único almacén para contratos,
  estado de sincronización y lecturas sin timestamp resuelto.
- Base de datos propia: no se justifica mientras el `Store` de HA cubra el
  backfill actual.
- Guardar únicamente al completar todos los endpoints: descartado porque un
  429 posterior perdería el progreso de recursos anteriores.

## Consecuencias y límites

- El solapamiento de tres días no reduce necesariamente la consulta: la API
  observada agrupa consumo por mes, y el mes completo puede volver a solicitarse.
- Una resincronización completa puede repetir consultas ya completadas si falla
  una petición; la acción avisa del volumen de peticiones y del riesgo de
  HTTP 429.
- El arranque desde caché puede mostrar datos antiguos hasta la próxima
  actualización diaria o una sincronización explícita; una caché parcial puede
  no tener todavía un timestamp de última sincronización.
- No se puede retomar dentro de una petición rechazada ni validar una política
  de cuotas sin evidencia externa.
- La ventana histórica usada por el cliente procede de evidencia secundaria y
  no está confirmada por Datadis.
- Una migración de esquema de Store debe actualizar versión y tener pruebas de
  compatibilidad.

## Evidencia

- `coordinator.py` conserva por separado los cursores y llama a persistencia
  parcial después de cada éxito.
- `tests/integration/test_coordinator_backfill.py` simula 429 en consumo y
  demanda máxima y verifica que el siguiente intento conserva los éxitos.
- Validación externa de 2026-12-05: contratos obtenidos y solicitud de consumo
  limitada; no hubo datos parciales de esa petición.
