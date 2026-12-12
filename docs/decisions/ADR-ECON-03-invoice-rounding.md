# ADR-ECON-03: Precisión y redondeo de importes estimados

- **Estado:** aceptada
- **Registrado:** 2026-12-05
- **Tipo:** producto | datos

## Contexto

El cálculo conserva precisión decimal al sumar importes horarios, componentes
diarios e impuestos. Al compararlo con una factura compartida, el total difirió
en un céntimo porque la factura redondea ciertos conceptos y bases antes de
sumarlos. La integración no modela las líneas de factura de cada comercializadora:
el precio se obtiene de sensores horarios genéricos y la potencia se configura
como un coste diario total.

## Decisión

- Mantener la precisión interna durante el cálculo de costes, impuestos y
  resúmenes; no redondear cada lectura horaria a céntimos.
- No prometer que un período con cobertura completa coincida exactamente con
  una factura. “Completo” describe la cobertura de datos seleccionados, no la
  reproducción del redondeo o de las líneas de facturación.
- Aceptar posibles diferencias de un céntimo en estimaciones. La paridad exacta
  con una factura queda fuera del alcance actual.

## Alternativas consideradas

- Redondear solo el total final: no reproduce necesariamente el total de
  factura; la comparación previa mantuvo una diferencia de un céntimo.
- Redondear cada hora: descartado porque acumularía redondeos que la factura
  aplica a conceptos o subtotales, no necesariamente a cada lectura.
- Configurar grupos de líneas por período y comercializadora: podría acercar
  la paridad, pero exigiría modelar líneas y tramos que la integración ha
  decidido mantener agnósticos.

## Consecuencias y límites

- No cambia el motor de cálculo ni se guardan importes o lecturas de la factura
  usada en la comparación.
- Las facturas completas pueden diferir en céntimos aunque todos los datos
  requeridos estén cubiertos.
- Si se necesitara paridad exacta, habría que diseñar explícitamente un modelo
  de líneas de factura y sus reglas de redondeo; no basta con redondear el total.

## Evidencia

- Criterio de producto: se acepta que una estimación difiera de una factura
  por el redondeo individual de sus líneas.
- Una comparación aritmética identificó una diferencia menor debida al
  redondeo por líneas; no se conserva la factura ni sus importes como fixture.
