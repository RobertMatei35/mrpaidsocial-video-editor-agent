#!/usr/bin/env python3
"""Join spans from separately downloaded segments into ONE segment a clip plan can use, for a clip
made of far-apart parts of an episode (a setup at minute 20, its payoff at minute 85).

usage: python join_segs.py <project-dir> <joinNN> <seg>:<a>-<b> <seg>:<a>-<b> [...]
                           [--pad 0.3] [--offset <seg>=<episode - segment s> ...]
                           [--out-of-order "who approved it and why the meaning holds"]

  <seg>:<a>-<b>   a span in EPISODE seconds (as clip-selection's candidates.json gives it) and the
                  downloaded segment in source/ that holds it, in the speaker's order
  --pad           seconds kept before a and after b (silence the build's pause removal shrinks)
  --offset        a known episode - segment offset (from a clip's build log); otherwise it is fitted
                  by running whisper on the first 60 s of the segment against the caption words
  --out-of-order  spans may play in another order than spoken. Only with the reviewer's yes for that clip;
                  the reason is kept in the join record

Writes, in <project>/source/:
  <joinNN>.mkv            the spans back to back: H.264 CRF 12 (visually lossless at 4K), FLAC audio
                          with a 10 ms fade either side of each join so no click
  <joinNN>-words.json     the caption words inside the spans on the joined timeline ({t, w}, as
                          yt_words.py writes them): give it to the plan as caption_words
  <joinNN>.mkv.join.json  the sections (segment, offset, episode span, joined span) and the joins

The joined file is then an ordinary segment: audio16.wav + whisper, analyze_seg.py, track_faces.py
and plan.json (seg "<joinNN>.mkv", caption_words "source/<joinNN>-words.json") work unchanged; the
fitted offset comes out near 0. build_clip.py refuses a join inside the body that no insert covers:
hide every join under a cutaway or B-roll."""
import json, math, os, subprocess, sys, tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_clip as bc  # probe_video, fit_offset


def fit(seg, words, tmp):
    """Episode - segment offset from whisper on the segment's first 60 s (build_clip's fitter)."""
    wav, d = tmp / f"{seg.stem}.wav", tmp / seg.stem
    d.mkdir(exist_ok=True)
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(seg), "-t", "60", "-vn",
                    "-af", "aresample=async=1:first_pts=0", "-ac", "1", "-ar", "16000", str(wav)], check=True)
    cli, model = os.environ.get("WHISPER_CLI"), os.environ.get("WHISPER_MODEL")
    if not cli or not model:
        raise SystemExit("WHISPER_CLI / WHISPER_MODEL are not set: pass --offset <seg>=<s> instead")
    subprocess.run([cli, "-m", model, "-f", str(wav), "-ml", "1", "-sow", "-ojf", "-of", str(d / "words")],
                   check=True, capture_output=True)
    off, n = bc.fit_offset(d, words)
    if n < 20:
        raise SystemExit(f"{seg.name}: only {n} words matched; pass --offset {seg.name}=<s>")
    return off, n


def main():
    argv = sys.argv[1:]
    opts, spans, i = {"--offset": []}, [], 0
    while i < len(argv):
        a = argv[i]
        if a == "--offset": opts["--offset"].append(argv[i + 1]); i += 2
        elif a.startswith("--"): opts[a] = argv[i + 1]; i += 2
        else: spans.append(a); i += 1
    if len(spans) < 3:
        raise SystemExit(__doc__)
    root, name, spans = Path(spans[0]).resolve(), spans[1], spans[2:]
    if len(spans) < 2:
        raise SystemExit("give at least two spans: one span needs no join")
    pad = float(opts.get("--pad", 0.3))
    known = {k: float(v) for k, v in (o.split("=") for o in opts["--offset"])}
    words = json.loads((root / "source" / "auto-words.json").read_text(encoding="utf-8"))
    secs = []
    for s in spans:
        seg, rng = s.rsplit(":", 1)
        a, b = (float(x) for x in rng.split("-"))
        if not a < b: raise SystemExit(f"{s}: empty span")
        secs.append({"seg": seg, "episode": [a, b]})
    for x, y in zip(secs, secs[1:]):
        if y["episode"][0] < x["episode"][1]:
            if y["episode"][1] <= x["episode"][0] and opts.get("--out-of-order", "").strip():
                continue
            raise SystemExit("spans overlap or are out of the speaker's order (a reviewer-approved exception: "
                             "--out-of-order \"reason\")")
    probes = {}
    with tempfile.TemporaryDirectory() as td:
        for s in secs:
            path = root / "source" / s["seg"]
            if not path.exists(): raise SystemExit(f"segment not found: {path}")
            if s["seg"] not in probes:
                w, h, fps = bc.probe_video(path)
                dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of",
                                            "csv=p=0", str(path)], capture_output=True, text=True, check=True).stdout)
                # a section download's video can start later than its audio (it starts at a keyframe):
                # the cut must start both on the same real frame, so keep the video's first timestamp
                vstart = float(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                               "stream=start_time", "-of", "csv=p=0", str(path)],
                                              capture_output=True, text=True, check=True).stdout.strip() or 0)
                if s["seg"] in known:
                    off, how = known[s["seg"]], "given"
                else:
                    off, n = fit(path, words, Path(td)); how = f"fitted from {n} words"
                probes[s["seg"]] = (w, h, fps, dur, off, vstart)
                print(f"{s['seg']}: {w}x{h} @ {fps} fps, {dur:.1f} s, video from {vstart:.3f} s, offset {off:.3f} ({how})")
    shapes = {p[:3] for p in probes.values()}
    if len(shapes) > 1:
        raise SystemExit(f"segments differ in size or frame rate: {shapes}")
    w, h, fps = shapes.pop()
    t, inputs, chains = 0.0, [], []
    for k, s in enumerate(secs):
        _, _, _, dur, off, vstart = probes[s["seg"]]
        a, b = s["episode"]
        s0, s1 = a - off - pad, b - off + pad
        if s0 < 0 or s1 > dur:
            raise SystemExit(f"{s['seg']}: span {a}-{b} needs segment {s0:.2f}-{s1:.2f} s but the file runs "
                             f"0-{dur:.2f} s; download a wider section")
        f = float(fps)
        s0 = vstart + math.ceil(round((s0 - vstart) * f, 6)) / f  # the first real frame at or after the span start
        n = int(round((s1 - s0) * f))  # whole frames, so the sections concatenate without drift
        d = n / f
        if s0 + d > dur:
            raise SystemExit(f"{s['seg']}: the span runs past the end of the file; download a wider section")
        s.update(offset=round(off, 3), segment=[round(s0, 4), round(s0 + d, 4)], joined=[round(t, 4), round(t + d, 4)])
        # seek early and keep the file's own timestamps (-copyts): picture and sound are cut on one clock
        inputs += ["-ss", f"{max(0.0, s0 - 2):.3f}", "-i", str(root / "source" / s["seg"])]
        fade_in = "" if k == 0 else ",afade=t=in:d=0.01"
        fade_out = "" if k == len(secs) - 1 else f",afade=t=out:st={d - 0.01:.4f}:d=0.01"
        # half a frame of tolerance on the picture (millisecond timestamps), the sound cut exactly
        chains.append(f"[{k}:v]trim=start={s0 - 0.5 / f:.6f}:end={s0 + (n - 0.5) / f:.6f},setpts=PTS-STARTPTS[v{k}];"
                      f"[{k}:a]atrim=start={s0:.6f}:end={s0 + d:.6f},asetpts=PTS-STARTPTS,"
                      f"aresample=48000{fade_in}{fade_out}[a{k}]")
        t += d
    graph = ";".join(chains) + ";" + "".join(f"[v{k}][a{k}]" for k in range(len(secs))) + \
        f"concat=n={len(secs)}:v=1:a=1[v][a]"
    out = root / "source" / f"{name}.mkv"
    if out.exists():
        raise SystemExit(f"{out} exists: joined segments are never overwritten, pick a new name")
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-copyts", *inputs, "-filter_complex", graph, "-map", "[v]",
                    "-map", "[a]", "-c:v", "libx264", "-crf", "12", "-preset", "medium", "-pix_fmt", "yuv420p",
                    "-r", str(fps), "-c:a", "flac", str(out)], check=True)
    # caption words onto the joined timeline: joined = section start + (episode - offset - segment start)
    jw = []
    for s in secs:
        off, (s0, s1), (j0, _) = s["offset"], s["segment"], s["joined"]
        jw += [{"t": round(j0 + x["t"] - off - s0, 3), "w": x["w"]} for x in words if s0 <= x["t"] - off < s1]
    (root / "source" / f"{name}-words.json").write_text(json.dumps(jw), encoding="utf-8")
    side = {"sections": secs, "joins": [s["joined"][0] for s in secs[1:]], "pad": pad, "fps": str(fps),
            "words": f"source/{name}-words.json"}
    if opts.get("--out-of-order"):
        side["out_of_order"] = opts["--out-of-order"]
    (root / "source" / f"{name}.mkv.join.json").write_text(json.dumps(side, indent=1), encoding="utf-8")
    got = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                str(out)], capture_output=True, text=True, check=True).stdout)
    print(f"{out.name}: {got:.2f} s (expected {t:.2f}); joins at " + ", ".join(f"{j:.3f}" for j in side["joins"])
          + f" s; {len(jw)} caption words")
    for s in secs:
        print(f"  {s['seg']} episode {s['episode'][0]}-{s['episode'][1]} -> segment {s['segment'][0]}-"
              f"{s['segment'][1]} -> joined {s['joined'][0]}-{s['joined'][1]}")


if __name__ == "__main__":
    main()
