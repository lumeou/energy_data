# ADR-HA-01: Identidad de entidades y estadísticas

- **Estado:** aceptada (registro retrospectivo)
- **Registrado:** 2026-12-05
- **Tipo:** arquitectura, compatibilidad

## Contexto

Home Assistant conserva historial y referencias de entidades/estadísticas por
sus identificadores. Cambiar IDs una vez publicada la integración puede
desvincular dashboards, automatizaciones y Recorder. El CUPS es un identificador
del suministro y no debe aparecer en IDs técnicos ni registros.

## Decisión

- Derivar las identidades de dispositivo/entidad/estadística de un hash estable
  del CUPS y claves funcionales estables; no incluir el CUPS completo en el ID.
- Usar IDs persistentes propios para cargos adicionales, de modo que editar un
  cargo conserve su identidad y eliminarlo retire su entidad.
- No hay IDs publicados a usuarios todavía; antes de la primera release,
  documentar el catálogo y confirmar la identidad inicial.
- Después de publicar, toda modificación de identidad debe incluir un plan de
  migración de entity registry/estadísticas y una comunicación al usuario.

## Alternativas consideradas

- Incluir CUPS o nombre modificable en los IDs: descartado por privacidad y
  riesgo de inestabilidad.
- Tratar cambios de ID como renombrado cosmético: descartado porque los IDs
  afectan al historial y referencias externas de HA.

## Consecuencias y límites

- La implementación debe probar unicidad, persistencia y eliminación/edición
  de cargos; una etiqueta visible puede cambiar sin cambiar el `unique_id`.
- Los valores hash no son una medida de anonimización frente a ataques de
  diccionario; el CUPS continúa siendo dato sensible en la Config Entry y no
  se debe registrar ni exportar.
- La identidad exacta y cualquier migración se documentarán antes de publicar
  la integración.

## Evidencia

- `config_flow.py` genera el unique ID de entrada a partir del CUPS.
- `coordinator.py`, `sensor.py` y `button.py` derivan IDs de entidades de la
  identidad del suministro.
- El flujo de cargos adicionales conserva un ID al editar y elimina la entidad
  registrada al retirar el cargo.
