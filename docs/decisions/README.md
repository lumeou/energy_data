# Registro de decisiones de arquitectura y producto

Los ADR registran decisiones materiales que condicionan comportamiento,
privacidad, límites de producto, arquitectura, datos, compatibilidad o
mantenimiento. No son un diario de cada cambio ni sustituyen la guía de usuario
o la hoja de ruta.

## Cómo mantenerlos

- Un ADR aceptado explica contexto, decisión y consecuencias; incluye
  alternativas relevantes y evidencia cuando existan.
- Registrar los acuerdos retrospectivos como tales. No inventar fechas,
  confirmaciones de servicios ni motivos no observados.
- Una decisión todavía abierta permanece como tarea/pregunta en el
  [roadmap](../project/roadmap.md), no como ADR aceptado.
- No borrar una decisión que dejó de aplicarse: marcarla como sustituida y
  enlazar el ADR que la reemplaza.
- Antes de cambiar una decisión aceptada, revisar su ADR y anotar impacto de
  migración en el nuevo registro.
- Usar la [plantilla](ADR-TEMPLATE.md). Los prefijos identifican el tema y la
  secuencia se mantiene dentro de cada tema: `PROD` producto, `ARCH`
  arquitectura, `ECON` economía, `DATA` datos, `INT` integraciones, `HA`
  Home Assistant y `REL` distribución/mantenimiento.
- Ordenar primero las decisiones generales y de mayor alcance; agrupar debajo
  las decisiones más concretas. No usar la fecha como criterio principal de
  orden.

## Índice por tema

### Producto y alcance

| ADR | Estado | Decisión |
|---|---|---|
| [ADR-PROD-02](ADR-PROD-02-data-and-economics.md) | Aceptada | Separar adquisición/exposición de datos y calcular/comparar resultados históricos para perfiles tarifarios definidos por sensores. |
| [ADR-PROD-01](ADR-PROD-01-product-scope-and-provider-boundaries.md) | Sustituida por ADR-PROD-02 | Alcance inicial del producto y frontera de proveedor. Se conserva como antecedente. |

### Arquitectura

| ADR | Estado | Decisión |
|---|---|---|
| [ADR-ARCH-01](ADR-ARCH-01-provider-facade.md) | Aceptada | Usar una fachada pequeña para aislar proveedores, sin framework genérico de plugins. |

### Economía y facturación estimada

| ADR | Estado | Decisión |
|---|---|---|
| [ADR-ECON-01](ADR-ECON-01-market-tariff-calculation.md) | Aceptada | Calcular costes con sensores genéricos, histórico y cobertura explícita. |
| [ADR-ECON-02](ADR-ECON-02-additional-charge-applicability.md) | Aceptada | La ausencia o cero en el sensor de un cargo adicional indica que no aplica en ese intervalo. |
| [ADR-ECON-03](ADR-ECON-03-invoice-rounding.md) | Aceptada | Mantener precisión interna; la estimación no reproduce necesariamente el redondeo por líneas de cada factura. |

### Datos, persistencia y calidad temporal

| ADR | Estado | Decisión |
|---|---|---|
| [ADR-DATA-01](ADR-DATA-01-persistence-and-backfill.md) | Aceptada (registro retrospectivo) | Persistir recursos y cursores independientemente para sincronizar de forma recuperable. |
| [ADR-DATA-02](ADR-DATA-02-time-and-data-quality.md) | Aceptada (registro retrospectivo) | Preservar calidad, ausencia y ambigüedad temporal sin convertirlas en datos válidos. |

### Integraciones externas

| ADR | Estado | Decisión |
|---|---|---|
| [ADR-INT-01](ADR-INT-01-datadis-private-api.md) | Aceptada para implementación experimental; validación parcial | Aislar el cliente Datadis privado detrás del adaptador. |
| [ADR-INT-02](ADR-INT-02-cnmc-opt-in.md) | Aceptada para implementación experimental; contrato del servicio sin validar | Simulación PVPC CNMC opt-in y explícita; autoconsumo y exportación no se envían. |
| [ADR-INT-03](ADR-INT-03-esios-through-home-assistant.md) | Aceptada | Consumir sensores ESIOS/PVPC a través de Home Assistant cuando se configure; sin cliente ESIOS propio. |

### Home Assistant y compatibilidad

| ADR | Estado | Decisión |
|---|---|---|
| [ADR-HA-01](ADR-HA-01-entity-identity.md) | Aceptada (registro retrospectivo) | Mantener identidades opacas y estables; migrar explícitamente tras publicar. |
| [ADR-HA-02](ADR-HA-02-platform-compatibility-and-validation.md) | Aceptada (registro retrospectivo) | Declarar compatibilidad mínima y evitar validaciones externas en CI. |

### Distribución y mantenimiento

| ADR | Estado | Decisión |
|---|---|---|
| [ADR-REL-01](ADR-REL-01-hacs-distribution.md) | Aceptada | Distribución inicial mediante HACS desde el repositorio GitHub del usuario; reconsiderar Core cuando el proyecto madure. |

Las decisiones actuales describen una integración experimental, no un
producto publicado ni un contrato oficial con Datadis o CNMC. La configuración
de tarifas no mantiene calendarios propios: la fuente de sensores aporta los
valores horarios, diarios y sus cambios temporales.
