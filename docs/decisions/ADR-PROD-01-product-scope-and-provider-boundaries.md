# ADR-PROD-01: Alcance inicial del producto y frontera de proveedor

- **Estado:** sustituida por
  [ADR-PROD-02](ADR-PROD-02-data-and-economics.md)
- **Registrado:** 2026-12-05
- **Tipo:** producto, arquitectura

> Este ADR conserva el alcance inicial como antecedente. Si difiere de
> [ADR-PROD-02](ADR-PROD-02-data-and-economics.md), prevalece ADR-PROD-02.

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
- Una Config Entry representa un suministro/CUPS y contiene la configuración
  tarifaria de ese suministro; el alcance vigente permite varios perfiles de
  sensores por entrada, según [ADR-PROD-02](ADR-PROD-02-data-and-economics.md).
- Los datos del proveedor alimentan sensores y estadísticas; la lectura en
  tiempo real, modificación de contratos e importación de facturas quedan
  fuera del producto.
- Los perfiles tarifarios consumen entidades sensor genéricas de Home
  Assistant y su histórico; no detectan ni requieren `energy_periods`.
- La integración oficial PVPC de Home Assistant es una posible fuente de
  sensores ESIOS/PVPC; Energy Data no implementa autenticación ESIOS propia.
- Las estadísticas son opcionales para el panel Energy; se documenta el riesgo
  de duplicar importación si otra fuente ya mide el mismo flujo.
- Los datos que representan series históricas se exponen mediante sensores o
  estadísticas con identidad estable, no como atributos cambiantes de un
  sensor no diseñado para historial.
- Los cálculos de varios perfiles configurados son comparables según
  [ADR-PROD-02](ADR-PROD-02-data-and-economics.md). Este ADR no define un
  catálogo o mecanismo de selección de ofertas ni una tarjeta propia.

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
- Véanse [ADR-INT-03](ADR-INT-03-esios-through-home-assistant.md) y
  [ADR-ECON-01](ADR-ECON-01-market-tariff-calculation.md).

## Sustitución

El objetivo de producto y sus dos responsabilidades principales quedan
actualizados por [ADR-PROD-02](ADR-PROD-02-data-and-economics.md), que es la
fuente vigente para el número de perfiles y la comparación de sus resultados.
Se conservan las restricciones compatibles con esa decisión: separación por
suministro, entradas tarifarias genéricas, ausencia de dependencia obligatoria
de `energy_periods`, y exclusión de la lectura en tiempo real, modificación de
contratos e importación de facturas.
