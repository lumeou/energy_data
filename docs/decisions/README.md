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
- Usar la [plantilla](0000-template.md); numerar el siguiente ADR disponible.

## Índice

| ADR | Estado | Decisión |
|---|---|---|
| [0001](0001-datadis-private-api.md) | Aceptada para implementación experimental; validación parcial | Aislar el cliente Datadis privado detrás de la frontera de proveedor. |
| [0002](0002-cnmc-opt-in.md) | Aceptada para implementación experimental; servicio sin validar en vivo | Simulación CNMC opt-in por suministro, solo mediante acción explícita. |
| [0003](0003-esios-through-home-assistant.md) | Aceptada | Consumir sensores ESIOS/PVPC a través de Home Assistant cuando se configure; sin cliente ESIOS propio. |
| [0004](0004-market-tariff-calculation.md) | Aceptada | Calcular tarifa configurada con sensores genéricos, histórico horario y cobertura explícita. |
| [0005](0005-product-scope-and-provider-boundaries.md) | Aceptada (registro retrospectivo) | Delimitar el MVP y mantener el modelo central independiente del proveedor. |
| [0006](0006-persistence-and-backfill.md) | Aceptada (registro retrospectivo) | Persistir recursos y cursores independientemente para sincronizar de forma recuperable. |
| [0007](0007-time-and-data-quality.md) | Aceptada (registro retrospectivo) | Preservar calidad, ausencia y ambigüedad temporal sin convertirlas en datos válidos. |
| [0008](0008-entity-identity.md) | Aceptada (registro retrospectivo) | Mantener identidades opacas y estables; migrar explícitamente tras publicar. |
| [0009](0009-platform-compatibility-and-validation.md) | Aceptada (registro retrospectivo) | Declarar compatibilidad mínima y evitar validaciones externas en CI. |
| [0010](0010-additional-charge-applicability.md) | Aceptada | La ausencia o cero en el sensor de un cargo adicional indica que no aplica en ese intervalo. |
| [0011](0011-invoice-rounding.md) | Aceptada | Mantener precisión interna; la estimación no reproduce necesariamente el redondeo por líneas de cada factura. |
| [0012](0012-hacs-distribution.md) | Aceptada | Distribución inicial mediante HACS desde un repositorio GitHub del usuario; reconsiderar Core cuando el proyecto madure. |

Las decisiones actuales describen una integración experimental, no un producto
publicado ni un contrato oficial con Datadis o CNMC.
