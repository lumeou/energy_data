# ADR-HA-02: Compatibilidad de plataforma y validación externa

- **Estado:** aceptada (registro retrospectivo)
- **Registrado:** 2026-12-05
- **Tipo:** compatibilidad, operación

## Contexto

El proyecto necesita un mínimo reproducible de Home Assistant/Python y
verificación repetible sin depender de cuentas Datadis ni transferir datos a
servicios externos durante CI. La lectura de estadísticas horarias usa una API
interna de Recorder en la versión seleccionada.

## Decisión

- Mantener Home Assistant 2026.11.3 como mínimo declarado actual y Python
  3.14.2+ como requisito, de acuerdo con el `pyproject.toml`.
- Mantener `homeassistant==2026.11.3` para el entorno de desarrollo hasta que
  una actualización de compatibilidad se evalúe y pruebe deliberadamente.
- Usar pytest, Ruff y mypy como validaciones del proyecto; las pruebas de HTTP
  usan mocks y datos sintéticos.
- No ejecutar llamadas live de Datadis/CNMC en CI. Cualquier validación externa
  es manual, explícita, local y documentada de forma saneada.
- Revalidar la API interna de Recorder cuando cambie la versión mínima de HA.

## Alternativas consideradas

- Ejecutar pruebas de cuenta real en CI: descartado por privacidad,
  credenciales, rate limits y falta de determinismo.
- Afirmar compatibilidad con versiones no ejecutadas: descartado.

## Consecuencias y límites

- HA 2026.12.0 no está certificado actualmente; no debe anunciarse como
  soportado hasta probarlo.
- Las pruebas con mocks no demuestran disponibilidad real ni contrato de los
  servicios externos.
- Los cambios de mínimo o de API interna requieren actualizar
  [VERSIONS.md](../../VERSIONS.md), pruebas y documentación afectada.

## Evidencia

- `pyproject.toml` fija Home Assistant 2026.11.3 y requiere Python 3.14.2+.
- [VERSIONS.md](../../VERSIONS.md) registra el mínimo y la dependencia interna
  de Recorder.
- La política de validación live está descrita en la
  [guía de desarrollo](../development.md).
