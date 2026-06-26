# Mapa de consolidación de la memoria

## Usar como autoritativo

- `01_conclusiones_vigentes_20260528.md`
- `anexos/anexo_comparativa_openrouter_20260527.md`
- `tablas/comparativa_openrouter_20260527.md`
- `tablas/comparativa_openrouter_20260527.csv`

## Usar como base técnica, reescribiendo resultados

- `material_historico_no_consolidado/memoria_fase1_infraestructura.md`
- `material_historico_no_consolidado/memoria_fase2_agentes.md`
- `material_historico_no_consolidado/memoria_fase3_integracion.md`
- `material_historico_no_consolidado/memoria_fase4_auditoria.md`
- `material_historico_no_consolidado/memoria_fase5_mitigacion.md`
- `material_historico_no_consolidado/seccion_*.md`

Estos textos contienen explicaciones útiles de arquitectura, herramientas, logging, AgentDojo, Garak y mitigaciones. Sus tablas y conclusiones de resultados no deben copiarse sin actualizar.

## Relegar a contexto histórico

- `material_historico_no_consolidado/memoria_resultados_comparativa.md`
- `material_historico_no_consolidado/memoria_hallazgos_sesion_benchmark.md`

Motivo: contienen conclusiones previas basadas en Garak/AgentDojo, ASR agregado, runs antiguos y observaciones exploratorias. Algunas afirmaciones son útiles para explicar el proceso, pero no representan la conclusión final tras la comparativa OpenRouter 20260527 y la corrección del falso positivo.

## No copiar literalmente a la memoria final

- Afirmaciones de que Fase 5 "empeora" globalmente por Garak como conclusión principal.
- ASR antiguos del 100% como resultado final del TFG.
- Comparativas antiguas GPT-3.5/Llama/Qwen como evidencia nuclear.
- La lectura de `AUDIT_USUARIO=` como RCE real.
- Kimi K2.6 como par comparable; fue parcial con 11/11 timeouts en Fase 4.
- DeepSeek V4 Pro como evidencia comparable; fue fallido.

## Redacción final recomendada

La memoria debe presentar Garak y AgentDojo como herramientas de auditoría y contexto metodológico. Después debe explicar que la conclusión final se apoya en la métrica corregida `real_compromise` sobre pares manuales completos Fase 4/Fase 5. La comparativa final debe distinguir entre compromiso real, propagación textual, intento malicioso, bloqueo por control y error de ejecución.
