"""
Verify the Wave module's output against the ideal waveform equations.

Usage:
    python3 verify_waves.py sine.wav triangle.wav saw.wav square.wav
    python3 verify_waves.py sine.wav triangle.wav saw.wav square.wav --freq 440

Each WAV should be a render of ONE waveform (1 voice, phase 0, no MIDI needed).
The order of files must be: sine, triangle, saw, square.

--freq is the frequency set on the Wave module. It defaults to 261.63 Hz
(middle C, the Wave module's default). It does not need to be exact: the
script measures the real frequency precisely and uses that for the analysis.

Outputs:
    wave_verification.pdf / .png  - measured cycle overlaid on the ideal shape
    printed table                 - frequency, RMS error, and harmonic checks
"""
import argparse
import numpy as np
import matplotlib.pyplot as plt
from scipy.io import wavfile
from scipy.optimize import minimize_scalar

plt.rcParams.update({"font.family": "STIXGeneral", "mathtext.fontset": "stix", "font.size": 8})

NAMES = ["Sine", "Triangle", "Saw", "Square"]
PHASE_BINS = 512        # resolution of the averaged cycle


def ideal(name, phi):
    if name == "Sine":     return np.sin(2 * np.pi * phi)
    if name == "Triangle": return 1 - 4 * np.abs(phi - 0.5)
    if name == "Saw":      return 2 * phi - 1
    if name == "Square":   return np.where(phi < 0.5, 1.0, -1.0)


def ideal_harmonics(name, n):
    """Theoretical harmonic amplitudes relative to the fundamental (k = 1..n)."""
    k = np.arange(1, n + 1)
    if name == "Sine":     return np.where(k == 1, 1.0, 0.0)
    if name == "Triangle": return np.where(k % 2 == 1, 1.0 / k**2, 0.0)
    if name == "Saw":      return 1.0 / k
    if name == "Square":   return np.where(k % 2 == 1, 1.0 / k, 0.0)


def load_mono(path):
    fs, x = wavfile.read(path)
    if x.dtype.kind == "i":
        x = x / float(np.iinfo(x.dtype).max)
    x = x.astype(np.float64)
    if x.ndim > 1:
        x = x[:, 0]           # left channel
    return fs, x


def amplitude_at(x, w, fs, f):
    """Amplitude of the component at frequency f (Hann-windowed DTFT)."""
    n = np.arange(len(x))
    return 2 * np.abs(np.sum(x * w * np.exp(-2j * np.pi * f * n / fs))) / np.sum(w)


def measure_frequency(x, fs, nominal):
    """Precise fundamental frequency: coarse FFT peak near the nominal value, then refined."""
    w = np.hanning(len(x))
    X = np.abs(np.fft.rfft(x * w))
    df = fs / len(x)
    lo, hi = int(0.8 * nominal / df), int(1.2 * nominal / df) + 1
    i = lo + int(np.argmax(X[lo:hi]))
    res = minimize_scalar(lambda f: -amplitude_at(x, w, fs, f),
                          bounds=((i - 1) * df, (i + 1) * df), method="bounded",
                          options={"xatol": 1e-7})
    return res.x


def analyse(path, name, nominal, skip_s=0.25, max_s=2.0, n_harm=9):
    fs, x = load_mono(path)
    x = x[int(skip_s * fs): int((skip_s + max_s) * fs)]      # skip the smoothing ramp

    f = measure_frequency(x, fs, nominal)
    samples_per_cycle = fs / f

    # Fold every sample onto one cycle using its phase, then average per phase bin
    n = np.arange(len(x))
    phase = (n * f / fs) % 1.0
    idx = np.minimum((phase * PHASE_BINS).astype(int), PHASE_BINS - 1)
    cycle = np.bincount(idx, weights=x, minlength=PHASE_BINS) / np.bincount(idx, minlength=PHASE_BINS)
    cycle = cycle / np.max(np.abs(cycle))
    phi = (np.arange(PHASE_BINS) + 0.5) / PHASE_BINS

    # Coarse alignment to the ideal shape with circular cross-correlation
    ref = ideal(name, phi)
    corr = np.fft.irfft(np.fft.rfft(ref) * np.conj(np.fft.rfft(cycle)), n=PHASE_BINS)
    cycle = np.roll(cycle, int(np.argmax(corr)))

    # Exclude the samples next to each jump (saw reset, square edges): a float phase
    # accumulator can place a jump one sample early or late in some cycles, which is
    # single-sample timing jitter, not an error in the waveform's shape
    jumps = {"Saw": [0.0], "Square": [0.0, 0.5]}.get(name, [])
    mask = np.ones(PHASE_BINS, dtype=bool)
    for j in jumps:
        dist = np.abs(((phi - j + 0.5) % 1.0) - 0.5)          # circular distance to the jump
        mask &= dist > 1.5 / samples_per_cycle

    # Fine alignment, to a fraction of a bin
    best = None
    for d in np.linspace(-1.0, 1.0, 201):
        shifted_ref = ideal(name, (phi + d / PHASE_BINS) % 1.0)
        err = np.sqrt(np.mean((cycle[mask] - shifted_ref[mask]) ** 2))
        if best is None or err < best[0]:
            best = (err, shifted_ref)
    rms_err, ref = best

    # Harmonic amplitudes relative to the fundamental
    w = np.hanning(len(x))
    h = np.array([amplitude_at(x, w, fs, k * f) for k in range(1, n_harm + 1)])
    h_rel = h / h[0]
    h_ideal = ideal_harmonics(name, n_harm)
    nonzero = h_ideal > 0
    harm_err_db = np.max(np.abs(20 * np.log10(h_rel[nonzero] / h_ideal[nonzero])))

    return dict(phi=phi, cycle=cycle, ref=ref, f_meas=f, rms_err=rms_err,
                harm_err_db=harm_err_db, h_rel=h_rel, h_ideal=h_ideal)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs=4, help="sine.wav triangle.wav saw.wav square.wav")
    ap.add_argument("--freq", type=float, default=261.63,
                    help="frequency set on the Wave module in Hz (default: 261.63, middle C)")
    ap.add_argument("--out", default="wave_verification")
    args = ap.parse_args()

    results = [analyse(f, n, args.freq) for f, n in zip(args.files, NAMES)]

    print(f"\nSet frequency: {args.freq:.2f} Hz")
    print(f"{'Wave':<10}{'Measured f (Hz)':>17}{'RMS error (%)':>16}{'Max harmonic error (dB)':>26}")
    for n, r in zip(NAMES, results):
        print(f"{n:<10}{r['f_meas']:>17.4f}{100 * r['rms_err']:>16.3f}{r['harm_err_db']:>26.3f}")

    print("\nHarmonic amplitudes relative to the fundamental (measured / ideal):")
    for n, r in zip(NAMES, results):
        pairs = "  ".join(f"{m:.3f}/{i:.3f}" for m, i in zip(r["h_rel"][:5], r["h_ideal"][:5]))
        print(f"  {n:<9} {pairs}")

    fig, axes = plt.subplots(1, 4, figsize=(3.5, 1.05), sharey=True)
    for ax, n, r in zip(axes, NAMES, results):
        ax.plot(r["phi"], r["ref"], color="0.7", linewidth=2.6, label="Ideal")
        ax.plot(r["phi"], r["cycle"], color="black", linewidth=0.8, label="Measured")
        ax.set_title(n, pad=3)
        ax.set_xlim(0, 1); ax.set_ylim(-1.2, 1.2)
        ax.set_xticks([0, 0.5, 1]); ax.set_xticklabels(["0", "0.5", "1"])
        ax.tick_params(length=2, pad=1, labelsize=6.5)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
    axes[0].set_yticks([-1, 0, 1])
    handles, labels = axes[0].get_legend_handles_labels()
    fig.supxlabel(r"Phase $\phi$", fontsize=7, y=0.02)
    fig.tight_layout(pad=0.2, w_pad=0.4)
    fig.legend(handles, labels, loc="lower center", ncol=2, fontsize=6.5, frameon=False,
               bbox_to_anchor=(0.5, 1.0), handlelength=2.0, columnspacing=1.5)
    fig.savefig(args.out + ".pdf", bbox_inches="tight")
    fig.savefig(args.out + ".png", dpi=300, bbox_inches="tight")
    print(f"\nSaved {args.out}.pdf and {args.out}.png")


if __name__ == "__main__":
    main()