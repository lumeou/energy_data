# ADR-DATA-02: Semántica temporal y calidad de datos

- **Estado:** aceptada (registro retrospectivo)
- **Registrado:** 2026-12-05
- **Tipo:** datos

## Contexto

Las lecturas de consumo pueden ser medidas, estimadas o de calidad no conocida.
La hora local puede repetirse o no existir durante cambios horarios; algunas
etiquetas `00:00` aún no tienen semántica confirmada. El cálculo de coste y la
simulación CNMC requieren datos temporales que no deben inferirse en silencio.

## Decisión

- Mantener por separado fecha/hora local y el instante resuelto; los instantes
  se usan con zona horaria explícita.
- Conservar horas ambiguas/no resueltas en la historia local sin asignarles un
  instante por orden de respuesta o por una suposición sobre `00:00`.
- Importar a estadísticas de consumo medido solo lecturas que el proveedor
  etiqueta como reales y que tengan timestamp inequívoco.
- No reemplazar lecturas estimadas, faltantes, inválidas o no disponibles por
  cero. Un cero explícito del proveedor o de un sensor es un dato válido.
- El día se considera completo según el número de intervalos horarios esperado
  en su calendario local, incluidas jornadas de 23/25 horas, y la presencia de
  cada entrada configurada.
- Una simulación que requiere curva completa rechaza faltantes, datos estimados
  y tiempos ambiguos; no los rellena.

## Alternativas consideradas

- Asignar una zona horaria/offset a una hora ambigua según orden de respuesta:
  descartado porque la respuesta no aporta evidencia suficiente.
- Tratar campos opcionales ausentes como cero: descartado porque cambia la
  semántica de consumo, cobertura e impuestos.

## Consecuencias y límites

- La cobertura y el resultado CNMC pueden ser parciales o no estar disponibles
  aunque se conserve una lectura local.
- El significado de `00:00` y las convenciones del proveedor deben validarse
  por distribuidora antes de cambiar esta decisión.
- Las tarifas diarias se distribuyen según las horas reales del día local; el
  resultado sigue sujeto a las reglas de estimación del
  [ADR-ECON-01](ADR-ECON-01-market-tariff-calculation.md).

## Evidencia

- `models.py` conserva `timestamp=None` y estados de calidad explícitos.
- `coordinator.py` filtra estadísticas a datos medidos con timestamp válido.
- Pruebas de dominio e integración cubren horas DST y huecos de cobertura.
