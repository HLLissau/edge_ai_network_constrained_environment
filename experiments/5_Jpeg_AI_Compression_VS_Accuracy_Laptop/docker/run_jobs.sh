#!/bin/bash
# Batch driver for the JPEG AI reference CLI (CPU only, Simple profile) inside the diveraak/jpeg_ai container.
# Mounts: reference repo at /repo, work directory at /work.
# usage: run_jobs.sh MANIFEST PARALLEL
#   MANIFEST: one job per line, "<name> <input> <target_bpp_x100>"; input /work/in/<input>.png
#   output:   /work/out/<name>.bits, <name>.rec.png (decoder output) and <name>.json (timings)
# Finished jobs (existing .json) are skipped, so an interrupted run can simply be repeated.
source /root/miniconda3/bin/activate jpeg_ai_vm
export CUDA_VISIBLE_DEVICES=-1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
# Loading ~1 GB of weights through the Windows bind mount is very slow; work from a local copy.
mkdir -p /tmp/jai
tar -C /repo --exclude=./.git --exclude=./data --exclude=./results -cf - . | tar -C /tmp/jai -xf -
cd /tmp/jai

run_one() (
    name=$1
    input=$2
    bpp=$3
    out=/work/out/$name
    [ -s "$out.json" ] && return 0
    mkdir -p "$(dirname "$out")"
    # The reference encoder deletes and rewrites this file; never share it between workers.
    scratch=$(mktemp -d /tmp/jai-brm-XXXXXX) || return 1
    trap 'rm -f "$scratch/config.json" "$scratch/betas.txt"; rmdir "$scratch"' EXIT
    printf '{"model":{"bitrate_matcher":{"bitrate_config_path":"%s","bitrate_config_name":"betas.txt"}}}\n' \
        "$scratch" > "$scratch/config.json"
    t0=$(date +%s%N)
    if ! python -m src.reco.coders.encoder "/work/in/$input.png" "$out.bits" --set_target_bpp "$bpp" \
            --cfg cfg/tools_off.json cfg/profiles/simple.json "$scratch/config.json" > "$out.enc.log" 2>&1; then
        echo "FAILED encode $name" >&2
        return 1
    fi
    t1=$(date +%s%N)
    if ! python -m src.reco.coders.decoder "$out.bits" "$out.rec.png" --device cpu > "$out.dec.log" 2>&1; then
        echo "FAILED decode $name" >&2
        return 1
    fi
    t2=$(date +%s%N)
    enc_total=$(grep -m1 '^TOTAL:' "$out.enc.log" | sed 's/^TOTAL: *//')
    dec_total=$(grep -m1 '^TOTAL:' "$out.dec.log" | sed 's/^TOTAL: *//')
    rm -f "$out.enc.log" "$out.dec.log"
    printf '{"encode_total": "%s", "decode_total": "%s", "encode_wall_ms": %d, "decode_wall_ms": %d}\n' \
        "$enc_total" "$dec_total" $(( (t1 - t0) / 1000000 )) $(( (t2 - t1) / 1000000 )) > "$out.json"
)
export -f run_one

xargs -a "$1" -P "${2:-4}" -L1 bash -c 'run_one "$0" "$1" "$2"'
