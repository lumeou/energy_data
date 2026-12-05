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

- Distribuir inicialmente mediante HACS, alojando el código en un repositorio
  GitHub del usuario: <https://github.com/lumeou/energy_data>.
- Reconsiderar una posible contribución a Home Assistant Core cuando el
  proyecto esté más maduro.
- No publicar ni declarar soporte general hasta cerrar los gates del MVP y
  definir el proceso de mantenimiento y release.

## Consecuencias y límites

- La decisión selecciona el canal inicial, pero no significa que la
  integración ya esté publicada o disponible en HACS.
- El repositorio aún debe crearse o confirmarse y el código debe revisarse
  antes de subirlo. La visibilidad del repositorio queda pendiente; para una
  distribución general mediante HACS deberá ser accesible a sus usuarios.
- Los metadatos de publicación, branding y proceso de releases se concretarán
  antes de publicar.
- No se declaran un tier de Home Assistant Core ni sus metadatos mientras esa
  posibilidad siga aplazada.

## Evidencia

- Decisión del usuario: «El canal de distribución en principio será mediante
  HACS como el resto de proyectos en el workspace. Subiremos este código a mi
  github. Cuando lo tengamos más maduro ya veremos.»
- URL indicada por el usuario: <https://github.com/lumeou/energy_data>.
