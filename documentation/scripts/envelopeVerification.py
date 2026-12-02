"""
Verify the Envelope (DAHDSR) module's output against its ideal shape.

Setup in the host:
    GATE -> Envelope gate input,  Envelope output -> AUD out.
    One MIDI note with a known start and end time drives the gate.
    Render to a 32-bit float WAV with normalisation and dither off.

Usage (times in milliseconds, sustain as a 0-1 level):
    python3 verify_envelope.py envelope.wav --gate-on 500 --gate-off 2500 \
        --delay 100 --attack 200 --hold 100 --decay 300 --sustain 0.5 --release 400

Outputs:
    envelope_verification.pdf / .png  - measured envelope overlaid on the ideal shape
    printed table                     - stage timing and level errors
"""
import argparse
import numpy as np
import matplotlib.pyplot as plt
from scipy.io import wavfile

plt.rcParams.update({"font.family": "STIXGeneral", "mathtext.fontset": "stix", "font.size": 8})


def load_mono(path):
    fs, x = wavfile.read(path)
    if x.dtype.kind == "i":
        x = x / float(np.iinfo(x.dtype).max)
    x = x.astype(np.float64)
    if x.ndim > 1:
        x = x[:, 0]
    return fs, x


def ideal_envelope(n, fs, a):
    """Piecewise-linear DAHDSR, each stage reaching its target in its set time."""
    t = np.arange(n) / fs * 1000.0                       # ms
    on, off = a.gate_on, a.gate_off
    d, at, h, dc, s, r = a.delay, a.attack, a.hold, a.decay, a.sustain, a.release
    y = np.zeros(n)

    t1 = on + d; t2 = t1 + at; t3 = t2 + h; t4 = t3 + dc
    y = np.where((t >= t1) & (t < t2), (t - t1) / max(at, 1e-9), y)
    y = np.where((t >= t2) & (t < t3), 1.0, y)
    y = np.where((t >= t3) & (t < t4), 1.0 - (1.0 - s) * (t - t3) / max(dc, 1e-9), y)
    y = np.where((t >= t4) & (t < off), s, y)

    # Level just before gate off (normally the sustain level), then a linear release to zero
    def level_before(tm):
        if tm < t1: return 0.0
        if tm < t2: return (tm - t1) / max(at, 1e-9)
        if tm < t3: return 1.0
        if tm < t4: return 1.0 - (1.0 - s) * (tm - t3) / max(dc, 1e-9)
        return s
    level_at_off = level_before(off)
    if a.release_mode == "from-level":
        rel_time = r                                       # reaches 0 in exactly `release` ms
    else:
        rel_time = r * level_at_off                        # rate of 1/release (full scale)
    rel = level_at_off * (1.0 - (t - off) / max(rel_time, 1e-9))
    y = np.where(t >= off, np.clip(rel, 0.0, None), y)
    return t, y, dict(delay_end=t1, attack_end=t2, hold_end=t3, decay_end=t4,
                      release_end=off + rel_time)


def crossing_time(t, y, start_ms, level, rising):
    """First time after start_ms where y crosses `level` (linear interpolation)."""
    i0 = np.searchsorted(t, start_ms)
    seg = y[i0:]
    hit = np.nonzero(seg >= level)[0] if rising else np.nonzero(seg <= level)[0]
    if len(hit) == 0:
        return np.nan
    i = i0 + hit[0]
    if i == 0:
        return t[0]
    y0, y1 = y[i - 1], y[i]
    frac = 0.0 if y1 == y0 else (level - y0) / (y1 - y0)
    return t[i - 1] + frac * (t[i] - t[i - 1])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("wav")
    ap.add_argument("--gate-on", type=float, required=True, help="note start (ms from start of render)")
    ap.add_argument("--gate-off", type=float, required=True, help="note end (ms from start of render)")
    ap.add_argument("--delay", type=float, required=True)
    ap.add_argument("--attack", type=float, required=True)
    ap.add_argument("--hold", type=float, required=True)
    ap.add_argument("--decay", type=float, required=True)
    ap.add_argument("--sustain", type=float, required=True, help="sustain level, 0-1")
    ap.add_argument("--release", type=float, required=True)
    ap.add_argument("--release-mode", choices=["from-level", "full-scale"], default="from-level",
                    help="from-level: release reaches 0 in `release` ms from wherever it starts; "
                         "full-scale: release falls at a rate of 1 per `release` ms")
    ap.add_argument("--out", default="envelope_verification")
    a = ap.parse_args()

    fs, x = load_mono(a.wav)
    t, ideal, marks = ideal_envelope(len(x), fs, a)

    # Normalise so the hold level is exactly 1 (removes any fader / pan-law gain in the host)
    hold_mask = (t > marks["attack_end"] + 2) & (t < marks["hold_end"] - 2)
    gain = np.median(x[hold_mask]) if hold_mask.sum() > 10 else np.max(x)
    y = x / gain

    # Stage boundaries measured from the recording (threshold crossings)
    eps = 1e-3
    meas = {
        "Delay end (onset)": crossing_time(t, y, a.gate_on, eps, rising=True),
        "Attack end (peak)": crossing_time(t, y, a.gate_on, 1 - eps, rising=True),
        "Hold end":          crossing_time(t, y, marks["attack_end"] + 1, 1 - eps, rising=False),
        "Decay end":         crossing_time(t, y, marks["hold_end"] + 1, a.sustain + eps, rising=False),
        "Release end":       crossing_time(t, y, a.gate_off, eps, rising=False),
    }
    # Expected boundaries, found on the ideal curve with the same thresholds,
    # so the small offset caused by the threshold itself cancels out
    expect = {
        "Delay end (onset)": crossing_time(t, ideal, a.gate_on, eps, rising=True),
        "Attack end (peak)": crossing_time(t, ideal, a.gate_on, 1 - eps, rising=True),
        "Hold end":          crossing_time(t, ideal, marks["attack_end"] + 1, 1 - eps, rising=False),
        "Decay end":         crossing_time(t, ideal, marks["hold_end"] + 1, a.sustain + eps, rising=False),
        "Release end":       crossing_time(t, ideal, a.gate_off, eps, rising=False),
    }

    sus_mask = (t > marks["decay_end"] + 5) & (t < a.gate_off - 5)
    sus_level = np.mean(y[sus_mask]) if sus_mask.sum() else np.nan

    rms = np.sqrt(np.mean((y - ideal) ** 2))
    max_step = np.max(np.abs(np.diff(y)))
    steepest_ideal = 1.0 / (min(a.attack, a.decay, a.release) * fs / 1000.0)

    print(f"\nSample rate: {fs} Hz   (host gain normalised by {gain:.4f})")
    nominal = {
        "Delay end (onset)": marks["delay_end"],
        "Attack end (peak)": marks["attack_end"],
        "Hold end":          marks["hold_end"],
        "Decay end":         marks["decay_end"],
        "Release end":       marks["release_end"],
    }
    print(f"{'Boundary':<20}{'Set (ms)':>10}{'Measured (ms)':>15}{'Error (ms)':>12}")
    for k in meas:
        err = meas[k] - expect[k]                 # threshold offset cancelled
        print(f"{k:<20}{nominal[k]:>10.2f}{nominal[k] + err:>15.2f}{err:>12.3f}")
    print(f"\nSustain level: set {a.sustain:.4f}, measured {sus_level:.4f} "
          f"(error {100 * (sus_level - a.sustain):.3f} % of full scale)")
    print(f"Overall RMS error vs ideal: {100 * rms:.3f} % of full scale")
    print(f"Largest sample-to-sample step: {max_step:.5f} "
          f"(steepest ideal ramp step: {steepest_ideal:.5f}; a much larger value means a click)")

    # Plot
    fig, ax = plt.subplots(figsize=(3.5, 1.6))
    ax.plot(t / 1000, ideal, color="0.7", linewidth=2.6, label="Ideal")
    ax.plot(t / 1000, y, color="black", linewidth=0.8, label="Measured")
    for x_ms in [a.gate_on, a.gate_off]:
        ax.axvline(x_ms / 1000, color="0.6", linewidth=0.5, linestyle="--")
    ax.text(a.gate_on / 1000, 1.08, "gate on", ha="center", fontsize=6.5, color="0.35")
    ax.text(a.gate_off / 1000, 1.08, "gate off", ha="center", fontsize=6.5, color="0.35")
    pad = 0.1 * (marks["release_end"] - a.gate_on)
    ax.set_xlim((a.gate_on - pad) / 1000, (marks["release_end"] + pad) / 1000)
    ax.set_ylim(-0.05, 1.18)
    ax.set_yticks([0, a.sustain, 1]); ax.set_yticklabels(["0", "S", "1"])
    ax.set_xlabel("Time (s)"); ax.set_ylabel("Level")
    ax.tick_params(length=2, labelsize=7)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    # Legend above the plot area, so it never overlaps the curve whatever the settings
    ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1.04), ncol=2, fontsize=6.5,
              frameon=False, handlelength=2.0, columnspacing=1.5)
    fig.tight_layout(pad=0.3)
    fig.savefig(a.out + ".pdf", bbox_inches="tight")
    fig.savefig(a.out + ".png", dpi=300, bbox_inches="tight")
    print(f"\nSaved {a.out}.pdf and {a.out}.png")


if __name__ == "__main__":
    main()