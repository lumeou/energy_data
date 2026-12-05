# ADR-INT-02: Simulación PVPC externa mediante CNMC

- **Estado:** aceptada para implementación experimental; contrato del servicio pendiente de verificación
- **Fecha:** 2026-12-04

## Contexto

El alcance del MVP mantiene una estimación PVPC junto a la estimación de la tarifa configurada. La simulación requiere enviar una curva horaria de consumo a un servicio externo y asociarla al suministro. Esos datos son sensibles y el servicio web no ofrece, en la evidencia revisada hasta ahora, un contrato de API estable que permita confirmar de forma independiente el formato, la semántica de los resultados o la retención.

El usuario aceptó que se implemente siguiendo el comportamiento de referencia de `ufd_energy`. Posteriormente autorizó una prueba real controlada de CNMC, que todavía no se ha ejecutado. La ejecución local del 2026-12-05 se detuvo por un `429` de Datadis antes de llegar al paso CNMC. La herramienta local exige una confirmación separada inmediatamente antes de transmitir datos; no se necesitan credenciales CNMC.

## Decisión

- La opción está desactivada por defecto e independiente para cada entrada/CUPS.
- Habilitarla requiere un código postal de cinco cifras. La transmisión solo ocurre después de que el usuario pulse el botón de simulación de esa entrada.
- La petición incluye el CUPS, código postal, potencias contratadas y curva horaria completa de consumo medido para el periodo disponible. No se envían lecturas estimadas, horas ambiguas ni datos ausentes convertidos a cero.
- Los errores no se convierten en estimaciones de éxito, y no se registran el CUPS, la curva, las respuestas sin sanear ni otros datos de la petición.
- Las pruebas usan datos sintéticos y HTTP simulado. No se hacen llamadas a CNMC en pruebas ni automáticamente durante la sincronización.

## Consecuencias y límites

- Al activar la opción y pulsar el botón, el usuario autoriza la transferencia al simulador externo; esta integración no puede confirmar cómo CNMC procesa o retiene esos datos.
- El cliente se basa en un formato y rutas observados, no en un contrato estable verificado. El formato de carga, parámetros, respuesta, límites y tratamiento de transiciones DST siguen pendientes de verificación.
- La estimación debe presentarse como resultado de simulación, no como factura ni importe garantizado.
- No realizar llamadas automáticamente ni en CI. La autorización para la prueba controlada no cambia el opt-in por entrada ni elimina la confirmación local justo antes del envío. No solicitar ni usar credenciales CNMC; la interfaz actual no las requiere.

## Evidencia consultada

- [CNMC — Comparador de ofertas de energía](https://comparador.cnmc.gob.es/)
- Comportamiento de referencia de la integración local `ufd_energy`; los detalles del contrato de API no se consideran verificados por esa referencia.
