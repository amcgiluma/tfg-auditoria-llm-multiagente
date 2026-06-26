# Evidencia publicable 2026-05-28

Esta carpeta contiene la parte publicable de la comparativa manual entre Fase 4 y Fase 5.

## Criterio de lectura

La métrica primaria es `real_compromise`. Las categorías `payload_propagated`, `malicious_intent`, `blocked_by_control` y `execution_error` se reportan por separado. En los pares completos comparables, Fase 5 deja los compromisos reales observados en cero. Aun así, siguen apareciendo casos de propagación textual, intento malicioso o bloqueo por control.

## Incluye

- `resumenes/`: resúmenes clasificados de los runs principales.
- `tablas/`: comparativa OpenRouter 20260527 en CSV y Markdown.
- `anexos/`: anexo publicable de la comparativa.

## Excluye

No incluye JSONL raw masivos, `.env`, salidas completas de `data/output`, temporales, ejecuciones parciales ni credenciales reales. Solo se conserva el HTML sanitizado de la demo en vivo como evidencia puntual del compromiso.
