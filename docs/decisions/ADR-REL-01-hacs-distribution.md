# ADR-REL-01: Distribución inicial mediante HACS

- **Estado:** aceptada
- **Registrado:** 2026-12-05
- **Tipo:** producto | mantenimiento

## Contexto

El proyecto aún está en fase experimental y mantiene gates pendientes de
validación del proveedor y del MVP. Se necesita fijar un canal inicial sin
comprometerse todavía con la contribución o certificación como integración de
Home Assistant Core.

## Decisión

- Distribuir inicialmente mediante HACS, alojando el código en el repositorio
  GitHub del proyecto: <https://github.com/lumeou/energy_data>.
- Reconsiderar una posible contribución a Home Assistant Core cuando el
  proyecto esté más maduro.
- No publicar ni declarar soporte general hasta cerrar los gates del MVP y
  definir el proceso de mantenimiento y release.

## Consecuencias y límites

- La decisión selecciona el canal inicial, pero no significa que la
  integración ya esté publicada o disponible en HACS.
- El repositorio existe y está en preparación para hacerse público. La
  integración aún no se ha publicado como release de HACS.
- Antes de publicar, deben cerrarse los gates del MVP, revisarse los requisitos
  de HACS y validarse los recursos de marca. El icono actual está por debajo
  del tamaño recomendado por Home Assistant.
- No se declaran un tier de Home Assistant Core ni sus metadatos mientras esa
  posibilidad siga aplazada.

## Evidencia

- El repositorio del proyecto y sus metadatos de integración están configurados
  para la distribución inicial mediante HACS.
