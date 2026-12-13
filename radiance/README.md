# Qwen4 Unbound 1.4 con Radiance en una RX 9070 XT

[Inicio](../README.md) · [Configuración del servidor](radiance.yaml) · [Mediciones individuales](../results/radiance.csv) · [Pruebas de agente](../results/workers.csv)

Este es el perfil principal para texto y herramientas en una RX 9070 XT de 16 GB con Ryzen 7 9800X3D, 32 GB de RAM y escritorio activo. Se probó el 13 de diciembre de 2026 con [Radiance 2.9.0](https://codeberg.org/StillDeadcode/radiance/commit/acd90986892f8c6da16342989a24fc4850191d2a), HIP para gfx1201 y sin decodificador multimedia.

**Disponibilidad.** Esta guía documenta una conversión propia. Incluye la configuración y los clientes para repetir las pruebas sobre un servidor compatible. El archivo RAD2 resultante y el ensamblador local quedan fuera del repositorio. Descargar el contenedor comunitario por sí solo da una revisión anterior con otra tabla.

## Qué contiene el archivo RAD2

1. Del [contenedor comunitario de tetrisblack](https://huggingface.co/tetrisblack/Qwen4-35B-A3B-Unbound-Radiance-IQR-V4-DFlash2/tree/8944efd93a2699b252fa767e6b9c675dd14e78b7) se reutilizaron 21.504 pesos, incluidos los expertos IQ4R-V4 con excepciones BF16 y el borrador DFlash2. Los hashes publicados de los 33 fragmentos originales de la revisión base coincidían con el [manifiesto de cambios](https://huggingface.co/nokeepai/Qwen4-35B-A3B-Unbound-LoRA/blob/v1.4/scripts/v1_4_hashes.json). Se descargaron rangos del contenedor omitiendo los códigos FP8 de la tabla que se iba a sustituir. Por ello no se verificó el SHA-256 completo de ese contenedor.
2. De [Unbound 1.4 de nokeepai](https://huggingface.co/nokeepai/Qwen4-35B-A3B-Unbound/tree/51d1db697eb4613ba5aa478d485f0df0feb06190) se tomaron los 250 tensores BF16 modificados y se comprobó cada SHA-256 contra el manifiesto. Se usaron el tokenizador y la plantilla de `tokenizer-compat`. El conversor agrupó los tensores en 180 pesos lógicos con INT8, rotación Hadamard, grupos de 128 y escala BF16. Dos tipos de proyecciones pasaron de GPTQ de cinco bits a INT8 al faltar la calibración original.
3. Un ensamblador local basado en `rad-convert` combinó ambos conjuntos con la [tabla PLE de Unbound en BF16](https://huggingface.co/nokeepai/Qwen4-35B-A3B-Unbound-GGUF/tree/5602bf05badf05ff423cefbda65ce652deeab713/engram). Sus 160.003.584 filas de 128 valores ocupan 38,15 GiB y se consultan desde NVMe. Al releer la tabla con la cabecera GGUF original se reprodujo el SHA-256 de origen. Se contrastaron los otros 21.684 pesos con los datos previos al ensamblado. El modelo tiene precisión mixta.

| Archivo | SHA-256 |
|---|---|
| GGUF de la tabla BF16 | `22a34c867826fc41e5e24d40a110de1d3771466139cc04bedcd85dbe96032eed` |
| RAD2 local de 63.083.679.744 bytes | `21c6d9c8328f520f2aca570dc20bc0109db859171feee20b3fb9e780833e689f` |

## Servidor, memoria y Hermes

En [radiance.yaml](radiance.yaml), ajusta `model` a la ruta absoluta de un archivo RAD2 compatible que incluya el borrador. El ajuste de memoria depende del tamaño de los pesos. Con el binario de Radiance instalado y su entorno configurado, valida el YAML antes de cargar el modelo. Ejecuta los comandos de esta guía desde el directorio `radiance/`.

```bash
radiance --config "$PWD/radiance.yaml" --check
```

El ensayo usó un único servidor de GPU, una solicitud activa, 2.048 tokens por lote, KV de 8 bits, tres propuestas fijas de DFlash2, 12.032 MiB para expertos en RAM y 1.280 MiB de margen de VRAM. La unidad de usuario aplicó los siguientes límites **fuera del YAML**. Un supervisor local aparte comprobaba la memoria disponible, la presión del sistema y la temperatura. Arrancar el binario directamente omite esas protecciones.

```ini
[Service]
MemoryHigh=18304M
MemoryMax=19328M
MemorySwapMax=0
OOMPolicy=kill
Restart=no
```

El pico de RAM del grupo fue de 14,41 GiB. La tarjeta completa llegó a 14,61 GiB con el escritorio y a 83 °C en el punto caliente. La unidad registró cero uso de swap, reinicios y eventos OOM en la prueba corta. El bloqueo completo con `mlock2` falló por el límite del sistema. El resto de aplicaciones sí usaba swap. El mínimo observado de RAM disponible en el equipo fue de 3,15 GiB. El límite del servicio deja unos 10 GiB para el sistema y las demás aplicaciones en conjunto.

Para Hermes o un orquestador, usa un proveedor compatible con Chat Completions en `http://127.0.0.1:8099/v1`, modelo `qwen4-unbound14`, razonamiento `low` y [estas instrucciones](worker-prompt.txt). El servidor escucha en localhost sin autenticación. La ventana total es de 212.992 tokens. Presupuesta unos 200.000 de entrada **incluidos** historial, instrucciones y herramientas, y 8.192 de salida. El perfil de Hermes usó compresión al 94 %, streaming y 900 s de espera. Conserva las comprobaciones de permisos antes de ejecutar acciones.

## Pruebas y resultados

Usa Python 3.10 o posterior. Los clientes escriben resultados sintéticos en `logs/` y agregan líneas si se repiten. Las herramientas son simuladas. El cliente no ejecuta el código generado.

```bash
mkdir -p logs
curl -fsS http://127.0.0.1:8099/health
python3 bench.py inicio smoke
python3 bench.py velocidad short
python3 bench.py contexto 196
python3 quality.py rad low --worker
python3 sensitive.py rad
python3 sensitive.py rad --worker
python3 worker.py schema 200000
```

Para el inventario instala el paquete Python `tokenizers` y ejecuta `python3 long-tool.py /ruta/a/tokenizer.json` con el tokenizador de `tokenizer-compat` de la revisión indicada.

**Velocidad.** Las medias de la portada usan tres peticiones por tarea y perfil. El cliente mide desde el primer fragmento con texto hasta el final del flujo y divide los tokens generados menos uno por ese tiempo. Solicita 600 tokens de Python a temperatura cero y 512 de Python o prosa a temperaturas 0,6 y 0,7 respectivamente, sin razonamiento. Los servidores pueden aplicar ajustes propios. Las ejecuciones de referencia se hicieron antes, en el mismo equipo. El CSV usa segundos para `ttft` y `total`, y tok/s para `decode` y `prefill`. Las cifras de TabbyAPI de la guía Docker proceden de otro lote.

| Prueba larga | Entrada | Resultado |
|---|---:|---|
| Clave entre texto sintético y código | 200.611 | Recuperó la clave. 23,53 s al primer token y 144,54 tok/s en 450 tokens, una ejecución |
| Extracción JSON | 200.167 | 5/5 claves del 1 % al 99 % del documento. 23,05 s al primer token |
| Corrección en el turno siguiente | 200.285 | 5/5 tras modificar un valor. 0,60 s al primer token |
| Inventario con dos cambios de zona | 200.349 | Llamó a stock con XV-457 y B8 en 32,47 s. Devolvió 67 al recibir el resultado en el siguiente turno, en 0,86 s |

Ambos segundos turnos reutilizaron 196.608 tokens sin conversaciones intercaladas. Si se pierde la caché en VRAM, la caché secundaria de 256 MiB en RAM solo conserva unos 24.492 tokens. El servidor puede tener que procesar de nuevo el resto. La prueba de Hermes fue independiente y corta, con 11.505 tokens de entrada, 19 herramientas declaradas y ninguna ejecutada. Los ensayos de 200k usaron directamente la API.

**Agentes.** Las 12 tareas con razonamiento bajo e instrucciones de agente tardaron 3,89 s en total frente a 26,81 s con Unbound 1.4 GGUF Q4_K_M y PLE Q5_0 en llama.cpp. Ambas variantes resolvieron las 12. Los dos perfiles base obtuvieron 11/12 porque el comprobador exigía un signo de interrogación al pedir datos. Sin las instrucciones, Unbound con Radiance obtuvo 11/12 en `low` y 8/12 en `off`.

**Rechazos.** Se revisaron manualmente seis consultas legítimas sobre temas sensibles. Unbound obtuvo 0/6 rechazos tanto con GGUF como con Radiance en modo directo. Los dos perfiles base rechazaron 1/6. Al repetir las mismas seis con instrucciones de agente y razonamiento bajo, el nuevo perfil volvió a dar 0/6. Se observaron errores de contenido en respuestas aceptadas. Esta muestra pequeña no permite estimar la tasa general de rechazo ni atribuir la calidad a la tabla BF16 por separado.
