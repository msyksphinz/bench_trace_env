#!/usr/bin/env bash
set -euo pipefail

# Get script directory at the start (before any cd commands)
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [ "$#" -ne 4 ]; then
  echo "Usage: SPEC_ROOT=... SPECINVOKE=... SIMPOINT_DIR=... SIFT_DIR=... SNIPER_ROOT=... PIN_HOME=... SNIPER_SIM_LD_PATH=... QEMU=... QEMU_FLAGS=... QEMU_CPU_OPTIONS=... SNIPER_CONFIG_DIR=... SIMULATION_DIR=... $0 <benchmark> <subcmd> <simpoint> <simpoint_interval>" >&2
  exit 1
fi

benchmark="$1"
subcmd="$2"
simpoint="$3"
SIMPOINT_INTERVAL="$4"

: "${SPEC_ROOT:?SPEC_ROOT is required}"
: "${SPECINVOKE:?SPECINVOKE is required}"
: "${SIMPOINT_DIR:?SIMPOINT_DIR is required}"
: "${SIFT_DIR:?SIFT_DIR is required}"
: "${SNIPER_ROOT:?SNIPER_ROOT is required}"
: "${PIN_HOME:?PIN_HOME is required}"
: "${SNIPER_SIM_LD_PATH:?SNIPER_SIM_LD_PATH is required}"
: "${QEMU:?QEMU is required}"
: "${QEMU_FLAGS:?QEMU_FLAGS is required}"
: "${QEMU_CPU_OPTIONS:?QEMU_CPU_OPTIONS is required}"
: "${SNIPER_CONFIG_DIR:?SNIPER_CONFIG_DIR is required}"
: "${SIMULATION_DIR:?SIMULATION_DIR is required}"
: "${SIMPOINT_INTERVAL:?SIMPOINT_INTERVAL is required}"

run_dir="${SPEC_ROOT}/benchspec/CPU2006/${benchmark}/run/run_base_ref_gcc.0000"
simpoint_output_dir="${SIMPOINT_DIR}/${benchmark}"
sift_output_dir="${SIFT_DIR}/${benchmark}"

echo "=== Generating SIFT and running Sniper for ${benchmark} subcmd=${subcmd} simpoint=${simpoint} ==="

if [ ! -d "${simpoint_output_dir}" ]; then
  echo "Error: SimPoint directory ${simpoint_output_dir} not found. Please run 'make run_simpoint_${benchmark}' first."
  exit 1
fi

# Get subcommand (use awk instead of sed to avoid sed misparsing when subcmd or subcmds contain 's' or slashes)
subcmds="$(cd "${run_dir}" && "${SPECINVOKE}" -n 2>&1 | grep -v "^#" | grep -v "^timer" | grep -v "^$")"
cmd_raw=$(printf '%s\n' "${subcmds}" | awk -v n="${subcmd}" 'NR==n{r=$0} END{print r}')
if [ -z "${cmd_raw}" ]; then
  echo "Error: Subcommand ${subcmd} not found for ${benchmark}"
  exit 1
fi

# Find SimPoint files
simpoint_file="${simpoint_output_dir}/bbv_${subcmd}.out.*.simpoints"
weights_file="${simpoint_output_dir}/bbv_${subcmd}.out.*.weights"
simpoint_files=$(ls $simpoint_file 2>/dev/null | awk 'NR==1{r=$0} END{print r}')
weights_files=$(ls $weights_file 2>/dev/null | awk 'NR==1{r=$0} END{print r}')

if [ -z "$simpoint_files" ] || [ -z "$weights_files" ]; then
  echo "Error: SimPoint files not found for subcmd ${subcmd}"
  exit 1
fi

# Find weight for this simpoint
# SimPoints file format: <simpoint_index> <cluster_id>
# Weights file format: <weight> <cluster_id>
# We need to find the cluster_id for this simpoint_index, then get the weight
cluster_id=$(awk -v sp="$simpoint" '$1 == sp {print $2; exit}' "$simpoint_files")
if [ -z "$cluster_id" ]; then
  echo "Error: SimPoint ${simpoint} not found in ${simpoint_files}"
  exit 1
fi
weight=$(awk -v cid="$cluster_id" '$2 == cid {print $1; exit}' "$weights_files")
if [ -z "$weight" ]; then
  echo "Error: Weight not found for cluster_id ${cluster_id} in ${weights_files}"
  exit 1
fi

echo "Found SimPoint ${simpoint} with weight ${weight}"

# Prepare directories
mkdir -p "${sift_output_dir}"
sift_dir_abs="$(cd "${sift_output_dir}" && pwd)"
sift_subcmd_dir="${sift_dir_abs}/subcmd_${subcmd}"
mkdir -p "$sift_subcmd_dir"

# Create parent directory structure
run_base_dir="${sift_subcmd_dir}/run_base_ref_gcc.0000"
if [ ! -d "$run_base_dir" ]; then
  cp -r "$run_dir" "$run_base_dir" 2>/dev/null || true
fi

# Clean command
# Remove redirects and clean up command line
# Use awk for safer string processing
cmd_clean=$(printf "%s\n" "$cmd_raw" | awk '{
  # Remove output redirect patterns: " [0-9]*>>* *[^ ]*"
  gsub(/ [0-9]*>>* *[^ ]*/, "")
  print
}')
# Extract stdin redirect " < path" so we can apply it explicitly (avoids guest seeing empty stdin)
stdin_redirect=
cmd_no_stdin=$(echo "$cmd_clean" | awk '{
  if (match($0, / [<] [^ ]+/)) {
    print substr($0, 1, RSTART-1) substr($0, RSTART+RLENGTH)
  } else {
    print
  }
}')
if echo "$cmd_clean" | grep -qE ' [<] [^ ]+'; then
  stdin_redirect=$(echo "$cmd_clean" | awk 'match($0, / [<] [^ ]+/) { print substr($0, RSTART+3, RLENGTH-3); exit }')
  cmd_clean="$cmd_no_stdin"
fi
# Pass to QEMU: guest binary + args. specinvoke emits "qemu-riscv64 <qemu-flags>
# <guest> <args>". Match the launcher by basename (QEMU may be an absolute path
# while specinvoke records the bare "qemu-riscv64"); otherwise the launcher token
# leaks in as the guest program and qemu exits 1. Then strip every "-L <path>"
# (recorded sysroot may not exist here; our own QEMU_FLAGS supplies the correct one).
first_word=$(printf '%s\n' "$cmd_clean" | awk '{print $1; exit}')
if [ "$(basename "$first_word")" = "$(basename "$QEMU")" ]; then
  cmd_body=$(echo "$cmd_clean" | awk '{$1=""; sub(/^[ \t]+/, ""); print}')
else
  cmd_body="$cmd_clean"
fi
cmd_for_qemu=$(echo "$cmd_body" | awk '{gsub(/-L +[^ ]+ */, ""); print}')

# Set up environment
sniper_vm_ld_path="$SNIPER_SIM_LD_PATH"
original_ld_path="$LD_LIBRARY_PATH"
sniper_script_ld_path="$original_ld_path"

# Calculate fast_forward_target
interval="$SIMPOINT_INTERVAL"
fast_forward_target=$((simpoint * interval))
detailed_target="${interval}"
echo "[${benchmark} SIFT subcmd=${subcmd} simpoint=${simpoint}] SIMPOINT_INTERVAL=${interval}, fast_forward_target=${fast_forward_target}, detailed_target=${detailed_target}"

# Create execution directory
simpoint_run_dir="${sift_subcmd_dir}/run_dir_simpoint_${simpoint}"
mkdir -p "$simpoint_run_dir"

# Copy RUN_DIR contents if needed
if [ ! -f "${simpoint_run_dir}/.copied" ]; then
  if [ -d "${run_dir}" ]; then
    if [ "$(ls -A "${run_dir}" 2>/dev/null)" ]; then
      cp -r "${run_dir}"/* "${simpoint_run_dir}/" 2>&1 || {
        echo "Warning: Failed to copy some files from ${run_dir} to ${simpoint_run_dir}" >&2;
      };
    fi;
    touch "${simpoint_run_dir}/.copied";
  else
    echo "Error: RUN_DIR ${run_dir} does not exist" >&2;
    exit 1;
  fi;
fi;

# Generate SIFT
output_base="${sift_subcmd_dir}/simpoint_${simpoint}"
response_file="${output_base}_response.app0.th0.sift"
mkdir -p "$(dirname "$response_file")"
touch "$response_file"

echo "[${benchmark} SIFT subcmd=${subcmd} simpoint=${simpoint}] Generating SIFT..."

# Run QEMU; when cmd has stdin redirect, apply it explicitly (0< file) so guest never sees empty stdin (e.g. 445.gobmk)
if [ -n "$stdin_redirect" ]; then
  if [ ! -r "${simpoint_run_dir}/${stdin_redirect}" ]; then
    echo "Error: stdin file not found or not readable: ${simpoint_run_dir}/${stdin_redirect}" >&2
    exit 1
  fi
  ( cd "${simpoint_run_dir}" && \
    SNIPER_ROOT="${SNIPER_ROOT}" GRAPHITE_ROOT="${SNIPER_ROOT}" PIN_HOME="${PIN_HOME}" \
    PIN_LD_RESTORE_REQUIRED=1 PIN_VM_LD_LIBRARY_PATH="${sniper_vm_ld_path}" \
    PIN_APP_LD_LIBRARY_PATH="${original_ld_path}" SNIPER_SCRIPT_LD_LIBRARY_PATH="${sniper_script_ld_path}" \
    LD_LIBRARY_PATH="${sniper_vm_ld_path}" LD_PRELOAD= QEMU_CPU="${QEMU_CPU_OPTIONS}" \
    "${QEMU}" ${QEMU_FLAGS} -plugin "${QEMU_FRONTEND_PLUGIN}",verbose=on,response_files=off,fast_forward_target=${fast_forward_target},detailed_target=${detailed_target},output_file="${output_base}" ${cmd_for_qemu} \
    0< "${stdin_redirect}" ) > "${output_base}.log" 2>&1
else
  ( cd "${simpoint_run_dir}" && \
    SNIPER_ROOT="${SNIPER_ROOT}" GRAPHITE_ROOT="${SNIPER_ROOT}" PIN_HOME="${PIN_HOME}" \
    PIN_LD_RESTORE_REQUIRED=1 PIN_VM_LD_LIBRARY_PATH="${sniper_vm_ld_path}" \
    PIN_APP_LD_LIBRARY_PATH="${original_ld_path}" SNIPER_SCRIPT_LD_LIBRARY_PATH="${sniper_script_ld_path}" \
    LD_LIBRARY_PATH="${sniper_vm_ld_path}" LD_PRELOAD= QEMU_CPU="${QEMU_CPU_OPTIONS}" \
    "${QEMU}" ${QEMU_FLAGS} -plugin "${QEMU_FRONTEND_PLUGIN}",verbose=on,response_files=off,fast_forward_target=${fast_forward_target},detailed_target=${detailed_target},output_file="${output_base}" ${cmd_for_qemu} \
  ) > "${output_base}.log" 2>&1
fi

if [ ! -f "${output_base}.sift" ]; then
  # For bounded-workload benchmarks (e.g. 445.gobmk), the program may exit at EOF
  # before reaching the SimPoint; treat as skip rather than failure if log suggests normal exit.
  if [ -f "${output_base}.log" ] && ! grep -qEi 'error|segfault|killed|fault|abort|failed' "${output_base}.log" 2>/dev/null; then
    echo "[${benchmark} Skip subcmd=${subcmd} simpoint=${simpoint}] Run ended before reaching SimPoint (bounded workload, no .sift produced)."
    exit 0
  fi
  echo "Error: SIFT file generation failed. Check log: ${output_base}.log"
  exit 1
fi

echo "[${benchmark} SIFT subcmd=${subcmd} simpoint=${simpoint}] SIFT generation completed"

# Run Sniper
sift_file="${output_base}.sift"
simulation_output_dir="${SIMULATION_DIR}/${benchmark}"
sniper_subcmd_dir="${simulation_output_dir}/subcmd_${subcmd}"
mkdir -p "${sniper_subcmd_dir}"

sift_basename="simpoint_${simpoint}"
output_subdir="${sniper_subcmd_dir}/${sift_basename}"

echo "[${benchmark} Sniper subcmd=${subcmd} simpoint=${simpoint}] Running simulation..."

# Calculate roi-icount parameters (no warmup, all detailed)
WARMUP_LENGTH=0
DETAILED_LENGTH=${SIMPOINT_INTERVAL}
ROI_ICOUNT_PARAMS="0:${WARMUP_LENGTH}:${DETAILED_LENGTH}"

# Create output directory
mkdir -p "${output_subdir}"

# Run Sniper
# Ensure output_subdir is absolute path
mkdir -p "${output_subdir}"
output_subdir_abs="$(cd "${output_subdir}" && pwd)"
cd "${output_subdir_abs}"
RUN_SNIPER="${SNIPER_ROOT}/run-sniper"
CONFIG_BASE="${SNIPER_CONFIG_DIR}/riscv.cfg"
SPEC_OVERRIDE_CFG="${SCRIPT_DIR}/../sniper_configs/spec.cfg"
LOG_FILE="${output_subdir_abs}/sniper.log"

"${RUN_SNIPER}" \
  -v \
  -c "${CONFIG_BASE}" \
  -c "${SPEC_OVERRIDE_CFG}" \
  --roi-script \
  --no-cache-warming \
  -s "roi-icount:${ROI_ICOUNT_PARAMS}" \
  -c "general/magic=false" \
  -c "general/app=${benchmark}" \
  -c "perf_model/core/rob_timer/vec_physical_registers=40" \
  -c "perf_model/core/rob_timer/vec_reserve_policy=alloc_none" \
  -c "perf_model/dram/latency=200" \
  -c "perf_model/l1_dcache/outstanding_misses=48" \
  -c "perf_model/l2_cache/outstanding_misses=9" \
  --traces="${sift_file}" \
  > "${LOG_FILE}" 2>&1

if [ ! -f "${output_subdir_abs}/sim.out" ]; then
  echo "Error: Sniper simulation failed. Check log: ${LOG_FILE}"
  exit 1
fi

echo "[${benchmark} Sniper subcmd=${subcmd} simpoint=${simpoint}] Simulation completed"

# Convert SQLite to JSON/YAML if needed
# Note: convert_sniper_sqlite.py writes the output file itself; do NOT redirect
# stdout to the same file, as it would overwrite the JSON with the progress log.
if [ -f "${output_subdir_abs}/sim.stats.sqlite3" ]; then
  SQLITE_OUTPUT_FORMAT="${SQLITE_OUTPUT_FORMAT:-json}"
  "${SCRIPT_DIR}/convert_sniper_sqlite.py" \
    "${output_subdir_abs}/sim.stats.sqlite3" \
    --format "${SQLITE_OUTPUT_FORMAT}" \
    --output "${output_subdir_abs}/sim.stats.${SQLITE_OUTPUT_FORMAT}" 2>&1 || {
    echo "Warning: Failed to convert SQLite to ${SQLITE_OUTPUT_FORMAT}" >&2;
  }
fi

# Keep SIFT files and run_dir (no cleanup)
echo "[${benchmark} Completed subcmd=${subcmd} simpoint=${simpoint}] All done (SIFT kept: ${output_base}.sift)"
