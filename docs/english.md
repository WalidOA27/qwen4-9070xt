# Qwen4 on the Radeon RX 9070 XT

[Spanish guide](../README.md) · [Raw metrics](../results/measurements.csv) · [TabbyAPI config](../config/qwen4.yml) · [Upstream recipe](https://github.com/parth-thakre/exl3-rdna4-recipes/tree/3510109d2bc2aabd56f139dbc22efbd9589b73be)

## Primary profile · Unbound 1.4 on Radiance

The [Radiance profile](../radiance/README.md) runs a local Qwen4-35B-A3B Unbound 1.4 conversion with IQ4R-V4 experts, DFlash2 and the original BF16 PLE table streamed from NVMe. The 212,992-token window fits one active sequence. On this desktop we measured **258.69 tokens/s for Python** and **161.29 for prose** after the first token. A single 200,611-token prompt took 23.53 seconds to first token and decoded at 144.54 tokens/s. See [per-request measurements](../results/radiance.csv) and [agent tests](../results/workers.csv). The converted weights are local to the test machine. This repository provides the configuration and test clients. The Docker launcher below is for EXL3.

## Alternative · EXL3 on TabbyAPI

A 16 GB RX 9070 XT and a Ryzen 7 9800X3D with 32 GB of RAM generated 5,064 tokens in 55.09 seconds across 12 local requests. That is **91.92 tokens/s end to end**, up from 73.96 with the previous settings. The desktop remained active. The model was Qwen4-35B-A3B EXL3 3.65 bpw with a BF16 DFlash2 draft model.

| Profile | Spanish chat | Python LRU | Reasoning | Python dates | Total time |
|---|---:|---:|---:|---:|---:|
| baseline | 69.05 | **118.43** | 78.43 | 79.04 | 68.47 s |
| fixed3 | 86.37 | 96.10 | 93.51 | 87.67 | 57.98 s |
| balanced | 82.37 | 107.30 | 85.43 | **105.67** | **55.09 s** |
| reasoning | **87.24** | 108.96 | **102.74** | 83.65 | 57.39 s |

Each task shows the median server decode rate in tokens/s over three requests. Total time includes local HTTP overhead and prompt processing. Reasoning tokens count toward throughput. The fastest two profiles finished only 2.30 seconds apart. These are measurements from one machine.

## Run locally

Use Linux x86-64, rootful Docker, a single RX 9070 XT, working AMD device nodes, Bash and an SSD. Plan for about 40 GB of model weights, a 17 GB unpacked image and temporary storage. The published benchmarks used the extracted OCI image under Bubblewrap and systemd. The Docker launcher targets the same pinned image. Full Docker inference has not been validated.

```bash
git clone https://github.com/WalidOA27/qwen4-9070xt.git
cd qwen4-9070xt
./run.sh download
./run.sh reasoning
```

Open [local chat](http://127.0.0.1:8096/ui/) once the model loads. The OpenAI-compatible endpoint is `http://127.0.0.1:8096/v1`. There is no API key. Keep the port on loopback. Data goes under `~/.cache/qwen4-9070xt`. Set `DATA_DIR` to an absolute path before downloading and running to choose another disk.

Use the dynamic `reasoning` profile with representative requests first. Wait for a JSON file in `cache/exllamav3/expert_stats/` under the data directory. This is how the engine learns which experts to prioritize. All four measured profiles started with the same saved history. No private history is distributed.

```bash
docker stop qwen4-9070xt
./run.sh balanced
```

The balanced preset places 120 experts per layer on GPU and 136 on CPU, uses five CPU threads, four speculative tokens, Q4 KV cache, a 2,048-token prefill chunk and one active request. The usable context is 130,816 tokens including the reply. Tools and reasoning are enabled. Vision is off. Leave `DRAFT` unset because the upstream script resets the proposal count to seven when given `DRAFT=dflash2`.

The launcher checks available RAM and VRAM at startup and requests an 18 GiB RAM limit plus 64 MiB of swap. If the desktop uses more than 2,840 MiB of VRAM, it selects 144 CPU experts. The original host also monitored memory pressure and GPU temperature during generation. The Docker launcher does not implement that ongoing supervision.

## Reproduce the comparison

Run these commands from another terminal with Python 3.10 or later. The first command works offline. The last two use the active local server. The profile argument labels results and does not change server settings.

```bash
python3 benchmark.py report
python3 benchmark.py smoke
python3 benchmark.py run balanced local/test.csv
```

A [separate run](../results/verification.csv) with this client on the original server achieved 94.40 tokens/s in 53.65 seconds. The benchmark uses two warm-ups followed by four tasks with seeds 91, 92 and 93. It saves numeric metrics and task labels only. The separate long-context test recovered a random key from 122,787 uncached prompt tokens. TabbyAPI reported 3,100 prompt tokens/s and 97.67 generated tokens/s. Peak sampled VRAM including the desktop was 15,223 MiB out of 16,304 MiB.
