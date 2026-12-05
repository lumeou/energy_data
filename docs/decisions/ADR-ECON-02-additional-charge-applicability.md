# ADR-ECON-02: Aplicabilidad histórica de cargos adicionales

- **Estado:** aceptada
- **Registrado:** 2026-12-05
- **Tipo:** producto | datos

## Contexto

Los cargos adicionales se calculan a partir del histórico de un sensor elegido
por el usuario. Un cargo puede aplicarse solo durante parte de un período de
facturación. La decisión previa trataba cualquier intervalo sin lectura de ese
sensor como cobertura incompleta, impidiendo resumir períodos en que el cargo
no aplicaba.

## Decisión

- Los sensores siguen siendo entidades genéricas de Home Assistant; no se
  requiere ni detecta `energy_periods`.
- Para un cargo adicional configurado, un valor histórico ausente o igual a
  cero significa que el cargo no aplica a ese intervalo y no se repercute.
- Un cargo puede tener valores solo durante algunos días del período sin volver
  incompleta la cobertura por esa causa. La ausencia de datos en otras entradas
  requeridas (por ejemplo, el precio de energía) sigue haciendo parcial el día.
- Energy Data no almacena vigencias para la base EUR/kWh o EUR/día ni para la
  imponibilidad. La configuración actual se aplica al reprocesar todo el
  histórico local; la vigencia del cargo viene del valor o la ausencia del
  sensor externo.

## Alternativas consideradas

- Tratar toda lectura ausente del sensor como dato incompleto: descartada,
  porque un cargo que no aplica puede no producir valor para ese intervalo.
- Tratar como cero cualquier entrada configurada sin lectura: descartada; la
  regla de no-aplicación se limita a los sensores de cargos adicionales.
- Acoplar la integración a `energy_periods`: descartada; las entidades
  genéricas preservan la frontera de proveedor y de configuración acordada.

## Consecuencias y límites

- Los días con los datos requeridos completos siguen contando como cubiertos
  aunque un cargo adicional no tenga valor en parte o todo el día.
- Los ceros explícitos y las ausencias producen el mismo importe de cargo:
  cero. La ausencia no sustituye datos faltantes de energía, impuestos u otras
  entradas requeridas.
- No cambia el esquema de persistencia. Los resúmenes derivados se recalculan
  con esta semántica en la siguiente actualización o reproceso.
- Al cambiar la base o la imponibilidad, el reproceso aplica la nueva
  configuración a todo el histórico guardado; no se conservan versiones
  anteriores de esas opciones.

## Evidencia

- Aclaración del usuario: «si un cargo no aplica para una fecha no tendremos
  valor o lo tendremos a 0 (en ambos casos, no deberíamos repercutirlo en la
  factura)».
- Decisión del usuario: «energy_data no almacenará vigencias»; la selección de
  configuración actual se aplica retroactivamente, mientras que el histórico
  externo determina cuándo hay valor de cargo.
- Pruebas sintéticas verifican ausencia de lecturas, ceros explícitos y cargos
  aplicables solo durante parte del período.

## Sustitución

Esta decisión aclara el criterio de cobertura de cargos adicionales de
ADR-ECON-01; no sustituye el resto del modelo de cálculo. ADR-PROD-02 aclara
que los cambios temporales de precio y condiciones proceden del historial de
las entidades seleccionadas, no de un calendario de tarifas administrado por
Energy Data.
