#!/usr/bin/env bash
set -u
R=/home/kimura/work/bench_trace/bench_trace_env_100M/spec2006_work
bash $R/scripts/gap_func.sh gapbfs  bfs  g20.sg   -f g20.sg   -n 100
bash $R/scripts/gap_func.sh gapcc   cc   g20.sg   -f g20.sg   -n 30
bash $R/scripts/gap_func.sh gapbc   bc   g20.sg   -f g20.sg   -n 4
bash $R/scripts/gap_func.sh gapsssp sssp g20w.wsg -f g20w.wsg -n 8
bash $R/scripts/gap_func.sh gappr   pr   g20.sg   -f g20.sg   -n 2
bash $R/scripts/gap_func.sh gaptc   tc   g18.sg   -f g18.sg   -n 1
echo GAP_FUNC_ALL_DONE
