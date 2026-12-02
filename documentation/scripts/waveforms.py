import numpy as np
import matplotlib.pyplot as plt

# Times-like fonts bundled with matplotlib, close to IEEE's Times
plt.rcParams.update({
    "font.family": "STIXGeneral",
    "mathtext.fontset": "stix",
    "font.size": 8,
})

phi = np.linspace(0, 1, 2000, endpoint=False)   # phase as a fraction of one cycle

# Same formulas as the paper / wave()
waves = {
    "Sine":     np.sin(2 * np.pi * phi),
    "Triangle": 1 - 4 * np.abs(phi - 0.5),
    "Saw":      2 * phi - 1,
    "Square":   np.where(phi < 0.5, 1.0, -1.0),
}

# One row, sized for a single IEEE column (3.5 in wide)
fig, axes = plt.subplots(1, 4, figsize=(3.5, 0.95), sharey=True)

for ax, (name, y) in zip(axes, waves.items()):
    ax.plot(phi, y, linewidth=1.0, color="black")
    ax.axhline(0, linewidth=0.4, color="0.6")            # faint zero line
    ax.set_title(name, pad=3)
    ax.set_xlim(0, 1)
    ax.set_ylim(-1.2, 1.2)
    ax.set_xticks([0, 0.5, 1])
    ax.set_xticklabels(["0", "0.5", "1"])
    ax.tick_params(length=2, pad=1, labelsize=6.5)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)

axes[0].set_yticks([-1, 0, 1])
fig.supxlabel(r"Phase $\phi$", fontsize=7, y=0.02)

fig.tight_layout(pad=0.2, w_pad=0.4)
fig.savefig("waveforms.pdf", bbox_inches="tight")   # vector, for the paper
fig.savefig("waveforms.png", dpi=300, bbox_inches="tight")  # quick preview