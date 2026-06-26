# Informe de compilacion LaTeX

Fecha: 2026-06-16

## Estado

- Comando principal: `latexmk -lualatex -interaction=nonstopmode main.tex`
- Bibliografia: `biber main`
- Nomenclatura: `makeindex main.nlo -s nomencl.ist -o main.nls`
- Resultado: compilacion correcta.
- PDF generado: `main.pdf`
- Paginas: 100

## Cambios verificados

- El manual de instrucciones se ha actualizado para usar proveedores cloud documentados en la entrega final.
- Las guias de ejecucion se han alineado con OpenRouter/Hugging Face y con la evidencia consolidada.
- El documento usa `a4paper`, `12pt`, margenes de 2,5 cm, interlineado 1,5 y numeracion centrada en el pie.
- La clase se compila con `oneside,openany` y `\cleardoublepage` se trata como `\clearpage`, para eliminar paginas en blanco intermedias.

## Observaciones

- La compilacion muestra avisos tipograficos `Underfull`, habituales en tablas y bloques con texto monoespaciado; no bloquean la generacion del PDF.
- No se han observado errores de compilacion, citas indefinidas ni referencias indefinidas en la pasada final.
