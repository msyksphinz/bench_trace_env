#!/usr/bin/env python3
"""
blog 14 の図を生成する。
  blog/14_thumbnail.png   ── OGP カード (2 パネル合成)
  blog/14_fig_gap.png     ── §2 用: subcmd 別 gap
  blog/14_fig_bias.png    ── §(2) 用: bias_cv vs bias_sniper

数値は本文の表と同じ (545 区間ベースで揃えた確定値)。sub8 完走後はここに行を足して再生成する。
"""
import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

plt.rcParams["font.family"] = "Noto Sans CJK JP"
plt.rcParams["axes.unicode_minus"] = False

OUT = os.path.join(os.path.dirname(__file__), "..", "blog")

subs    = [1, 2, 3, 4, 5, 6, 7, 9]
gap     = [-13.8, -18.2, -1.6, -9.0, -11.3, -11.7, -10.2, -13.1]
bias_cv = [0.763, 0.668, 1.005, 0.820, 0.845, 0.943, 0.842, 0.755]
bias_sn = [0.778, 0.671, 1.056, 0.820, 0.831, 0.915, 0.837, 0.772]

BG = "#0f1720"; PANEL = "#141e29"; ACCENT = "#5ec8f2"; ACCENT2 = "#f2a65e"
FG = "#e8eef3"; SUB = "#9fb3c2"; GRID = "#2a3744"


def style_ax(ax):
    ax.set_facecolor(PANEL)
    ax.tick_params(colors=FG, labelsize=9)
    for s in ax.spines.values():
        s.set_color(GRID)


def draw_gap(ax):
    x = range(len(subs))
    ax.bar(x, gap, color=ACCENT, width=0.66, zorder=3)
    ax.axhline(0, color=FG, lw=1.0, zorder=4)
    for i, g in enumerate(gap):
        ax.text(i, g - 0.7, f"{g:.1f}", ha="center", va="top", color=FG, fontsize=8.5, zorder=5)
    ax.set_xticks(list(x)); ax.set_xticklabels([f"sub{s}" for s in subs], color=FG, fontsize=9)
    ax.set_ylim(-21, 2)
    ax.set_yticks([0, -5, -10, -15, -20])
    ax.set_yticklabels(["0", "-5", "-10", "-15", "-20"], color=FG, fontsize=8.5)
    ax.set_ylabel("gap (%)", color=FG, fontsize=10)
    ax.grid(axis="y", color=GRID, lw=0.7, zorder=0)
    style_ax(ax)


def draw_bias(ax):
    lo, hi = 0.62, 1.09
    ax.plot([lo, hi], [lo, hi], color=FG, lw=1.0, ls="--", zorder=2, label="y = x (完全一致)")
    ax.scatter(bias_sn, bias_cv, s=70, color=ACCENT2, edgecolor="#1b2733", linewidth=0.8, zorder=4)
    for s, xc, yc in zip(subs, bias_sn, bias_cv):
        ax.annotate(f"sub{s}", (xc, yc), textcoords="offset points", xytext=(6, -2), color=FG, fontsize=7.5)
    ax.set_xlim(lo, hi); ax.set_ylim(lo, hi); ax.set_aspect("equal")
    ax.set_xlabel("bias_sniper (Sniper 実測)", color=FG, fontsize=10)
    ax.set_ylabel("bias_cv (cachevec)", color=FG, fontsize=10)
    ax.grid(color=GRID, lw=0.7, zorder=0)
    ax.legend(loc="upper left", fontsize=8, facecolor=PANEL, edgecolor=GRID, labelcolor=FG)
    style_ax(ax)


def save(fig, name):
    p = os.path.normpath(os.path.join(OUT, name))
    fig.savefig(p, facecolor=fig.get_facecolor()); plt.close(fig)
    print("saved", p)


# --- §2: gap 単体 ---
fig = plt.figure(figsize=(9, 4.8), dpi=100); fig.patch.set_facecolor(BG)
ax = fig.add_axes([0.09, 0.13, 0.88, 0.74]); draw_gap(ax)
ax.set_title("subcmd 別 gap ── 全 8 本がマイナス (SimPoint が楽観側)", color=FG, fontsize=12, pad=10, loc="left")
save(fig, "14_fig_gap.png")

# --- §(2): bias 単体 ---
fig = plt.figure(figsize=(6.4, 6.2), dpi=100); fig.patch.set_facecolor(BG)
ax = fig.add_axes([0.13, 0.11, 0.83, 0.80]); draw_bias(ax)
ax.set_title("bias_cv ≈ bias_sniper\ncachevec の bias は Sniper 実測と一致する", color=FG, fontsize=12, pad=10, loc="left")
save(fig, "14_fig_bias.png")

# --- OGP カード (2 パネル合成) ---
fig = plt.figure(figsize=(12, 6.3), dpi=100); fig.patch.set_facecolor(BG)
gs = fig.add_gridspec(1, 2, left=0.07, right=0.965, top=0.74, bottom=0.13, wspace=0.28)
ax1 = fig.add_subplot(gs[0, 0]); draw_gap(ax1)
ax1.set_title("測り直した gap ── 全 subcmd でマイナス\n(SimPoint が楽観側)", color=FG, fontsize=11.5, pad=8, loc="left")
ax2 = fig.add_subplot(gs[0, 1]); draw_bias(ax2)
ax2.set_title("cachevec の bias ≈ Sniper の bias\n(full run なしで取りこぼしを測れる)", color=FG, fontsize=11.5, pad=8, loc="left")
fig.text(0.07, 0.92, "SimPoint と full run の gap を cachevec の bias で測る", color=FG, fontsize=18, fontweight="bold")
fig.text(0.07, 0.855, "403.gcc / RISC-V (QEMU + Sniper) ・ 修正版どうしで測り直した gap と、その取りこぼし割合 (bias) の検証", color=SUB, fontsize=10.5)
fig.text(0.965, 0.025, "blog 14", color="#5b6b78", fontsize=10, ha="right")
save(fig, "14_thumbnail.png")
