# ADR-INT-03: Consumir precios ESIOS mediante Home Assistant

- **Estado:** aceptada
- **Fecha:** 2026-12-05

## Contexto

Energy Data necesita fuentes de precios configurables para estimar costes. Home
Assistant dispone de una integración oficial de precios horarios PVPC que
permite configurar un token ESIOS para sensores adicionales, incluidos precios
de excedentes y de mercado abierto. Energy Data ya selecciona sensores de
precio genéricos, sin depender de un dominio de integración concreto.

## Decisión

- Usar la integración oficial PVPC de Home Assistant como fuente opcional de
  entidades PVPC/ESIOS, en vez de implementar autenticación y cliente ESIOS
  propios por ahora.
- El usuario selecciona en Energy Data la entidad de precio necesaria; el token
  ESIOS, si se configura, permanece dentro de la integración oficial.
- Mantener la selección y validación basadas en unidad, estado, clase de
  estado e histórico de Recorder, no en el dominio de integración.

## Consecuencias y límites

- No hay dependencia obligatoria de ESIOS ni de la integración PVPC.
- Energy Data permite seleccionar una entidad de precio de excedentes para
  calcular créditos de exportación si su unidad e histórico de Recorder son
  compatibles. No descubre automáticamente las entidades de la integración
  PVPC ni depende de ella.
- La simulación PVPC de CNMC es independiente y opt-in; no sustituye el
  cálculo de tarifa configurada ni implementa comparación de ofertas libres.
- Antes de calcular con una entidad concreta se debe confirmar que sus
  estadísticas y unidades son compatibles con los requisitos de Recorder.

## Evidencia

- Documentación oficial de Home Assistant:
  [Spain electricity hourly pricing (PVPC)](https://www.home-assistant.io/integrations/pvpc_hourly_pricing/)
- Decisión de arquitectura: consumir el precio PVPC mediante la integración
  oficial de Home Assistant y evitar un cliente ESIOS propio.
