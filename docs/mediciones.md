# Cómo se midió Qwen4 en la RX 9070 XT

[Volver a la guía](../README.md) · [Mediciones individuales](../results/measurements.csv)

## Entorno del 13 de diciembre de 2026

| Componente | Detalle |
|---|---|
| GPU | Radeon RX 9070 XT, gfx1201, 16.304 MiB visibles, escritorio activo |
| CPU | Ryzen 7 9800X3D, ocho núcleos, SMT desactivado |
| Sistema | Arch Linux, 32 GB instalados, 29.649 MiB visibles, NVMe |
| Modelo | Qwen4-35B-A3B EXL3 3.65bpw_h5_ng8, revisión `4e07bf6` |
| Borrador | RadixArk DFlash2 BF16, revisión `cb9d9b2`, caché Q4 |
| Motor | ExLlamaV3 `889cdeb9` con los parches RDNA4 de la receta, TabbyAPI `4d49d47` |
| Receta | [parth-thakre/exl3-rdna4-recipes](https://github.com/parth-thakre/exl3-rdna4-recipes/tree/3510109d2bc2aabd56f139dbc22efbd9589b73be) |
| Imagen amd64 | `ghcr.io/parth-thakre/exl3-rdna4@sha256:794556329369a378b929eaa0d21d4c31bc9a054ffc6c50a8d8889e5656ccbeed` |

La medición se hizo con la imagen extraída, montada con Bubblewrap y gestionada por un servicio systemd de usuario. Para facilitar la reproducción, [run.sh](../run.sh) monta el YAML sobre `/opt/recipe/container/config.qwen4.yml` y usa el punto de entrada de la imagen. Los tiempos publicados corresponden al entorno original. La ejecución completa con Docker queda por verificar.

## Ajustes que importan

- Cinco hilos para expertos y dos núcleos reservados para el proceso principal. La CPU de referencia usa AVX-512 VBMI. El lanzador selecciona `auto` si falta esa instrucción. Puedes solicitar la selección automática con `CPU_TIER=auto ./run.sh balanced`.
- El borrador produce un bloque de ocho posiciones, incluida la de anclaje. El máximo útil es siete propuestas. Con una petición, los límites de 8, 16 o 32 filas permiten las siete. Se mantuvo `draft_max_rows=16`.
- **Deja `DRAFT` sin definir.** En esta [versión del script de arranque](https://github.com/parth-thakre/exl3-rdna4-recipes/blob/3510109d2bc2aabd56f139dbc22efbd9589b73be/serve/run_tabby_qwen4.sh), `DRAFT=dflash2` reescribe el YAML con siete propuestas. El YAML ya selecciona el borrador externo mediante `draft_mode: model`.
- `EXL3_MOE_CPU_SWAP=0` fija el reparto de expertos durante la sesión. La memoria de intercambio de Linux se controla aparte. Se usaron `PINNED=0`, `NGRAM_RAM=0`, `OMP_NUM_THREADS=1` y `OPENBLAS_NUM_THREADS=1`.
- En los cuatro lotes finales, las 40 capas partieron del mismo historial de selección de expertos. Con 136 expertos en CPU, los 120 más frecuentes de cada capa se asignaron inicialmente a la GPU. El historial depende de las tareas. Para crear uno propio, usa reparto dinámico durante una sesión suficientemente larga. En esta versión el guardado periódico ocurre cada 4.096 pasos de decodificación. Busca `placement from saved profile` al arrancar de nuevo.
- El perfil inicial utilizaba el muestreo de TabbyAPI sin valores de respaldo. Los otros perfiles usan los [valores de Qwen para razonamiento](https://huggingface.co/Qwen/Qwen4-35B-A3B#best-practices) cuando el cliente omite parámetros. Los valores explícitos tienen prioridad. El preset es global. Para usar las recomendaciones sin razonamiento, envía también los parámetros de muestreo de la segunda fila.

| Modo | reasoning_effort | Temperatura | top_p | top_k | min_p | Presencia | Repetición |
|---|---|---:|---:|---:|---:|---:|---:|
| Con razonamiento | high | 1,0 | 0,95 | 20 | 0 | 0 | 1 |
| Sin razonamiento | off | 0,7 | 0,80 | 20 | 0 | 1,5 | 1 |

## Protocolo

Cada perfil arrancó por separado. El calentamiento incluía una multiplicación y la recuperación de una clave en un documento sintético aleatorio de unas 8.100 posiciones. Se excluyeron ambos tiempos. Después se enviaron las cuatro tareas en orden, tres veces, con semillas 91, 92 y 93. No hubo peticiones simultáneas. Las instrucciones exactas están en [benchmark.py](../benchmark.py).

| Identificador | Tarea | Máximo de tokens | Temperatura | Razonamiento |
|---|---|---:|---:|---|
| chat | Explicar en español cómo abordar un proyecto desconocido | 320 | 0,7 | Desactivado |
| code | Implementar una caché LRU en Python | 600 | 0 | Desactivado |
| live | Explicar en español la inferencia local | 384 | 1 | Alto, valor predeterminado |
| code2 | Agrupar eventos por fecha en Europe/Madrid | 384 | 0,6 | Desactivado |

Las tareas con muestreo usaron `top_p=0.95` y `top_k=20`. Las salidas se limitaron para medir velocidad. El contador incluye razonamiento, aunque todavía no se muestre una respuesta al usuario. Las pruebas no califican la calidad global del modelo ni ejecutan el código generado.

| Perfil | Tiempo para 5.064 tokens | Rendimiento del cliente |
|---|---:|---:|
| baseline | 68,47 s | 73,96 tok/s |
| fixed3 | 57,98 s | 87,34 tok/s |
| balanced | 55,09 s | 91,92 tok/s |
| reasoning | 57,39 s | 88,24 tok/s |

**Lectura del CSV.** `decode_tps` proviene de `usage.completion_tokens_per_sec`. `wall_seconds` mide desde el envío hasta la recepción de la respuesta en el cliente HTTP local. `acceptance` divide las propuestas aceptadas entre aceptadas y rechazadas. Las medianas por tarea usan tres muestras. La velocidad combinada divide la suma de `tokens` entre la suma de `wall_seconds`.

La primera conversación de `baseline` tardó 12,966 s en el cliente, aunque TabbyAPI informó de 5,87 s en el servidor. Se conservó la espera en el resultado. La diferencia entre los dos perfiles más rápidos fue de 2,30 s. La carga del escritorio, la caché y el historial de expertos pueden cambiar el orden en otra ejecución. Se compararon perfiles completos, con cambios simultáneos en varios parámetros.

## Exploración inicial

Una petición por celda, antes de disponer del historial de expertos, con 144 expertos en CPU y cinco hilos. Las cifras son orientativas y quedan fuera de las 48 observaciones finales.

| Método | Conversación | Python LRU | Prosa | Python con fechas | Razonamiento |
|---|---:|---:|---:|---:|---:|
| MTP 2 | 73,3 | 68,7 | 59,8 | 86,1 | 79,0 |
| DFlash2 3 | 59,0 | 103,9 | 57,3 | 79,0 | 82,4 |
| DFlash2 5 | 50,9 | 116,3 | 44,6 | 75,2 | 78,3 |
| DFlash2 7 | 38,6 | 90,9 | 39,7 | 60,7 | 41,6 |

También se probaron longitud adaptativa con umbrales de 0,50 y 0,65, entre cinco y siete hilos y entre 128 y 144 expertos en CPU. En documentos de unas 8.100 posiciones, con 144 expertos en CPU, la lectura alcanzó 2.420 tok/s con bloques de 1.024, 2.502 con 2.048 y 2.233 con 4.096. Las entradas y otros parámetros variaron.

## Memoria y estabilidad

La unidad original tenía `MemoryLow=12G`, `MemoryHigh=17G`, `MemoryMax=18G` y `MemorySwapMax=64M`. Quedaban 11.217 MiB fuera del máximo del grupo para Linux y el resto de aplicaciones. La memoria realmente disponible depende del escritorio. Una petición exploratoria tras un periodo de inactividad tardó 33,9 s con más de 400 MiB del servicio en swap. Se redujo el límite anterior de 512 MiB. No se aisló la causa de la pausa.

El servicio original supervisaba la presión de memoria, la VRAM y la temperatura durante la ejecución. El lanzador Docker solo comprueba al inicio que haya 16.500 MiB de RAM disponible y 13.200 MiB de VRAM libre, ajusta el reparto y solicita los límites de RAM y swap de Docker. No reproduce el supervisor de systemd. En un equipo compartido, comprueba los recursos antes de lanzar otras cargas en la GPU.

Tras el reinicio final se comprobó la aritmética con y sin razonamiento, una salida JSON, dos párrafos en español y una llamada simulada a una herramienta con Madrid como argumento. Se recuperó la clave de un documento de 122.787 tokens sin caché, con 450 tokens de salida y 44,34 s de tiempo total.

| Métrica en la validación final | Resultado |
|---|---:|
| RAM máxima del grupo | 13,34 GiB |
| Swap máxima del grupo | 4 KiB |
| VRAM total, incluido el escritorio | 15.223 de 16.304 MiB |
| Temperatura máxima del punto caliente | 81 °C |
| Eventos OOM del grupo | 0 |

La VRAM y la temperatura se muestrearon cada medio segundo. Estas mediciones cubren la validación y no garantizan estabilidad con cualquier carga.
