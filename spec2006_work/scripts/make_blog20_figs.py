#!/usr/bin/env python3
"""
blog 20 (CINT2006 ギャップ表) の図を生成する。
  blog/20_fig_mpki.png    ── 図A: |ギャップ| vs L2-MPKI (log軸)。メモリ律速度で増える。
  blog/20_fig_bias.png    ── 図B: |ギャップ| vs |1-bias_cv|、色=L2-MPKI。bias のずれだけでは決まらない。
  blog/20_thumbnail.png   ── OGP カード (2 パネル合成)

数値は本文の表と同じ (train 10 本、gcc-ref は MPKI 非数値のため散布図からは除外)。
"""
import os
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import Normalize

plt.rcParams["font.family"] = "Noto Sans CJK JP"
plt.rcParams["axes.unicode_minus"] = False

OUT = os.path.join(os.path.dirname(__file__), "..", "blog")

# train 10 本 (L2-MPKI 昇順)
name  = ["libquantum", "omnetpp", "perlbench", "xalancbmk", "hmmer",
         "gobmk", "h264ref", "bzip2", "astar", "mcf"]
mpki  = np.array([0.007, 0.019, 0.156, 0.32, 0.47, 0.96, 1.36, 1.82, 10.57, 111.0])
gap   = np.array([0.13, -0.92, -1.08, -1.27, -0.35, -1.66, -0.48, -1.06, -2.58, 11.2])
bias  = np.array([0.801, 0.836, 0.698, 0.887, 0.868, 0.875, 0.995, 0.996, 1.011, 1.078])
agap  = np.abs(gap)
bdev  = np.abs(1.0 - bias)

BG = "#0f1720"; PANEL = "#141e29"; ACCENT = "#5ec8f2"; ACCENT2 = "#f2a65e"
FG = "#e8eef3"; SUB = "#9fb3c2"; GRID = "#2a3744"
CMAP = plt.get_cmap("plasma")
NORM = Normalize(vmin=-2.3, vmax=2.1)   # log10(mpki) の範囲


def style_ax(ax):
    ax.set_facecolor(PANEL)
    ax.tick_params(colors=FG, labelsize=9)
    for s in ax.spines.values():
        s.set_color(GRID)


def draw_mpki(ax):
    ax.scatter(mpki, agap, s=80, color=ACCENT, edgecolor="#1b2733", linewidth=0.8, zorder=4)
    for n, x, y in zip(name, mpki, agap):
        dy = 8 if n != "mcf" else -4
        ax.annotate(n, (x, y), textcoords="offset points", xytext=(7, dy),
                    color=FG, fontsize=8)
    ax.axhline(1.0, color=SUB, lw=0.8, ls=":", zorder=2)
    ax.text(170, 1.15, "SimPoint サンプリング床 ~1%", color=SUB, fontsize=7.5,
            va="bottom", ha="right")
    ax.set_xscale("log")
    ax.set_xlim(0.005, 200)
    ax.set_ylim(-0.4, 12.2)
    ax.set_xlabel("L2-MPKI (メモリ律速の強さ, log)", color=FG, fontsize=10)
    ax.set_ylabel("|ギャップ| (%)", color=FG, fontsize=10)
    ax.grid(color=GRID, lw=0.7, zorder=0)
    style_ax(ax)


def draw_bias(ax):
    sc = ax.scatter(bdev, agap, s=90, c=np.log10(mpki), cmap=CMAP, norm=NORM,
                    edgecolor="#1b2733", linewidth=0.8, zorder=4)
    boff = {"mcf": (-6, -12), "xalancbmk": (2, -13), "gobmk": (7, 6),
            "hmmer": (7, -12), "omnetpp": (7, 6), "libquantum": (7, -12)}
    for n, x, y in zip(name, bdev, agap):
        ax.annotate(n, (x, y), textcoords="offset points", xytext=boff.get(n, (7, 6)),
                    color=FG, fontsize=8)
    ax.set_xlim(-0.01, 0.34)
    ax.set_ylim(-0.4, 12.2)
    ax.set_xlabel("|1 − bias_cv|  (代表点の L2 ミス取りこぼし)", color=FG, fontsize=10)
    ax.set_ylabel("|ギャップ| (%)", color=FG, fontsize=10)
    ax.grid(color=GRID, lw=0.7, zorder=0)
    style_ax(ax)
    return sc


def add_cbar(fig, sc, rect):
    cax = fig.add_axes(rect)
    cb = fig.colorbar(sc, cax=cax)
    cb.set_label("L2-MPKI (log)", color=FG, fontsize=8.5)
    cb.ax.yaxis.set_tick_params(color=GRID)
    ticks = [-2, -1, 0, 1, 2]
    cb.set_ticks(ticks)
    cb.set_ticklabels(["0.01", "0.1", "1", "10", "100"])
    plt.setp(plt.getp(cb.ax.axes, "yticklabels"), color=FG, fontsize=8)
    cb.outline.set_edgecolor(GRID)


def save(fig, name_):
    p = os.path.normpath(os.path.join(OUT, name_))
    fig.savefig(p, facecolor=fig.get_facecolor()); plt.close(fig)
    print("saved", p)


# --- 図A: |ギャップ| vs L2-MPKI ---
fig = plt.figure(figsize=(8.4, 5.0), dpi=100); fig.patch.set_facecolor(BG)
ax = fig.add_axes([0.10, 0.13, 0.87, 0.74]); draw_mpki(ax)
ax.set_title("ギャップはメモリ律速度 (L2-MPKI) とともに大きくなる", color=FG, fontsize=12, pad=10, loc="left")
save(fig, "20_fig_mpki.png")

# --- 図B: |ギャップ| vs |1-bias_cv| ---
fig = plt.figure(figsize=(8.4, 5.0), dpi=100); fig.patch.set_facecolor(BG)
ax = fig.add_axes([0.10, 0.13, 0.80, 0.74]); sc = draw_bias(ax)
add_cbar(fig, sc, [0.915, 0.13, 0.02, 0.74])
ax.set_title("bias のずれだけではギャップは決まらない", color=FG, fontsize=12, pad=10, loc="left")
save(fig, "20_fig_bias.png")

# --- OGP カード ---
fig = plt.figure(figsize=(12, 6.3), dpi=100); fig.patch.set_facecolor(BG)
gs = fig.add_gridspec(1, 2, left=0.065, right=0.90, top=0.74, bottom=0.13, wspace=0.30)
ax1 = fig.add_subplot(gs[0, 0]); draw_mpki(ax1)
ax1.set_title("メモリ律速度が上がるほどギャップが増える", color=FG, fontsize=11.5, pad=8, loc="left")
ax2 = fig.add_subplot(gs[0, 1]); sc = draw_bias(ax2)
add_cbar(fig, sc, [0.915, 0.13, 0.017, 0.605])
ax2.set_title("bias のずれだけでは決まらない (色=L2-MPKI)", color=FG, fontsize=11.5, pad=8, loc="left")
fig.text(0.065, 0.92, "CINT2006 の SimPoint ギャップは何で決まるか", color=FG, fontsize=18, fontweight="bold")
fig.text(0.065, 0.855, "標準 SimPoint (w0) と full run の差 ・ train 入力 10 本 ・ RISC-V (QEMU + Sniper)", color=SUB, fontsize=10.5)
fig.text(0.90, 0.025, "blog 20", color="#5b6b78", fontsize=10, ha="right")
save(fig, "20_thumbnail.png")
