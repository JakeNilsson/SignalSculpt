"""
Verify the Filter module's frequency response against the TPT state-variable filter theory.

Step 1 - make the test noise (10 s of white noise, 32-bit float WAV):
    python3 verify_filter.py make-noise --fs 44100

Step 2 - in the host: put noise.wav on a track, insert SignalSculpt as an effect,
    patch AUD in -> Filter signal input, Filter output -> AUD out, mix 100 %.
    Render three times with blend at 0 (low-pass), 0.5 (band-pass), and 1 (high-pass).

Step 3 - analyse (cutoff in Hz and resonance as shown on the knobs):
    python3 verify_filter.py analyse noise.wav lp.wav bp.wav hp.wav --cutoff 1000 --q 2

Outputs:
    filter_verification.pdf / .png  - measured responses overlaid on theory
    printed table                   - fitted cutoff and Q, peak gain, deviation in dB, latency
"""
import argparse
import numpy as np
import matplotlib.pyplot as plt
from scipy.io import wavfile
from scipy.signal import csd, welch
from scipy.optimize import least_squares

plt.rcParams.update({"font.family": "STIXGeneral", "mathtext.fontset": "stix", "font.size": 8})

TYPES = ["Low-pass", "Band-pass", "High-pass"]


# ---------------------------------------------------------------- theory
def response_db(f, fs, fc, q, kind):
    """Magnitude response (dB) of JUCE's TPT state-variable filter outputs."""
    w = np.tan(np.pi * f / fs) / np.tan(np.pi * fc / fs)
    D = (1 - w**2) + 1j * w / q
    H = {"Low-pass": 1 / D, "Band-pass": 1j * w / D, "High-pass": -(w**2) / D}[kind]
    return 20 * np.log10(np.maximum(np.abs(H), 1e-12))


# ---------------------------------------------------------------- helpers
def load_mono(path):
    fs, x = wavfile.read(path)
    if x.dtype.kind == "i":
        x = x / float(np.iinfo(x.dtype).max)
    x = x.astype(np.float64)
    if x.ndim > 1:
        x = x[:, 0]
    return fs, x


def make_noise(args):
    rng = np.random.default_rng(12345)
    n = int(args.seconds * args.fs)
    noise = (0.1 * rng.standard_normal(n)).astype(np.float32)     # about -20 dBFS RMS
    wavfile.write(args.out, args.fs, np.stack([noise, noise], axis=1))
    print(f"Wrote {args.out}: {args.seconds:.0f} s of white noise at {args.fs} Hz")


def complex_theory(f, fs, fc, q, kind):
    w = np.tan(np.pi * f / fs) / np.tan(np.pi * fc / fs)
    D = (1 - w**2) + 1j * w / q
    return {"Low-pass": 1 / D, "Band-pass": 1j * w / D, "High-pass": -(w**2) / D}[kind]


def measured_response(x, y, fs, nperseg=8192):
    """H1 estimate Pxy / Pxx (complex). A small latency only rotates the phase."""
    f, pxy = csd(x, y, fs=fs, nperseg=nperseg)
    _, pxx = welch(x, fs=fs, nperseg=nperseg)
    return f, pxy / pxx


def latency_samples(f, H_meas, H_model, fs, band):
    """Extra delay beyond the filter itself, from the slope of the phase difference."""
    phase = np.unwrap(np.angle(H_meas[band] / H_model[band]))
    slope = np.polyfit(f[band], phase, 1)[0]           # radians per Hz
    return -slope * fs / (2 * np.pi)


def fit_cutoff_q(f, mag_db, fs, kind, fc0, q0, band):
    """Least-squares fit of cutoff and Q to the measured response (in dB)."""
    def resid(p):
        return response_db(f[band], fs, np.exp(p[0]), np.exp(p[1]), kind) - mag_db[band]
    sol = least_squares(resid, x0=[np.log(fc0), np.log(q0)])
    return np.exp(sol.x[0]), np.exp(sol.x[1])


# ---------------------------------------------------------------- analysis
def analyse(args):
    fs, x = load_mono(args.noise)
    skip = int(0.25 * fs)

    # Measure all three outputs (complex responses)
    raw = []
    for path, kind in zip([args.lp, args.bp, args.hp], TYPES):
        fs_y, y = load_mono(path)
        if fs_y != fs:
            raise SystemExit(f"{path} is {fs_y} Hz but the noise is {fs} Hz")
        n = min(len(x), len(y))
        f, H = measured_response(x[skip:n], y[skip:n], fs)
        raw.append((kind, H))

    # Host gain (fader / pan law), from the low-pass output's flat region below cutoff/10,
    # where the filter itself has a gain of exactly 0 dB
    lp_H = raw[0][1]
    flat = (f >= 20) & (f <= args.cutoff / 10)
    host_gain = np.median(np.abs(lp_H[flat])) if flat.sum() > 3 else 1.0

    results = []
    for kind, H in raw:
        H = H / host_gain
        mag = 20 * np.log10(np.maximum(np.abs(H), 1e-12))
        theory = response_db(f, fs, args.cutoff, args.q, kind)

        # Compare only where the signal is well above the noise floor and inside 20 Hz-20 kHz
        band = (f >= 20) & (f <= 20000) & (theory > -40)
        fc_fit, q_fit = fit_cutoff_q(f, mag, fs, kind, args.cutoff, args.q, band)
        fitted = response_db(f, fs, fc_fit, q_fit, kind)
        delay = latency_samples(f, H, complex_theory(f, fs, fc_fit, q_fit, kind), fs, band)

        rms_set = np.sqrt(np.mean((mag[band] - theory[band]) ** 2))
        rms_fit = np.sqrt(np.mean((mag[band] - fitted[band]) ** 2))
        peak_db = np.interp(fc_fit, f, mag)

        results.append(dict(kind=kind, f=f, mag=mag, theory=theory, delay=delay,
                            fc_fit=fc_fit, q_fit=q_fit, peak_db=peak_db,
                            rms_set=rms_set, rms_fit=rms_fit))

    print(f"\nSample rate: {fs} Hz   knob settings: cutoff {args.cutoff:.1f} Hz, Q {args.q:.3f}")
    print(f"Host gain removed: {20 * np.log10(host_gain):+.2f} dB (should be near 0 with faders at 0 dB)")
    print(f"{'Output':<11}{'Fitted fc (Hz)':>15}{'Fitted Q':>10}{'Gain at fc (dB)':>17}"
          f"{'RMS vs knobs (dB)':>19}{'RMS vs fit (dB)':>17}{'Latency':>9}")
    for r in results:
        print(f"{r['kind']:<11}{r['fc_fit']:>15.1f}{r['q_fit']:>10.3f}{r['peak_db']:>17.2f}"
              f"{r['rms_set']:>19.3f}{r['rms_fit']:>17.3f}{r['delay']:>6.1f} smp")
    print(f"(Theory: gain at the cutoff = 20*log10(Q) = {20 * np.log10(args.q):.2f} dB for all three)")

    # Plot: one panel per output, theory (knob settings) in grey, measurement in black
    fig, axes = plt.subplots(1, 3, figsize=(3.5, 1.35), sharey=True)
    for ax, r in zip(axes, results):
        keep = (r["f"] >= 20) & (r["f"] <= 20000)
        ax.semilogx(r["f"][keep], r["theory"][keep], color="0.7", linewidth=2.6, label="Theory")
        ax.semilogx(r["f"][keep], r["mag"][keep], color="black", linewidth=0.7, label="Measured")
        ax.set_title(r["kind"], pad=3)
        ax.set_xlim(20, 20000); ax.set_ylim(-42, 12)
        ax.set_xticks([100, 1000, 10000]); ax.set_xticklabels(["100", "1k", "10k"])
        ax.tick_params(length=2, pad=1, labelsize=6.5)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
    axes[0].set_yticks([-36, -24, -12, 0, 12])
    axes[0].set_ylabel("Gain (dB)", fontsize=7)
    fig.supxlabel("Frequency (Hz)", fontsize=7, y=0.02)
    fig.tight_layout(pad=0.2, w_pad=0.4)
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="lower center", ncol=2, fontsize=6.5, frameon=False,
               bbox_to_anchor=(0.5, 1.0), handlelength=2.0, columnspacing=1.5)
    fig.savefig(args.out + ".pdf", bbox_inches="tight")
    fig.savefig(args.out + ".png", dpi=300, bbox_inches="tight")
    print(f"\nSaved {args.out}.pdf and {args.out}.png")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)

    m = sub.add_parser("make-noise", help="write a white-noise test file")
    m.add_argument("--fs", type=int, default=44100)
    m.add_argument("--seconds", type=float, default=10.0)
    m.add_argument("--out", default="noise.wav")

    a = sub.add_parser("analyse", help="measure the filter responses")
    a.add_argument("noise"); a.add_argument("lp"); a.add_argument("bp"); a.add_argument("hp")
    a.add_argument("--cutoff", type=float, required=True, help="cutoff shown on the knob (Hz)")
    a.add_argument("--q", type=float, required=True, help="resonance shown on the knob")
    a.add_argument("--out", default="filter_verification")

    args = ap.parse_args()
    make_noise(args) if args.cmd == "make-noise" else analyse(args)


if __name__ == "__main__":
    main()