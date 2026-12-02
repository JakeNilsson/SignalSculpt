import matplotlib.pyplot as plt

# Times-like fonts bundled with matplotlib, matching waveforms.py
plt.rcParams.update({
    "font.family": "STIXGeneral",
    "mathtext.fontset": "stix",
    "font.size": 8,
})

# Example stage lengths (arbitrary time units) and sustain level
delay, attack, hold, decay, sustainTime, release = 0.25, 0.35, 0.25, 0.4, 0.6, 0.5
sustain = 0.55

# Stage boundaries along the time axis
t0 = 0.0
t1 = t0 + delay          # attack starts
t2 = t1 + attack         # hold starts
t3 = t2 + hold           # decay starts
t4 = t3 + decay          # sustain starts
t5 = t4 + sustainTime    # gate off: release starts
t6 = t5 + release        # silence

# Linear segments, as in the DAHDSR implementation
time  = [t0, t1, t2, t3, t4, t5, t6]
level = [0,  0,  1,  1,  sustain, sustain, 0]

fig, ax = plt.subplots(figsize=(3.5, 1.6))

ax.plot(time, level, color="black", linewidth=1.2)

# Stage dividers and labels
bounds = [t0, t1, t2, t3, t4, t5, t6]
names  = ["Delay", "Attack", "Hold", "Decay", "Sustain", "Release"]
for x in bounds[1:-1]:
    ax.axvline(x, color="0.6", linewidth=0.5, linestyle="--")
for (a, b), name in zip(zip(bounds[:-1], bounds[1:]), names):
    ax.text((a + b) / 2, 1.08, name, ha="center", va="bottom", fontsize=7)

# Sustain level guide, drawn only up to where the envelope reaches it
ax.plot([t0, t4], [sustain, sustain], color="0.75", linewidth=0.5, linestyle=":", zorder=0)

# Gate on / gate off markers below the axis
for x, label in [(t0, "gate on"), (t5, "gate off")]:
    ax.annotate(label, xy=(x, 0), xytext=(x, -0.32), ha="center", fontsize=6.5,
                arrowprops=dict(arrowstyle="->", linewidth=0.6, color="0.3"),
                color="0.3", annotation_clip=False)

ax.set_xlim(t0, t6)
ax.set_ylim(0, 1.05)
ax.set_xticks([])
ax.set_yticks([0, sustain, 1])
ax.set_yticklabels(["0", "S", "1"])
ax.set_xlabel("Time", labelpad=14)
ax.set_ylabel("Level")
for side in ("top", "right"):
    ax.spines[side].set_visible(False)

fig.tight_layout(pad=0.3)
fig.savefig("DAHDSR.pdf", bbox_inches="tight")
fig.savefig("DAHDSR.png", dpi=300, bbox_inches="tight")