#!/usr/bin/env python3
"""
Export figures equivalent to spec2006_work/notebooks/dashboard.py outputs.

- Always exports Plotly figures as HTML.
- Exports Plotly figures as PNG if kaleido is available.
- Exports Matplotlib figures as PNG.

Usage:
  python3 spec2006_work/scripts/export_dashboard_figures.py \
    --results spec2006_work/sniper_results \
    --out blog_assets/spec2006_dashboard \
    --target-bench 429.mcf
"""

from __future__ import annotations

import argparse
import configparser
import os
from pathlib import Path

import numpy as np
import pandas as pd

import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

# Kaleido v1+ needs Chrome. If the user installed it into the workspace,
# teach choreographer where it is by setting BROWSER_PATH early (before plotly import).
if "BROWSER_PATH" not in os.environ:
    for _chrome in [
        Path("blog_assets/kaleido_chrome/chrome-linux64/chrome"),
        Path("blog_assets/plotly_chrome/chrome-linux64/chrome"),
    ]:
        if _chrome.exists():
            os.environ["BROWSER_PATH"] = str(_chrome.resolve())
            break

import plotly.express as px
import plotly.graph_objects as go
from plotly.subplots import make_subplots


METRICS = [
    "ipc", "idle_pct",
    "branch_mispredict_pct", "branch_mpki",
    "dtlb_miss_pct", "dtlb_mpki",
    "l2tlb_miss_pct", "l2tlb_mpki",
    "l1i_miss_pct", "l1i_mpki",
    "l1d_miss_pct", "l1d_mpki",
    "l2_miss_pct",  "l2_mpki",
    "dram_mpki", "dram_latency_ns", "dram_bw_pct",
]

BOTTLENECK_ORDER = [
    "DRAM-bound",
    "LLC+DRAM",
    "LLC-bound",
    "TLB-bound",
    "Branch-bound",
    "Compute-bound",
]
BOTTLENECK_COLORS = {
    "DRAM-bound":   "#d62728",
    "LLC+DRAM":     "#ff7f0e",
    "LLC-bound":    "#e377c2",
    "TLB-bound":    "#9467bd",
    "Branch-bound": "#bcbd22",
    "Compute-bound":"#2ca02c",
}


def _find_any_simcfg(results_dir: Path) -> Path | None:
    for p in sorted(results_dir.rglob("sim.cfg")):
        return p
    return None


def parse_simcfg(cfg_path: Path) -> dict:
    cp = configparser.RawConfigParser()
    cp.read_string("[DEFAULT]\n" + cfg_path.read_text(errors="replace"))

    def get(section: str, key: str, fallback=None):
        try:
            val = cp.get(section, key, fallback=fallback)
            return val.strip('"') if isinstance(val, str) else val
        except (configparser.NoSectionError, configparser.NoOptionError):
            return fallback

    cfg = {}
    cfg["arch"]               = get("general",                     "arch",              "?")
    cfg["frequency_ghz"]      = get("perf_model/core",             "frequency",         "?")
    cfg["core_model"]         = get("perf_model/core",             "type",              "?")
    cfg["total_cores"]        = get("general",                     "total_cores",       "?")
    cfg["in_order"]           = get("perf_model/core/rob_timer",   "in_order",          "?")
    cfg["rob_size"]           = get("perf_model/core/rob_timer",   "window_size",
                                get("perf_model/core/interval_timer", "window_size",    "?"))
    cfg["rs_entries"]         = get("perf_model/core/rob_timer",   "rs_entries",        "?")
    cfg["commit_width"]       = get("perf_model/core/rob_timer",   "commit_width",      "?")
    cfg["outstanding_loads"]  = get("perf_model/core/rob_timer",   "outstanding_loads", "?")
    cfg["outstanding_stores"] = get("perf_model/core/rob_timer",   "outstanding_stores","?")
    cfg["branch_pred_type"]         = get("perf_model/branch_predictor", "type",              "?")
    cfg["branch_pred_size"]         = get("perf_model/branch_predictor", "size",              "?")
    cfg["branch_mispredict_penalty"]= get("perf_model/branch_predictor", "mispredict_penalty","?")
    cfg["l1i_size_kb"]      = get("perf_model/l1_icache", "cache_size",       "?")
    cfg["l1i_assoc"]        = get("perf_model/l1_icache", "associativity",    "?")
    cfg["l1i_block_b"]      = get("perf_model/l1_icache", "cache_block_size", "?")
    cfg["l1i_latency_cy"]   = get("perf_model/l1_icache", "data_access_time", "?")
    cfg["l1i_prefetcher"]   = get("perf_model/l1_icache", "prefetcher",       "?")
    cfg["l1d_size_kb"]      = get("perf_model/l1_dcache", "cache_size",       "?")
    cfg["l1d_assoc"]        = get("perf_model/l1_dcache", "associativity",    "?")
    cfg["l1d_block_b"]      = get("perf_model/l1_dcache", "cache_block_size", "?")
    cfg["l1d_latency_cy"]   = get("perf_model/l1_dcache", "data_access_time", "?")
    cfg["l1d_prefetcher"]   = get("perf_model/l1_dcache", "prefetcher",       "?")
    cfg["l2_size_kb"]          = get("perf_model/l2_cache", "cache_size",       "?")
    cfg["l2_assoc"]            = get("perf_model/l2_cache", "associativity",    "?")
    cfg["l2_block_b"]          = get("perf_model/l2_cache", "cache_block_size", "?")
    cfg["l2_tag_latency_cy"]   = get("perf_model/l2_cache", "tags_access_time", "?")
    cfg["l2_data_latency_cy"]  = get("perf_model/l2_cache", "data_access_time", "?")
    cfg["l2_prefetcher"]       = get("perf_model/l2_cache", "prefetcher",       "?")
    cfg["cache_levels"]        = get("perf_model/cache",    "levels",           "?")
    cfg["dtlb_entries"]     = get("perf_model/dtlb", "size",          "?")
    cfg["dtlb_assoc"]       = get("perf_model/dtlb", "associativity", "?")
    cfg["itlb_entries"]     = get("perf_model/itlb", "size",          "?")
    cfg["itlb_assoc"]       = get("perf_model/itlb", "associativity", "?")
    cfg["stlb_entries"]     = get("perf_model/stlb", "size",          "?")
    cfg["stlb_assoc"]       = get("perf_model/stlb", "associativity", "?")
    cfg["tlb_penalty_cy"]   = get("perf_model/tlb",  "penalty",       "?")
    cfg["dram_type"]            = get("perf_model/dram", "type",                    "?")
    cfg["dram_latency_ns"]      = get("perf_model/dram", "latency",                 "?")
    cfg["dram_bw_gbs"]          = get("perf_model/dram", "per_controller_bandwidth","?")
    cfg["dram_dimms_per_ctrl"]  = get("perf_model/dram", "dimms_per_controller",    "?")
    cfg["dram_chips_per_dimm"]  = get("perf_model/dram", "chips_per_dimm",          "?")
    return cfg


def parse_simout(path: Path) -> dict:
    lines = path.read_text(errors="replace").splitlines()
    result = {}
    section = sub_section = None

    for line in lines:
        s = line.strip()
        if   s.startswith("Branch predictor"): section, sub_section = "branch", None
        elif s.startswith("TLB Summary"):      section, sub_section = "tlb",    None
        elif s.startswith("I-TLB"):            sub_section = "itlb"
        elif s.startswith("D-TLB"):            sub_section = "dtlb"
        elif s.startswith("L2 TLB"):           sub_section = "l2tlb"
        elif s.startswith("Cache Summary"):    section, sub_section = "cache",  None
        elif s.startswith("Cache L1-I"):       sub_section = "l1i"
        elif s.startswith("Cache L1-D"):       sub_section = "l1d"
        elif s.startswith("Cache L2"):         sub_section = "l2"
        elif s.startswith("DRAM summary"):     section, sub_section = "dram",   None

        if "|" not in line:
            continue
        kp = line.split("|")[0].strip()
        vp = line.split("|", 1)[1].strip().rstrip("%")
        try:
            v = float(vp)
        except (ValueError, TypeError):
            continue

        if   "Instructions" in kp and section is None:  result["instructions"] = v
        elif "Cycles"       in kp and section is None:  result["cycles"]       = v
        elif kp == "IPC"        and section is None:    result["ipc"]          = v
        elif "Idle time (%)" in kp:                     result["idle_pct"]     = v
        elif section == "branch":
            if   "misprediction rate" in kp: result["branch_mispredict_pct"] = v
            elif kp == "mpki":               result["branch_mpki"]           = v
        elif section == "tlb":
            if sub_section == "dtlb":
                if   "miss rate" in kp: result["dtlb_miss_pct"] = v
                elif kp == "mpki":      result["dtlb_mpki"]     = v
            elif sub_section == "l2tlb":
                if   "miss rate" in kp: result["l2tlb_miss_pct"] = v
                elif kp == "mpki":      result["l2tlb_mpki"]     = v
        elif section == "cache":
            if sub_section == "l1i":
                if   "miss rate" in kp: result["l1i_miss_pct"] = v
                elif kp == "mpki":      result["l1i_mpki"]     = v
            elif sub_section == "l1d":
                if   "miss rate" in kp: result["l1d_miss_pct"] = v
                elif kp == "mpki":      result["l1d_mpki"]     = v
            elif sub_section == "l2":
                if   "miss rate" in kp: result["l2_miss_pct"] = v
                elif kp == "mpki":      result["l2_mpki"]     = v
        elif section == "dram":
            if   "num dram accesses"           in kp: result["dram_accesses"]   = v
            elif "average dram access latency" in kp: result["dram_latency_ns"] = v
            elif "average dram bandwidth"      in kp: result["dram_bw_pct"]     = v

    if result.get("instructions") and result.get("dram_accesses"):
        result["dram_mpki"] = result["dram_accesses"] / (result["instructions"] / 1000)
    return result


def load_weights(csv_path: Path, subcmd_id: int) -> dict[int, float]:
    weights: dict[int, float] = {}
    for line in csv_path.read_text().splitlines():
        if not line or line.startswith("#"):
            continue
        parts = line.split(",")
        if len(parts) < 3:
            continue
        try:
            if int(parts[0]) == subcmd_id:
                weights[int(parts[1])] = float(parts[2])
        except ValueError:
            pass
    return weights


def classify(row: pd.Series) -> str:
    d  = row["dram_mpki"]
    bw = row["dram_bw_pct"]
    l2 = row["l2_mpki"]
    dt = row["dtlb_mpki"]
    lt = row["l2tlb_mpki"]
    br = row["branch_mpki"]
    if d > 50 or bw > 50:   return "DRAM-bound"
    if l2 > 15 and d > 15:  return "LLC+DRAM"
    if l2 > 5  and d > 5:   return "LLC-bound"
    if dt > 50 or lt > 20:  return "TLB-bound"
    if br > 10:             return "Branch-bound"
    return "Compute-bound"


def collect(results_dir: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    rows = []
    simpt_rows = []
    for bench_dir in sorted(results_dir.iterdir()):
        if not bench_dir.is_dir():
            continue
        bench = bench_dir.name
        csv_path = bench_dir / "ipc_estimation.csv"
        if not csv_path.exists():
            continue

        weighted = {m: 0.0 for m in METRICS}
        total_w = 0.0

        for subcmd_dir in sorted(bench_dir.glob("subcmd_*")):
            scid = int(subcmd_dir.name.replace("subcmd_", ""))
            weights = load_weights(csv_path, scid)

            for sp_dir in sorted(subcmd_dir.glob("simpoint_*")):
                sp_id = int(sp_dir.name.replace("simpoint_", ""))
                w = weights.get(sp_id, 0.0)
                simout = sp_dir / "sim.out"
                if w == 0 or not simout.exists():
                    continue
                stats = parse_simout(simout)
                for m in METRICS:
                    if stats.get(m) is not None:
                        weighted[m] += stats[m] * w
                total_w += w
                simpt_rows.append({
                    "benchmark": bench, "subcmd": scid,
                    "simpoint": sp_id, "weight": w, **stats,
                })

        if total_w > 0:
            rows.append({
                "benchmark": bench,
                "total_weight": total_w,
                **{m: weighted[m] / total_w for m in METRICS},
            })

    df = pd.DataFrame(rows).set_index("benchmark")
    df_sp = pd.DataFrame(simpt_rows)
    df["bottleneck"] = df.apply(classify, axis=1)
    return df, df_sp


def _maybe_write_plotly_png(fig: go.Figure, out_png: Path) -> bool:
    try:
        fig.write_image(out_png)
        return True
    except Exception as e:
        # Keep HTML outputs usable even if static export is not configured.
        print(f"[WARN] plotly PNG export failed: {out_png.name}: {type(e).__name__}: {e}")
        return False


def export_all(results_dir: Path, out_dir: Path, target_bench: str) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)

    df, df_sp = collect(results_dir)

    # ---- 1b block diagram (matplotlib) ----
    cfg_path = _find_any_simcfg(results_dir)
    if cfg_path is not None:
        hw_cfg = parse_simcfg(cfg_path)
        f = hw_cfg

        plt.rcParams.update({"figure.dpi": 130, "font.family": "sans-serif"})
        fig, ax = plt.subplots(figsize=(11, 8))
        ax.set_xlim(0, 11); ax.set_ylim(0, 10)
        ax.axis("off")
        ax.set_title("Simulated Processor Architecture (extracted from sim.cfg)",
                     fontsize=13, fontweight="bold", pad=12)

        def draw_box(x, y, w, h, title, lines, bg, ec="#555"):
            patch = FancyBboxPatch((x, y), w, h,
                                   boxstyle="round,pad=0.12", linewidth=1.5,
                                   edgecolor=ec, facecolor=bg, zorder=2)
            ax.add_patch(patch)
            ax.text(x + w/2, y + h - 0.22, title,
                    ha="center", va="top", fontsize=8.5, fontweight="bold", zorder=3)
            for i, line in enumerate(lines):
                ax.text(x + w/2, y + h - 0.55 - i * 0.30,
                        line, ha="center", va="top", fontsize=7.2, zorder=3)

        draw_box(0.4, 6.8, 4.5, 2.9, "Processor Core",
                 [f"ISA: {str(f['arch']).upper()}  |  {f['frequency_ghz']} GHz  |  In-order: {f['in_order']}",
                  f"Core model: {str(f['core_model']).upper()}  |  Cores: {f['total_cores']}",
                  f"ROB: {f['rob_size']} entries   RS: {f['rs_entries']} entries",
                  f"Commit width: {f['commit_width']}   Ld: {f['outstanding_loads']}   St: {f['outstanding_stores']}"],
                 "#dce9f5")
        draw_box(5.3, 7.5, 4.8, 1.9, "Branch Predictor",
                 [f"Type: {f['branch_pred_type']}   Entries: {f['branch_pred_size']}",
                  f"Mispredict penalty: {f['branch_mispredict_penalty']} cycles"],
                 "#fef3cc")
        draw_box(0.4, 4.4, 2.1, 2.1, "L1-I Cache",
                 [f"{f['l1i_size_kb']} KB  {f['l1i_assoc']}-way",
                  f"Block: {f['l1i_block_b']} B",
                  f"Latency: {f['l1i_latency_cy']} cy",
                  f"Prefetch: {f['l1i_prefetcher']}"],
                 "#f5dce9")
        draw_box(2.8, 4.4, 2.1, 2.1, "L1-D Cache",
                 [f"{f['l1d_size_kb']} KB  {f['l1d_assoc']}-way",
                  f"Block: {f['l1d_block_b']} B",
                  f"Latency: {f['l1d_latency_cy']} cy",
                  f"Prefetch: {f['l1d_prefetcher']}"],
                 "#f5dce9")
        draw_box(5.3, 4.4, 4.8, 2.1, "TLB",
                 [f"D-TLB: {f['dtlb_entries']} entries  {f['dtlb_assoc']}-way",
                  f"I-TLB: {f['itlb_entries']} entries  {f['itlb_assoc']}-way",
                  f"S-TLB: {f['stlb_entries']} entries  {f['stlb_assoc']}-way",
                  f"Page walk penalty: {f['tlb_penalty_cy']} cycles"],
                 "#fce8d5")
        draw_box(0.4, 2.2, 9.7, 1.9, "L2 Cache (LLC)",
                 [f"{f['l2_size_kb']} KB  {f['l2_assoc']}-way  Block: {f['l2_block_b']} B  "
                  f"Tag: {f['l2_tag_latency_cy']} cy  Data: {f['l2_data_latency_cy']} cy  "
                  f"Prefetch: {f['l2_prefetcher']}"],
                 "#ecdcf5")
        draw_box(0.4, 0.3, 9.7, 1.65, "DRAM",
                 [f"Model: {f['dram_type']}   Latency: {f['dram_latency_ns']} ns   "
                  f"BW: {f['dram_bw_gbs']} GB/s / controller",
                  f"DIMMs/ctrl: {f['dram_dimms_per_ctrl']}   Chips/DIMM: {f['dram_chips_per_dimm']}"],
                 "#f5d5d5")

        ap = dict(arrowstyle="<->", color="#777", lw=1.3)
        ax.annotate("", xy=(1.5, 6.8), xytext=(1.5, 6.5), arrowprops=ap)
        ax.annotate("", xy=(3.85, 6.8), xytext=(3.85, 6.5), arrowprops=ap)
        ax.annotate("", xy=(1.5, 4.4), xytext=(1.5, 4.1), arrowprops=ap)
        ax.annotate("", xy=(3.85, 4.4), xytext=(3.85, 4.1), arrowprops=ap)
        ax.annotate("", xy=(5.25, 2.2), xytext=(5.25, 1.95), arrowprops=ap)
        plt.tight_layout()
        fig.savefig(out_dir / "01_arch_block_diagram.png")
        plt.close(fig)

    # ---- 3 IPC overview (plotly) ----
    sorted_df = df.sort_values("ipc", ascending=True).reset_index()
    fig = go.Figure()
    for cat in BOTTLENECK_ORDER:
        sub = sorted_df[sorted_df["bottleneck"] == cat]
        if sub.empty:
            continue
        fig.add_trace(go.Bar(
            x=sub["ipc"], y=sub["benchmark"],
            orientation="h",
            name=cat,
            marker_color=BOTTLENECK_COLORS[cat],
        ))
    fig.add_vline(x=1.0, line_dash="dash", line_color="gray")
    fig.update_layout(
        title="SPEC CPU2006 — IPC by Benchmark (colored by bottleneck)",
        xaxis_title="IPC (weighted average)",
        barmode="overlay",
        height=520,
        xaxis_range=[0, float(sorted_df["ipc"].max()) * 1.18],
    )
    fig.write_html(out_dir / "03_ipc_overview.html", include_plotlyjs="cdn")
    _maybe_write_plotly_png(fig, out_dir / "03_ipc_overview.png")

    # ---- 4 MPKI comparison (plotly) ----
    mpki_cols   = ["branch_mpki", "dtlb_mpki", "l2tlb_mpki", "l1d_mpki", "l2_mpki", "dram_mpki"]
    mpki_labels = ["Branch", "D-TLB", "L2-TLB", "L1-D", "L2", "DRAM"]
    mpki_colors = ["#aec7e8", "#ffbb78", "#c5b0d5", "#f7b6d2", "#c49c94", "#d62728"]
    bench_order = df.sort_values("dram_mpki", ascending=False).index.tolist()
    fig = go.Figure()
    for col, label, color in zip(mpki_cols, mpki_labels, mpki_colors):
        fig.add_trace(go.Bar(x=bench_order, y=[df.loc[b, col] for b in bench_order],
                             name=label, marker_color=color))
    fig.update_layout(barmode="group", title="Memory Hierarchy MPKI per Benchmark",
                      yaxis=dict(title="MPKI", type="log"), height=520)
    fig.write_html(out_dir / "04_mpki_comparison.html", include_plotlyjs="cdn")
    _maybe_write_plotly_png(fig, out_dir / "04_mpki_comparison.png")

    # ---- 5 Heatmap (plotly) ----
    hm_cols = {
        "ipc":             "IPC",
        "branch_mpki":     "Branch MPKI",
        "dtlb_mpki":       "D-TLB MPKI",
        "l2tlb_mpki":      "L2-TLB MPKI",
        "l1d_miss_pct":    "L1-D Miss%",
        "l1d_mpki":        "L1-D MPKI",
        "l2_miss_pct":     "L2 Miss%",
        "l2_mpki":         "L2 MPKI",
        "dram_mpki":       "DRAM MPKI",
        "dram_bw_pct":     "DRAM BW%",
        "dram_latency_ns": "DRAM Lat(ns)",
    }
    bench_order_ipc = df.sort_values("ipc", ascending=False).index.tolist()
    hm_df = df.loc[bench_order_ipc, list(hm_cols.keys())].rename(columns=hm_cols)
    norm = hm_df.copy().astype(float)
    for col in norm.columns:
        mn, mx = float(norm[col].min()), float(norm[col].max())
        if mx > mn:
            norm[col] = (norm[col] - mn) / (mx - mn)
    norm["IPC"] = 1 - norm["IPC"]
    annot = hm_df.copy()
    for col in annot.columns:
        annot[col] = annot[col].apply(lambda v: f"{v:.0f}" if float(v) >= 10 else f"{float(v):.1f}")
    y_labels = [f"{b}  [{df.loc[b, 'bottleneck']}]" for b in norm.index]
    fig = go.Figure(go.Heatmap(
        z=norm.values,
        x=norm.columns.tolist(),
        y=y_labels,
        text=annot.values,
        texttemplate="%{text}",
        colorscale="RdYlGn",
        reversescale=True,
        zmin=0, zmax=1,
    ))
    fig.update_layout(title="Bottleneck Heatmap (normalized per column, IPC inverted)",
                      height=560, margin=dict(l=220))
    fig.write_html(out_dir / "05_bottleneck_heatmap.html", include_plotlyjs="cdn")
    _maybe_write_plotly_png(fig, out_dir / "05_bottleneck_heatmap.png")

    # ---- 7 DRAM MPKI vs IPC scatter (plotly) ----
    fig = px.scatter(
        df.reset_index(),
        x="dram_mpki", y="ipc",
        color="bottleneck",
        color_discrete_map=BOTTLENECK_COLORS,
        text="benchmark",
        size="l2_mpki",
        size_max=45,
        log_x=True,
        title="DRAM MPKI vs IPC (bubble size = L2 MPKI)",
    )
    fig.update_traces(textposition="top center")
    fig.update_layout(height=560)
    fig.write_html(out_dir / "07_dram_mpki_vs_ipc.html", include_plotlyjs="cdn")
    _maybe_write_plotly_png(fig, out_dir / "07_dram_mpki_vs_ipc.png")

    # ---- 10 stacked miss pressure (plotly) ----
    stack_cols   = ["l1d_mpki", "l2_mpki", "dram_mpki"]
    stack_names  = ["L1-D MPKI", "L2 MPKI", "DRAM MPKI"]
    stack_colors = ["#aec7e8",   "#e377c2",  "#d62728"]
    bench_order_dram = df.sort_values("dram_mpki", ascending=True).index.tolist()
    df_plot = df.loc[bench_order_dram]
    fig = go.Figure()
    for col, name, color in zip(stack_cols, stack_names, stack_colors):
        fig.add_trace(go.Bar(y=df_plot.index, x=df_plot[col], name=name,
                             orientation="h", marker_color=color))
    fig.update_layout(barmode="stack",
                      title="Cache Hierarchy Miss Pressure — stacked MPKI (sorted by DRAM MPKI)",
                      xaxis_title="MPKI", height=520)
    fig.write_html(out_dir / "10_stacked_miss_pressure.html", include_plotlyjs="cdn")
    _maybe_write_plotly_png(fig, out_dir / "10_stacked_miss_pressure.png")

    # ---- 8 per-benchmark simpoint distribution (plotly) ----
    sp = df_sp[df_sp["benchmark"] == target_bench].copy()
    if not sp.empty:
        sp = sp.sort_values("weight", ascending=False).head(min(20, len(sp))).copy()
        sp["label"] = sp.apply(lambda r: f"sp{int(r['simpoint'])} (sc{int(r['subcmd'])})", axis=1)
        metrics = [
            ("ipc",         "IPC",       "#4878CF"),
            ("l2_miss_pct", "L2 Miss%",  "#e377c2"),
            ("dram_mpki",   "DRAM MPKI", "#d62728"),
        ]
        fig = make_subplots(rows=1, cols=3, subplot_titles=[m[1] for m in metrics], shared_xaxes=False)
        for col_idx, (col, ylabel, color) in enumerate(metrics, start=1):
            vals = sp[col].fillna(0)
            fig.add_trace(go.Bar(x=sp["label"], y=vals, name=ylabel,
                                 marker_color=color, opacity=0.85,
                                 showlegend=(col_idx == 1)),
                          row=1, col=col_idx)
            fig.add_trace(go.Scatter(x=sp["label"], y=sp["weight"],
                                     name="weight" if col_idx == 1 else None,
                                     showlegend=(col_idx == 1),
                                     mode="lines+markers",
                                     line=dict(color="black", dash="dash", width=1.5),
                                     marker=dict(size=5),
                                     yaxis=f"y{col_idx + 3}"),
                          row=1, col=col_idx)
        wmin, wmax = float(sp["weight"].min()), float(sp["weight"].max())
        for i in range(1, 4):
            axis_key = f"yaxis{i + 3}"
            fig.update_layout(**{axis_key: dict(
                overlaying=f"y{i}", side="right",
                showgrid=False,
                range=[wmin * 0.8, wmax * 1.2],
            )})
        fig.update_xaxes(tickangle=-50, tickfont=dict(size=9))
        fig.update_layout(title=f"{target_bench} — Top simpoints by weight", height=520)
        fig.write_html(out_dir / f"08_simpoint_distribution_{target_bench}.html", include_plotlyjs="cdn")
        _maybe_write_plotly_png(fig, out_dir / f"08_simpoint_distribution_{target_bench}.png")

    # Small index file for convenience
    (out_dir / "README.txt").write_text(
        "Exported dashboard figures.\n"
        "- HTML: always available.\n"
        "- PNG: requires plotly+kaleido (`pip install -U kaleido`).\n"
    )


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", type=Path, default=Path("spec2006_work/sniper_results"))
    ap.add_argument("--out", type=Path, default=Path("blog_assets/spec2006_dashboard"))
    ap.add_argument("--target-bench", type=str, default="429.mcf")
    args = ap.parse_args()

    export_all(args.results, args.out, args.target_bench)
    print(f"Exported figures to: {args.out}")


if __name__ == "__main__":
    main()

