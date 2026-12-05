# ADR 0005: Alcance del producto y frontera de proveedor

- **Estado:** aceptada (registro retrospectivo)
- **Registrado:** 2026-12-05
- **Tipo:** producto, arquitectura

## Contexto

El proyecto parte de una integración anterior centrada en UFD/PVPC, pero su
propósito es consultar datos históricos de suministro y calcular estimaciones
configurables, no monitorizar la vivienda en tiempo real. La primera fuente
disponible es Datadis, aunque sus endpoints son privados y no constituyen un
contrato oficial. El usuario decidió aislar los datos de proveedor y evitar
dependencias implícitas en integraciones externas.

## Decisión

- El modelo de dominio es independiente del proveedor y Datadis es el único
  adaptador inicial; la frontera no garantiza soporte futuro de otros
  proveedores.
- Una Config Entry representa un suministro/CUPS y contiene su configuración
  de tarifa propia.
- Los datos del proveedor alimentan sensores y estadísticas; la lectura en
  tiempo real, modificación de contratos e importación de facturas quedan
  fuera del producto.
- La tarifa configurada consume entidades genéricas de Home Assistant y sus
  estadísticas; no detecta ni requiere `energy_periods`.
- La integración oficial PVPC de Home Assistant es una posible fuente de
  sensores ESIOS/PVPC; Energy Data no implementa autenticación ESIOS propia.
- Las estadísticas son opcionales para el panel Energy; se documenta el riesgo
  de duplicar importación si otra fuente ya mide el mismo flujo.
- Los datos que representan series históricas se exponen mediante sensores o
  estadísticas con identidad estable, no como atributos cambiantes de un
  sensor no diseñado para historial.
- La comparación de varias ofertas y una tarjeta propia se aplazan.

## Alternativas consideradas

- Mantener UFD/PVPC como modelo central: descartado porque condicionaría la
  integración a un proveedor y cálculo concretos.
- Implementar varios adaptadores desde el MVP: aplazado por falta de evidencia
  y necesidad de verificar primero el flujo Datadis.
- Integrar directamente `energy_periods` o ESIOS: descartado como dependencia
  obligatoria; se usan sensores genéricos y/o la integración oficial de HA.

## Consecuencias y límites

- La compatibilidad real de Datadis se debe documentar como experimental y
  respaldar con validación por distribuidora.
- El histórico y las estimaciones no sustituyen un contador local ni una
  factura.
- El alcance aplazado permanece visible en el
  [roadmap](../project/roadmap.md).

## Evidencia

- Acuerdos recogidos durante la definición del MVP y en el borrador de alcance
  anterior; registrados aquí retrospectivamente.
- Véanse [ADR 0003](0003-esios-through-home-assistant.md) y
  [ADR 0004](0004-market-tariff-calculation.md).
