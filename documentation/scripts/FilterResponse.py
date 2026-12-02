import numpy as np
import matplotlib.pyplot as plt
 
# Times-like fonts bundled with matplotlib, matching the other figures
plt.rcParams.update({
    "font.family": "STIXGeneral",
    "mathtext.fontset": "stix",
    "font.size": 8,
})
 
fs     = 44100.0   # sample rate
cutoff = 1000.0    # Hz
Q      = 2.0       # a little resonance (peak of about +6 dB at the cutoff)
 
# Log-spaced frequencies across the audible range
f = np.logspace(np.log10(20), np.log10(20000), 2000)
 
# Pre-warped frequency relative to the cutoff (bilinear transform, as in JUCE's TPT filter)
w = np.tan(np.pi * f / fs) / np.tan(np.pi * cutoff / fs)
 
# Second-order state-variable filter responses, same as the visualizer
D  = (1 - w**2) + 1j * w / Q
lp = 1 / D
bp = 1j * w / D          # JUCE's band-pass is not normalized: it peaks at Q, like LP/HP
hp = -(w**2) / D
 
def to_db(h):
    return 20 * np.log10(np.maximum(np.abs(h), 1e-6))
 
fig, ax = plt.subplots(figsize=(3.5, 1.8))
 
ax.semilogx(f, to_db(lp), color="black", linewidth=1.1, linestyle="-",  label="Low-pass")
ax.semilogx(f, to_db(bp), color="black", linewidth=1.1, linestyle="--", label="Band-pass")
ax.semilogx(f, to_db(hp), color="black", linewidth=1.1, linestyle=":",  label="High-pass")
 
ax.axvline(cutoff, color="0.6", linewidth=0.5)
ax.text(cutoff * 1.08, -38, "cutoff", fontsize=6.5, color="0.35", va="bottom")
ax.axhline(0, color="0.8", linewidth=0.4, zorder=0)
 
ax.set_xlim(20, 20000)
ax.set_ylim(-40, 12)
ax.set_xticks([20, 100, 1000, 10000, 20000])
ax.set_xticklabels(["20", "100", "1k", "10k", "20k"])
ax.set_yticks([-36, -24, -12, 0, 6, 12])
ax.set_xlabel("Frequency (Hz)")
ax.set_ylabel("Gain (dB)")
ax.tick_params(length=2, labelsize=7)
for side in ("top", "right"):
    ax.spines[side].set_visible(False)
 
ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=3,
          fontsize=6.5, frameon=False, handlelength=2.2, columnspacing=1.2)
 
fig.tight_layout(pad=0.3)
fig.savefig("filter_response.pdf", bbox_inches="tight")
fig.savefig("filter_response.png", dpi=300, bbox_inches="tight")
 