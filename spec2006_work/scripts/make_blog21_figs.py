#!/usr/bin/env python3
"""
blog 21 (GAP グラフカーネルの gap) の図を生成する。
  blog/21_fig_mpki.png    ── SPEC train 10 本 と GAP 6 カーネルを |ギャップ| vs L2-MPKI 上で重ねる。
  blog/21_thumbnail.png   ── OGP カード。

主張: GAP は SPEC より遥かにメモリ律速 (MPKI 8〜68) だが、bias_cv が高い (0.96〜0.995)
ため全て ±2.1% 内。メモリ強度だけではギャップは出ない、を極端域で確認。
数値は本文の表と同じ (serial ビルド、gap 計算と同じ cachevec から算出)。
"""
import os
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

plt.rcParams["font.family"] = "Noto Sans CJK JP"
plt.rcParams["axes.unicode_minus"] = False

OUT = os.path.join(os.path.dirname(__file__), "..", "blog")

# SPEC train 10 本 (L2-MPKI, |gap|%)
sname = ["libquantum", "omnetpp", "perlbench", "xalancbmk", "hmmer",
         "gobmk", "h264ref", "bzip2", "astar", "mcf"]
smpki = np.array([0.007, 0.019, 0.156, 0.32, 0.47, 0.96, 1.36, 1.82, 10.57, 111.0])
sgap  = np.array([0.13, 0.92, 1.08, 1.27, 0.35, 1.66, 0.48, 1.06, 2.58, 11.2])

# GAP 6 カーネル (serial, N_cv×100M 命令 / cachevec L2 から算出)
gname = ["tc", "bfs", "cc", "bc", "sssp", "pr"]
gmpki = np.array([8.03, 17.29, 21.91, 43.61, 53.34, 67.76])
ggap  = np.array([0.30, 0.58, 1.30, 2.07, 1.76, 0.73])

BG = "#0f1720"; PANEL = "#141e29"; ACCENT = "#5ec8f2"; ACCENT2 = "#f2a65e"
FG = "#e8eef3"; SUB = "#9fb3c2"; GRID = "#2a3744"; BAND = "#22333f"


def style_ax(ax):
    ax.set_facecolor(PANEL)
    ax.tick_params(colors=FG, labelsize=9)
    for s in ax.spines.values():
        s.set_color(GRID)


def draw(ax):
    # GAP の MPKI 帯を薄く塗る
    ax.axvspan(gmpki.min(), gmpki.max(), color=BAND, zorder=0)
    ax.text(np.sqrt(gmpki.min() * gmpki.max()), 11.6, "GAP カーネルの MPKI 帯",
            color=SUB, fontsize=8, ha="center", va="top")
    # SPEC
    ax.scatter(smpki, sgap, s=80, color=ACCENT, edgecolor="#1b2733", linewidth=0.8,
               zorder=4, label="SPEC CINT2006 (train)")
    for n, x, y in zip(sname, smpki, sgap):
        dy = 8 if n != "mcf" else -4
        ax.annotate(n, (x, y), textcoords="offset points", xytext=(6, dy),
                    color=SUB, fontsize=7.5)
    # GAP
    ax.scatter(gmpki, ggap, s=110, marker="D", color=ACCENT2, edgecolor="#1b2733",
               linewidth=0.8, zorder=5, label="GAP グラフカーネル")
    goff = {"tc": (7, -12), "bfs": (6, 8), "cc": (6, 8), "bc": (6, 8),
            "sssp": (6, 8), "pr": (7, 8)}
    for n, x, y in zip(gname, gmpki, ggap):
        ax.annotate(n, (x, y), textcoords="offset points", xytext=goff.get(n, (6, 8)),
                    color=FG, fontsize=9, fontweight="bold")
    ax.axhline(1.0, color=SUB, lw=0.8, ls=":", zorder=2)
    ax.set_xscale("log")
    ax.set_xlim(0.005, 200)
    ax.set_ylim(-0.4, 12.2)
    ax.set_xlabel("L2-MPKI (メモリ律速の強さ, log)", color=FG, fontsize=10)
    ax.set_ylabel("|ギャップ| (%)", color=FG, fontsize=10)
    ax.grid(color=GRID, lw=0.7, zorder=1)
    ax.legend(loc="upper left", fontsize=8.5, facecolor=PANEL, edgecolor=GRID,
              labelcolor=FG)
    style_ax(ax)


def save(fig, name_):
    p = os.path.normpath(os.path.join(OUT, name_))
    fig.savefig(p, facecolor=fig.get_facecolor()); plt.close(fig)
    print("saved", p)


# --- 本体図 ---
fig = plt.figure(figsize=(9.0, 5.2), dpi=100); fig.patch.set_facecolor(BG)
ax = fig.add_axes([0.09, 0.12, 0.88, 0.76]); draw(ax)
ax.set_title("GAP は SPEC より遥かにメモリ律速なのにギャップは小さい", color=FG, fontsize=12.5, pad=10, loc="left")
save(fig, "21_fig_mpki.png")

# --- OGP ---
fig = plt.figure(figsize=(12, 6.3), dpi=100); fig.patch.set_facecolor(BG)
ax = fig.add_axes([0.07, 0.12, 0.90, 0.60]); draw(ax)
fig.text(0.07, 0.92, "極端メモリ律速でもギャップは出ない ── GAP グラフカーネル", color=FG, fontsize=18, fontweight="bold")
fig.text(0.07, 0.855, "GAP 6 カーネル (MPKI 8〜68) は SPEC 最大の mcf を除く全域より右。だが一様グラフの反復で代表性が高く、ギャップは全て ±2.1% 内", color=SUB, fontsize=10.5)
fig.text(0.965, 0.025, "blog 21", color="#5b6b78", fontsize=10, ha="right")
save(fig, "21_thumbnail.png")
