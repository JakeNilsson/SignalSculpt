// PerfBenchmarks.cpp
//
// CPU benchmarks for SignalSculpt's audio engine (SignalGraph), run outside any host.
// Goes in Pamplejuce's benchmarks/ folder; it is built into the Benchmarks executable,
// never into the plugin, so there is nothing to strip out for a release.
//
// Build in Release (Debug timings are meaningless):
//   cmake -B Builds -DCMAKE_BUILD_TYPE=Release
//   cmake --build Builds --config Release --target Benchmarks
// Run only these tests (they are hidden from normal test runs by the [.perf] tag):
//   ./Builds/Benchmarks "[perf]"
// Results are written to perf_results.csv in the current directory.

#include <catch2/catch_test_macros.hpp>
#include <juce_audio_basics/juce_audio_basics.h>

// Adjust these paths to wherever the headers live relative to your source/ folder.
#include "../source/helpers/SignalGraph.h"
#include "../source/modules/waveDSP.h"
#include "../source/modules/envDSP.h"
#include "../source/modules/filterDSP.h"
#include "../source/modules/staticIO.h"

#include <algorithm>
#include <chrono>
#include <fstream>
#include <memory>
#include <string>
#include <utility>
#include <vector>
#include <cstdio>

namespace
{
    // ---------------------------------------------------------------------------------
    // PORTS: the only part you should need to edit. Replace the names marked "check"
    // with the real enum values from your module headers (the compiler will point
    // out any that don't exist).
    // ---------------------------------------------------------------------------------
    constexpr int staticOutPort = StaticIO::staticOut;   // output port of NoteIn / GateIn / AudIn
    constexpr int audOutInPort  = 0;                     // check: AudOut's input port
    constexpr int waveFreqIn    = WaveDSP::freqIn;       // check: Wave's frequency input
    constexpr int waveOutPort   = WaveDSP::waveOut;      // check: Wave's output
    constexpr int envGateIn     = EnvDSP::gateIn;        // check: Envelope's gate input
    constexpr int envOutPort    = EnvDSP::envOut;        // check: Envelope's output
    constexpr int filterSigIn   = FilterDSP::signalIn;
    constexpr int filterCutIn   = FilterDSP::cutIn;
    constexpr int filterOutPort = FilterDSP::filterOut;

    constexpr int noteInID = std::to_underlying (StaticIDs::NoteIn);
    constexpr int gateInID = std::to_underlying (StaticIDs::GateIn);
    constexpr int audOutID = std::to_underlying (StaticIDs::AudOut);

    using Clock = std::chrono::steady_clock;

    // How much of the patch each test builds. Each level adds one module to a voice:
    //   WaveOnly   NoteIn -> Wave -> AudOut
    //   WaveFilter NoteIn -> Wave -> Filter -> AudOut
    //   FullVoice  NoteIn -> Wave -> Filter -> AudOut, GateIn -> Envelope -> Filter cutoff
    enum class Patch { Empty, WaveOnly, WaveFilter, FullVoice };

    const char* patchName (Patch p)
    {
        switch (p)
        {
            case Patch::Empty:      return "empty";
            case Patch::WaveOnly:   return "wave";
            case Patch::WaveFilter: return "wave+filter";
            case Patch::FullVoice:  return "wave+filter+env";
        }
        return "?";
    }

    void link (SignalGraph& g, int src, int srcPort, int dst, int dstPort, double amount)
    {
        g.connect (src, srcPort, dst, dstPort);
        g.setModAmount (src, srcPort, dst, dstPort, amount);
    }

    // Builds `copies` independent voices of the given patch. With poly = true the
    // voices are driven by NoteIn/GateIn (all PortFrames channels); with poly = false
    // nothing polyphonic is connected, so every module runs a single channel.
    void buildPatch (SignalGraph& g, Patch patch, int copies, bool poly)
    {
        if (patch == Patch::Empty)
            return;

        for (int c = 0; c < copies; ++c)
        {
            const int wave = g.addModule (ModuleType::Wave);
            if (poly)
                link (g, noteInID, staticOutPort, wave, waveFreqIn, 1.0);

            int last = wave, lastPort = waveOutPort;

            if (patch == Patch::WaveFilter || patch == Patch::FullVoice)
            {
                const int filter = g.addModule (ModuleType::Filter);
                link (g, wave, waveOutPort, filter, filterSigIn, 1.0);
                last = filter;
                lastPort = filterOutPort;

                if (patch == Patch::FullVoice)
                {
                    const int env = g.addModule (ModuleType::Envelope);
                    if (poly)
                        link (g, gateInID, staticOutPort, env, envGateIn, 1.0);
                    link (g, env, envOutPort, filter, filterCutIn, 0.5);
                }
            }

            link (g, last, lastPort, audOutID, audOutInPort, 1.0 / copies);
        }
    }

    struct Timing
    {
        double medianUs, p99Us, maxUs;
    };

    // Times SignalGraph::process block by block. Only the process() call is timed.
    Timing timeGraph (SignalGraph& g, int blockSize, bool poly, int iterations)
    {
        juce::AudioBuffer<float> buffer (2, blockSize);
        juce::MidiBuffer noMidi;

        // Hold down one note per voice so every envelope is active and every
        // polyphonic channel is producing sound.
        juce::MidiBuffer notes;
        if (poly)
            for (int v = 0; v < PortFrames::maxChannels; ++v)
                notes.addEvent (juce::MidiMessage::noteOn (1, 48 + 3 * v, (juce::uint8) 100), 0);

        buffer.clear();
        g.process (buffer, notes);

        // Warm-up: caches, branch predictors, smoothers settling.
        for (int i = 0; i < 200; ++i)
        {
            buffer.clear();
            g.process (buffer, noMidi);
        }

        std::vector<double> times;
        times.reserve ((size_t) iterations);

        for (int i = 0; i < iterations; ++i)
        {
            buffer.clear();
            const auto t0 = Clock::now();
            g.process (buffer, noMidi);
            const auto t1 = Clock::now();
            times.push_back (std::chrono::duration<double, std::micro> (t1 - t0).count());
        }

        std::sort (times.begin(), times.end());
        const auto at = [&] (double q) { return times[(size_t) (q * (double) (times.size() - 1))]; };
        return { at (0.5), at (0.99), times.back() };
    }

    struct Row
    {
        std::string experiment;
        std::string patch;
        bool poly;
        int copies;
        int blockSize;
        double sampleRate;
        Timing t;
    };

    Row run (const std::string& experiment, Patch patch, int copies, bool poly,
             int blockSize, double sampleRate, double secondsOfAudio = 10.0)
    {
        auto g = std::make_unique<SignalGraph>();
        g->prepare (sampleRate);
        buildPatch (*g, patch, copies, poly);
        g->prepare (sampleRate);   // make sure every module (including new ones) is prepared

        const int iterations = std::max (200, (int) (secondsOfAudio * sampleRate / blockSize));
        return { experiment, patchName (patch), poly, copies, blockSize, sampleRate,
                 timeGraph (*g, blockSize, poly, iterations) };
    }

    void writeCsv (const std::vector<Row>& rows, const std::string& path)
    {
        std::ofstream out (path);
        out << "experiment,patch,poly,copies,block,fs,median_us,p99_us,max_us,"
               "budget_us,load_median_pct,load_p99_pct,ns_per_sample\n";

        for (const auto& r : rows)
        {
            const double budgetUs = 1e6 * r.blockSize / r.sampleRate;
            out << r.experiment << ',' << r.patch << ',' << (r.poly ? 1 : 0) << ','
                << r.copies << ',' << r.blockSize << ',' << r.sampleRate << ','
                << r.t.medianUs << ',' << r.t.p99Us << ',' << r.t.maxUs << ','
                << budgetUs << ','
                << 100.0 * r.t.medianUs / budgetUs << ','
                << 100.0 * r.t.p99Us / budgetUs << ','
                << 1000.0 * r.t.medianUs / r.blockSize << '\n';
        }
    }
}

TEST_CASE ("SignalSculpt CPU benchmarks", "[.perf]")
{
    constexpr double fs = 44100.0;
    constexpr int block = 512;
    std::vector<Row> rows;

    run ("warmup", Patch::FullVoice, 8, true, block, fs, 5.0);

    // 1. Per-module cost: build the voice up one module at a time. The difference
    //    between consecutive patches is the cost of the module that was added.
    for (bool poly : { false, true })
        for (auto patch : { Patch::Empty, Patch::WaveOnly, Patch::WaveFilter, Patch::FullVoice })
            rows.push_back (run ("modules", patch, 1, poly, block, fs));

    // 2. Scaling: N independent copies of a full voice. Should grow linearly with N.
    for (bool poly : { false, true })
        for (int n : { 1, 2, 4, 8, 16, 32 })
            rows.push_back (run ("scaling", Patch::FullVoice, n, poly, block, fs));

    // 3. Block size: the engine runs per sample, so cost per sample should barely
    //    depend on the host's block size.
    for (int b : { 32, 64, 128, 256, 512, 1024, 2048 })
        rows.push_back (run ("blocksize", Patch::FullVoice, 4, true, b, fs));

    // 4. Sample rate: cost per second of audio should scale with the sample rate.
    for (double rate : { 44100.0, 48000.0, 88200.0, 96000.0 })
        rows.push_back (run ("samplerate", Patch::FullVoice, 4, true, block, rate));

    writeCsv (rows, "perf_results.csv");
    SUCCEED ("Wrote perf_results.csv");
}

TEST_CASE ("Filter channel scaling", "[.perf]")
{
    juce::ScopedNoDenormals noDenormals;

    for (int ch : { 1, 2, 4, 8 })
    {
        FilterDSP filter (44100.0, 999);

        // A source we control completely: exactly `ch` channels of signal
        PortFrames src;
        src.numChannels = ch;
        for (int c = 0; c < ch; ++c)
            src.channels[c] = { .left = 0.1f, .right = -0.1f };

        filter.setInput (FilterDSP::signalIn, &src, 1.0);

        for (int i = 0; i < 44100; ++i)          // warm-up: 1 s
            filter.process();

        constexpr int n = 441000;                // 10 s of audio
        const auto t0 = Clock::now();
        for (int i = 0; i < n; ++i)
        {
            const float x = (i & 1) ? 0.1f : -0.1f;   // keep the input changing
            for (int c = 0; c < ch; ++c)
                src.channels[c] = { .left = x, .right = -x };
            filter.process();
        }
        const auto t1 = Clock::now();

        const double ns = std::chrono::duration<double, std::nano> (t1 - t0).count() / n;
        std::printf ("Filter, %d channel(s): %.1f ns/sample, outputChannels = %d\n",
                     ch, ns, filter.getOutputChannels());
    }
}