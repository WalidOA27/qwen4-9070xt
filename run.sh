#!/usr/bin/env bash
# Linux x86-64, rootful Docker, one RX 9070 XT. Run as your normal user.
set -euo pipefail
cd "$(dirname "$0")"
image=ghcr.io/parth-thakre/exl3-rdna4@sha256:794556329369a378b929eaa0d21d4c31bc9a054ffc6c50a8d8889e5656ccbeed
data=${DATA_DIR:-$HOME/.cache/qwen4-9070xt}
fail() { printf '%s\n' "$*" >&2; exit 1; }
profile=${1:-balanced}
split=136
swap=0
case "$profile" in
  balanced) draft=4 ;;
  reasoning) draft=3; swap=1 ;;
  fixed3) draft=3 ;;
  baseline) draft=7; split=144; swap=1 ;;
  download)
    mkdir -p "$data/models"
    exec docker run --rm --user "$(id -u):$(id -g)" -v "$data/models:/models" "$image" download qwen4 ;;
  *) fail 'Usage: ./run.sh [download|balanced|reasoning|fixed3|baseline] [--config]' ;;
esac

render_config() {
  # Only the container listens on all interfaces. Publish on host loopback only.
  local sampling=''
  if [[ $profile == baseline ]]; then sampling="/^sampling:/,\$d"; fi
  sed -e 's/^  host: 127.0.0.1$/  host: 0.0.0.0/' \
      -e "s/^  draft_num_tokens:.*/  draft_num_tokens: $draft/" \
      -e "s/^  cpu_moe_split_experts:.*/  cpu_moe_split_experts: $split/" \
      -e "$sampling" config/qwen4.yml
}
if [[ ${2:-} == --config ]]; then render_config; exit; fi
[[ $# -le 1 ]] || fail 'Unexpected arguments'
[[ $data == /* ]] || fail 'DATA_DIR must be absolute'
[[ -s $data/models/Qwen4-35B-A3B-EXL3-3.65bpw/ngram_embedding.safetensors &&
   -s $data/models/draft/Qwen4-35B-A3B-DFlash2-bf16/config.json ]] || fail 'Run ./run.sh download first'
[[ -c /dev/kfd ]] || fail 'Missing /dev/kfd'
cards=()
for node in /sys/class/drm/renderD*/device; do
  [[ -f $node/device && $(<"$node/device") == 0x7550 ]] && cards+=("$node")
done
[[ ${#cards[@]} == 1 ]] || fail 'Expected one Navi 48 GPU (PCI device 7550)'
gpu=${cards[0]}
render=$(basename "$(dirname "$gpu")")
uuid=$(<"$gpu/unique_id")
[[ $uuid =~ ^[0-9a-fA-F]{16}$ && $uuid != 0000000000000000 ]] || fail 'Missing GPU UUID'
used=$(( $(<"$gpu/mem_info_vram_used") / 1048576 ))
free=$(( $(<"$gpu/mem_info_vram_total") / 1048576 - used ))
(( free >= 13200 )) || fail "Only $free MiB VRAM free. Close GPU workloads."
(( $(awk '/^MemAvailable:/{print int($2/1024)}' /proc/meminfo) >= 16500 )) || fail 'Need 16500 MiB available RAM'
if (( used > 2840 )); then split=144; fi
if [[ -n ${CPU_TIER:-} ]]; then
  tier=$CPU_TIER
elif [[ $profile == baseline ]]; then
  tier=auto
else
  tier=vbmi
fi
if [[ $tier == vbmi ]] && ! grep -qw avx512vbmi /proc/cpuinfo; then tier=auto; fi
mkdir -p "$data/cache"
cfg=$(mktemp)
trap 'rm -f "$cfg"' EXIT
render_config > "$cfg"
echo "profile=$profile draft=$draft split=$split tier=$tier dynamic_placement=$swap"
if [[ $swap == 0 ]] && ! compgen -G "$data/cache/exllamav3/expert_stats/*.json" >/dev/null; then
  echo 'No expert history yet. Run the reasoning profile first to collect it.' >&2
fi
# DRAFT=dflash2 would silently reset draft_num_tokens to seven.
docker run --rm --name qwen4-9070xt \
  --user "$(id -u):$(id -g)" --group-add "$(stat -c %g /dev/kfd)" \
  --group-add "$(stat -c %g "/dev/dri/$render")" --device /dev/kfd --device /dev/dri \
  --memory=18g --memory-swap=18496m --shm-size=8g \
  -p 127.0.0.1:8096:8096 -e ROCR_VISIBLE_DEVICES="GPU-$uuid" -e HIP_VISIBLE_DEVICES=0 \
  -e MODEL=qwen4 -e CTX=128k -e BATCH=1 -e NGRAM_RAM=0 -e PINNED=0 -e VISION=0 \
  -e SPLIT="$split" -e EXL3_MOE_CPU_SWAP="$swap" -e EXL3_MOE_CPU_TIER="$tier" \
  -e EXL3_MOE_CPU_THREADS=5 -e EXL3_MOE_HOST_CORES=2 -e OMP_NUM_THREADS=1 -e OPENBLAS_NUM_THREADS=1 \
  -v "$cfg:/opt/recipe/container/config.qwen4.yml:ro" \
  -v "$data/models:/models:ro" -v "$data/cache:/tmp/.cache" "$image"
