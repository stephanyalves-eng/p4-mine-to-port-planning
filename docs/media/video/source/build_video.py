"""Render the Mine-to-Port Planning portfolio video (1920x1080, 30 fps, H.264 + AAC).

Run from the repository root:

    python docs/media/video/source/build_video.py            # full render
    python docs/media/video/source/build_video.py --stills   # key frames only, as PNG, for review

Inputs: narration.json (script); the result tables in reports/tables and dashboard/data (every
chart and figure on screen is read from them, and the spoken figures are checked against them);
data/network.yaml (grades and links of the fictional network); the dashboard captures
(dashboard/powerbi/screenshots), two analysis figures (reports/figures) and the hero photo;
assets/sa-monogram-1024.png (SA monogram).

Narration: for each scene, narration/scene_<id>.mp3 with its character timings is used when
present (ElevenLabs take). Otherwise a draft clip per cue is made with the Windows System.Speech
voice named by --draft-voice. Timing, subtitles and motion follow the takes.

Needs: Python 3.11+, Pillow, numpy, pandas, imageio-ffmpeg; IBM Plex Sans, IBM Plex Mono and
Newsreader installed (Windows font folders are searched). PyYAML and PuLP are not needed: the
video reads the tables the project already generated.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import wave
from dataclasses import dataclass, field
from pathlib import Path

import imageio_ffmpeg
import numpy as np
import pandas as pd
from PIL import Image, ImageDraw, ImageFont

SRC = Path(__file__).resolve().parent
OUT = SRC.parent
ROOT = SRC.parents[3]
SHOTS = ROOT / "dashboard" / "powerbi" / "screenshots"
FIGS = ROOT / "reports" / "figures"
HERO = ROOT / "dashboard" / "powerbi" / "assets" / "brand" / "home-hero.jpg"
DATA = ROOT / "dashboard" / "data"
TABLES = ROOT / "reports" / "tables"
NETWORK = ROOT / "data" / "network.yaml"
CACHE = SRC / ".cache"
NARR = SRC / "narration"
FF = imageio_ffmpeg.get_ffmpeg_exe()

W, H, FPS, SR = 1920, 1080, 30, 48000
NAME = "mine-to-port-planning-portfolio"
PROJECT = "Mine-to-Port Planning"

# SA Design System 2.0 (brief values; text, muted and grid from the design system tokens)
FOREST, SAGE, IVORY, BRONZE = "#06402B", "#8FAF9E", "#F6F3E8", "#C97A3A"
TEXT, MUTED, GRID, APPBG = "#2B2F2E", "#4F615A", "#E2DCCB", "#FBF9F4"
MINUS = "−"

# timing (seconds)
LEAD, GAP, TAIL, XFADE = 0.4, 0.25, 0.45, 0.4
# narration clean-up: rumble high-pass at 80 Hz, light non-local-means denoise (removes the
# clone's mic hiss in pauses without dulling speech), loudness to -16 LUFS. The denoiser is
# ffmpeg's anlmdn (s=0.0005, p=0.002, r=0.006, m=15) reimplemented in numpy (`nlmeans`), because
# anlmdn in the bundled ffmpeg 9.0.2 crashes intermittently with heap corruption on Windows.
NLM = {"s": 0.0005, "p": 0.002, "r": 0.006, "m": 15.0}


# ----------------------------------------------------------------------------- helpers
def hexrgb(h: str | tuple) -> tuple[int, int, int]:
    if isinstance(h, tuple):
        return h  # type: ignore[return-value]
    h = h.lstrip("#")
    return tuple(int(h[i : i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


def mix(c1: str | tuple, c2: str | tuple, a: float) -> tuple[int, int, int]:
    """Colour c1 blended over c2 with opacity a."""
    a = max(0.0, min(1.0, a))
    x, y = hexrgb(c1), hexrgb(c2)
    return tuple(round(y[i] + (x[i] - y[i]) * a) for i in range(3))  # type: ignore[return-value]


def ease(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return t * t * t * (t * (6 * t - 15) + 10)  # smootherstep


def fade(t: float, t0: float, dur: float = 0.45) -> float:
    return ease((t - t0) / dur)


def lerp(a: float, b: float, e: float) -> float:
    return a + (b - a) * e


def ffpipe(args: list, data: np.ndarray | None) -> bytes:
    """Run ffmpeg with mono float32 PCM on stdin (when data is given) or stdout (when not)."""
    cmd = [FF, "-y", "-hide_banner", "-loglevel", "error"]
    if data is not None:
        cmd += ["-f", "f32le", "-ar", str(SR), "-ac", "1", "-i", "-", *map(str, args)]
        stdin = data.astype(np.float32).tobytes()
    else:
        cmd += [*map(str, args), "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"]
        stdin = None
    return subprocess.run(cmd, input=stdin, capture_output=True, check=True).stdout


def nlmeans(
    x: np.ndarray,
    s: float = NLM["s"],
    p: float = NLM["p"],
    r: float = NLM["r"],
    m: float = NLM["m"],
) -> np.ndarray:
    """Audio non-local means, as ffmpeg's anlmdn computes it (libavfilter/af_anlmdn.c).

    Each sample becomes a weighted mean of the samples within +/- r seconds whose surrounding
    patch (+/- p seconds) is similar: weight exp(-ssd * sw), sw = 65536 / (4K + 2) / sqrt(s),
    dropped when ssd * sw >= m. Checked against anlmdn's own output on the FlowForge narration:
    correlation 0.99999, residual -52 dB, same pause noise (anlmdn adds an 8 ms delay, this
    does not).
    """
    k, srch = round(p * SR), round(r * SR)
    sw = (65536.0 / (4 * k + 2)) / math.sqrt(s)
    pad = k + srch
    xp = np.concatenate([np.zeros(pad), x.astype(np.float64), np.zeros(pad)])
    n = len(xp)
    num, den = xp.copy(), np.ones(n)
    for d in range(1, srch + 1):
        c = np.concatenate([[0.0], np.cumsum((xp[: n - d] - xp[d:]) ** 2)])
        i = np.arange(k, n - d - k)
        w = np.zeros(n - d)
        ssd = (c[i + k + 1] - c[i - k]) * sw
        w[k : n - d - k] = np.where(ssd < m, np.exp(-np.minimum(ssd, m)), 0.0)
        num[: n - d] += w * xp[d:]
        den[: n - d] += w
        num[d:] += w * xp[: n - d]
        den[d:] += w
    return (num / den)[pad : pad + len(x)].astype(np.float32)


def ffrun(*args: object) -> None:
    subprocess.run([FF, "-y", "-hide_banner", "-loglevel", "error", *map(str, args)], check=True)


_FONT_DIRS = [
    Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "Windows" / "Fonts",
    Path("C:/Windows/Fonts"),
    Path.home() / ".fonts",
    Path("/usr/share/fonts"),
    Path("/Library/Fonts"),
]
_font_cache: dict[tuple[str, int], ImageFont.FreeTypeFont] = {}


def font(file: str, size: int) -> ImageFont.FreeTypeFont:
    key = (file, size)
    if key not in _font_cache:
        for d in _FONT_DIRS:
            hits = list(d.rglob(file)) if d.is_dir() else []
            if hits:
                _font_cache[key] = ImageFont.truetype(str(hits[0]), size)
                break
        else:
            sys.exit(f"Font {file} not found; install IBM Plex Sans/Mono and Newsreader.")
    return _font_cache[key]


def serif(s: int) -> ImageFont.FreeTypeFont:
    return font("Newsreader-Medium.ttf", s)


def serif_i(s: int) -> ImageFont.FreeTypeFont:
    return font("Newsreader-Italic.ttf", s)


def sans(s: int) -> ImageFont.FreeTypeFont:
    return font("IBMPlexSans-Regular.ttf", s)


def sans_m(s: int) -> ImageFont.FreeTypeFont:
    return font("IBMPlexSans-Medium.ttf", s)


def sans_sb(s: int) -> ImageFont.FreeTypeFont:
    return font("IBMPlexSans-SemiBold.ttf", s)


def mono(s: int) -> ImageFont.FreeTypeFont:
    return font("IBMPlexMono-Regular.ttf", s)


def mono_m(s: int) -> ImageFont.FreeTypeFont:
    return font("IBMPlexMono-Medium.ttf", s)


def wrap(text: str, f: ImageFont.FreeTypeFont, width: int) -> list[str]:
    lines, cur = [], ""
    for w in text.split():
        trial = f"{cur} {w}".strip()
        if f.getlength(trial) <= width or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def tracked(d: ImageDraw.ImageDraw, xy, text, f, fill, track=0.12, anchor="l"):
    """Letter-spaced text (mono kickers). anchor: l, m or r on the x axis; y is the top."""
    x, y = xy
    total = sum(f.getlength(c) for c in text) + track * f.size * (len(text) - 1)
    x = x - total / 2 if anchor == "m" else x - total if anchor == "r" else x
    for c in text:
        d.text((x, y), c, font=f, fill=fill)
        x += f.getlength(c) + track * f.size
    return total


# ----------------------------------------------------------------------------- data
@dataclass
class Node:
    id: str
    kind: str  # Mine, Plant, Railway, Port
    cap_year: float  # Mt per year
    fe: float | None = None
    feeds: list[str] = field(default_factory=list)
    cap_month: float = 0.0  # base-month plan (dashboard/data/sop_capacity_plan.csv)
    plan_month: float = 0.0
    util: float = 0.0
    shadow: float = 0.0

    @property
    def label(self) -> str:
        return "Railway" if self.kind == "Railway" else f"{self.kind} {self.id}"


@dataclass
class Facts:
    nodes: dict[str, Node]
    target_year: float
    guidance: dict
    annual: dict
    n_quarters: int
    lp: dict
    shadow: pd.Series  # capacity constraint duals, base month (lp_base.json)
    inv: dict
    rel: dict
    age: dict
    fleet: dict
    truth: dict
    n_trucks: int
    n_records: int

    def kind(self, k: str) -> list[Node]:
        return [n for n in self.nodes.values() if n.kind == k]

    def step(self, label: str) -> dict:
        return next(s for s in self.inv["steps"] if s["label"] == label)


def parse_network() -> dict[str, Node]:
    """The few fields of data/network.yaml the video needs (flow mappings, one per line)."""
    txt = NETWORK.read_text(encoding="utf-8")
    nodes: dict[str, Node] = {}
    for m in re.finditer(r"^  (M\d): \{capacity: ([\d.]+), fe: ([\d.]+)", txt, re.M):
        nodes[m[1]] = Node(m[1], "Mine", float(m[2]), float(m[3]))
    for m in re.finditer(r"^  (P\d): \{capacity: ([\d.]+).*feeds_from: \[([^\]]+)\]", txt, re.M):
        nodes[m[1]] = Node(m[1], "Plant", float(m[2]), feeds=[x.strip() for x in m[3].split(",")])
    rail = re.search(r"^railway:\n  capacity: ([\d.]+)", txt, re.M)
    nodes["Railway"] = Node("Railway", "Railway", float(rail[1]))
    for m in re.finditer(r"^  (PO\d): \{capacity: ([\d.]+)", txt, re.M):
        nodes[m[1]] = Node(m[1], "Port", float(m[2]))
    return nodes


def load_facts() -> Facts:
    js = lambda n: json.loads((TABLES / n).read_text(encoding="utf-8"))  # noqa: E731
    nodes = parse_network()
    plan = pd.read_csv(DATA / "sop_capacity_plan.csv")
    for r in plan[plan.key == "base"].itertuples():
        if r.node in nodes:
            n = nodes[r.node]
            n.cap_month, n.plan_month = r.capacity_mt_month, r.plan_mt_month
            n.util, n.shadow = r.utilization_pct / 100, r.shadow_usd_t
    lp, cal = js("lp_base.json"), js("calibration.json")
    fails = pd.read_csv(ROOT / "data" / "fleet_failures.csv")
    sp = lp["shadow_prices"]
    shadow = pd.Series({k: v for k, v in sp.items() if k.split()[0] in ("mine", "port", "rail")})
    return Facts(
        nodes=nodes,
        target_year=js("network.json")["target_mt_per_year"],
        guidance=cal["guidance_2026_mt"],
        annual=cal["annual_mt"],
        n_quarters=cal["n_quarters"],
        lp=lp,
        shadow=shadow.sort_values(ascending=False),
        inv=js("investment.json"),
        rel=js("reliability.json"),
        age=js("age_replacement.json"),
        fleet=js("fleet_lp.json"),
        truth=json.loads((ROOT / "data" / "fleet_truth.json").read_text(encoding="utf-8")),
        n_trucks=fails.truck.nunique(),
        n_records=len(fails),
    )


M1_ALONE, PACKAGE, PORT_STEP = "M1 +6 Mt/year", "M1 +6 and rail +6 Mt/year", "Port PO1 +30 Mt/year"


def check_narration(f: Facts) -> None:
    """The narration states these figures in words; stop if the data no longer supports them."""
    mines, rail = f.kind("Mine"), f.nodes["Railway"]
    top = f.shadow.index[0]
    alone, pkg = f.step(M1_ALONE), f.step(PACKAGE)
    curve = pd.DataFrame(f.fleet["curve"])
    full = curve[curve.shipped_mt_month >= rail.cap_month - 1e-3]
    checks = {
        "three mines, two plants, a railway and two ports": (
            len(mines),
            len(f.kind("Plant")),
            len(f.kind("Railway")),
            len(f.kind("Port")),
        )
        == (3, 2, 1, 2),
        "at Vale's public scale (target = guidance midpoint)": f.target_year == f.guidance["mid"],
        "truck fleet data is synthetic (generator truth with a seed)": "seed" in f.truth
        and f.n_trucks == f.truth["n_trucks"],
        "LP solved to optimality": f.lp["status"] == "Optimal",
        "iron grade limits are binding": f.lp["shadow_prices"]["blend fines"] != 0,
        "Weibull shape above 1 (wear-out), CI holds the true value": f.rel["beta"] > 1
        and f.rel["beta_ci95"][0] <= f.truth["beta"] <= f.rel["beta_ci95"][1],
        "high-grade ore binds first": top == "mine M1"
        and f.nodes["M1"].fe == max(n.fe for n in mines),
        "about seventy dollars at mine M1": round(f.shadow["mine M1"]) == 70,
        "at the port, two": round(f.shadow["port PO1"], 1) == 2.0 and f.shadow["port PO2"] == 0,
        "railway not binding in the base month (on screen)": f.shadow["rail"] == 0,
        "M1 alone stalls once the railway fills": abs(
            alone["shipped_mt_year_change"] - f.inv["base_rail_slack_mt_year"]
        )
        < 1e-6
        and alone["rail_shadow_usd_t"] > 0,
        "six million tonnes to both: about 35 million a month": round(
            pkg["margin_change_usd_m_month"]
        )
        == 35,
        "each point of availability: about 13 million a month": round(
            f.fleet["value_per_point_usd_m_month"]
        )
        == 13,
        "until the railway fills (curve flattens at rail capacity)": len(full) > 0
        and round(full.availability.min(), 2) == 0.92,
        "port step adds 5.0 a month (on screen)": round(
            f.step(PORT_STEP)["margin_change_usd_m_month"], 1
        )
        == 5.0,
        "preventive interval 134 h, 22% cheaper (on screen)": round(f.age["interval_h"]) == 134
        and round(f.age["saving_pct"]) == 22,
    }
    bad = [k for k, ok in checks.items() if not ok]
    if bad:
        sys.exit(f"Narration no longer matches the data: {bad}")
    print(f"narration figures verified against the data ({len(checks)} checks)")


# ----------------------------------------------------------------------------- audio
def draft_tts(text: str, voice: str, rate: int) -> Path:
    key = hashlib.sha1(f"{voice}|{rate}|{text}".encode()).hexdigest()[:16]
    out = CACHE / f"tts_{key}.wav"
    if out.exists():
        return out
    CACHE.mkdir(exist_ok=True)
    txt = CACHE / f"tts_{key}.txt"
    txt.write_text(text, encoding="utf-8")
    ps = (
        "Add-Type -AssemblyName System.Speech;"
        "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer;"
        f"$s.SelectVoice('{voice}');$s.Rate={rate};"
        f"$s.SetOutputToWaveFile('{out}');"
        f"$s.Speak([IO.File]::ReadAllText('{txt}'));$s.Dispose()"
    )
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True)
    return out


def decode(path: Path) -> np.ndarray:
    """Decode any audio file to 48 kHz mono float32 (cached)."""
    key = hashlib.sha1(f"{path}|{path.stat().st_mtime_ns}".encode()).hexdigest()[:16]
    wav = CACHE / f"pcm_{key}.wav"
    if not wav.exists():
        CACHE.mkdir(exist_ok=True)
        ffrun("-i", path, "-ac", 1, "-ar", SR, "-sample_fmt", "s16", wav)
    with wave.open(str(wav)) as w:
        return (
            np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
        )


def edge_fades(a: np.ndarray, ms: float = 25) -> np.ndarray:
    """Short raised-cosine fades so no clip starts or stops on a non-zero sample."""
    n = min(int(SR * ms / 1000), len(a) // 2)
    if n:
        r = 0.5 - 0.5 * np.cos(np.linspace(0, np.pi, n, dtype=np.float32))
        a = a.copy()
        a[:n] *= r
        a[-n:] *= r[::-1]
    return a


def trim_quiet(a: np.ndarray, thr_db: float = -50, pad: float = 0.12) -> np.ndarray:
    """Trim leading/trailing silence with a low threshold and a generous pad (draft clips)."""
    loud = np.flatnonzero(np.abs(a) > 10 ** (thr_db / 20))
    if len(loud):
        p = int(pad * SR)
        a = a[max(0, loud[0] - p) : loud[-1] + p]
    return edge_fades(a)


@dataclass
class Cue:
    id: str
    text: str
    caption: str
    start: float = 0.0
    end: float = 0.0
    show_end: float = 0.0  # subtitle end: 0.15 s after speech, never past the next cue


@dataclass
class Scene:
    id: str
    cues: list[Cue]
    start: float = 0.0
    end: float = 0.0
    segments: list[tuple[float, np.ndarray]] = field(default_factory=list)
    words: list[tuple[str, float]] = field(default_factory=list)  # (word, absolute start)

    def c(self, i: int) -> float:
        """Start time of the scene's i-th cue, relative to the scene."""
        return self.cues[i].start - self.start

    def w(self, word: str, n: int = 0) -> float:
        """Start of the n-th spoken word beginning with `word`, relative to the scene."""
        hits = [t for w, t in self.words if w.lower().startswith(word.lower())]
        if len(hits) <= n:
            sys.exit(f"Scene {self.id}: no word {word!r} (#{n}) in the narration.")
        return hits[n] - self.start


def scene_text(scene: dict) -> str:
    return " ".join(c["text"] for c in scene["cues"])


def recorded_label() -> str:
    meta = NARR / "voice.json"
    if meta.exists():
        m = json.loads(meta.read_text(encoding="utf-8"))
        return f"{m['provider']} voice '{m['voice']}' ({m['model_id']}, one take per scene)"
    return "recorded takes"


def elevenlabs_takes(
    voice_name: str, model: str, stability: float, similarity: float, speed: float
) -> None:
    """Write narration/scene_<id>.mp3 and its character timings for scenes that have no take yet.

    One continuous take per scene keeps the prosody natural; the character timestamps place the
    subtitles. The API key is read from ELEVENLABS_API_KEY and never stored. Delete a scene's
    .mp3 and .json to regenerate it.
    """
    import base64
    import urllib.error
    import urllib.request

    key = os.environ.get("ELEVENLABS_API_KEY")
    if not key:
        sys.exit("Set ELEVENLABS_API_KEY in this shell to generate ElevenLabs narration.")
    hdr = {
        "xi-api-key": key,
        "Content-Type": "application/json",
        "User-Agent": "portfolio-video/1.0",
    }

    def call(req):
        try:
            with urllib.request.urlopen(req) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            sys.exit(
                f"ElevenLabs {e.code} on {req.full_url.split('?')[0]}: "
                f"{e.read().decode(errors='replace')[:500]}"
            )

    voices = json.loads(
        call(urllib.request.Request("https://api.elevenlabs.io/v1/voices", headers=hdr))
    )["voices"]
    match = [v for v in voices if v["name"].strip().lower() == voice_name.strip().lower()]
    if not match:
        sys.exit(f"Voice {voice_name!r} not found. Voices: {[v['name'] for v in voices]}")
    vid = match[0]["voice_id"]
    scenes = json.loads((SRC / "narration.json").read_text(encoding="utf-8"))["scenes"]
    texts = [scene_text(sc) for sc in scenes]
    NARR.mkdir(exist_ok=True)
    settings = {
        "stability": stability,
        "similarity_boost": similarity,
        "style": 0.0,
        "use_speaker_boost": False,
        "speed": speed,
    }
    for i, sc in enumerate(scenes):
        mp3, js = NARR / f"scene_{sc['id']}.mp3", NARR / f"scene_{sc['id']}.json"
        if mp3.exists() and js.exists():
            continue
        body = {
            "text": texts[i],
            "model_id": model,
            "voice_settings": settings,
            "previous_text": texts[i - 1] if i else None,
            "next_text": texts[i + 1] if i + 1 < len(texts) else None,
        }
        url = f"https://api.elevenlabs.io/v1/text-to-speech/{vid}/with-timestamps?output_format=mp3_44100_128"
        res = json.loads(
            call(
                urllib.request.Request(
                    url, data=json.dumps(body).encode(), headers=hdr, method="POST"
                )
            )
        )
        mp3.write_bytes(base64.b64decode(res["audio_base64"]))
        js.write_text(
            json.dumps({"text": texts[i], "alignment": res["alignment"]}), encoding="utf-8"
        )
        print(f"  ElevenLabs take for scene {sc['id']} written")
    (NARR / "voice.json").write_text(
        json.dumps(
            {
                "provider": "ElevenLabs",
                "voice": voice_name,
                "model_id": model,
                **settings,
                "takes": "one per scene, with character timestamps",
            },
            indent=2,
        ),
        encoding="utf-8",
    )


def build_timeline(voice: str, rate: int) -> tuple[list[Scene], float, str]:
    spec = json.loads((SRC / "narration.json").read_text(encoding="utf-8"))
    scenes, t, sources = [], 0.0, set()
    for s in spec["scenes"]:
        cues = [Cue(c["id"], c["text"], c.get("caption", c["text"])) for c in s["cues"]]
        sc = Scene(s["id"], cues, start=t)
        t += LEAD
        mp3, js = NARR / f"scene_{s['id']}.mp3", NARR / f"scene_{s['id']}.json"
        if mp3.exists() and js.exists():
            sources.add(recorded_label())
            al = json.loads(js.read_text(encoding="utf-8"))
            text, st, en = (
                al["text"],
                al["alignment"]["character_start_times_seconds"],
                al["alignment"]["character_end_times_seconds"],
            )
            if text != scene_text(s):
                sys.exit(
                    f"Scene {s['id']}: narration.json changed; "
                    f"delete {mp3.name} and {js.name} to regenerate."
                )
            audio = decode(mp3)
            t0 = max(0.0, st[0] - 0.15)
            t1 = min(len(audio) / SR, en[-1] + 0.35)
            seg = edge_fades(audio[int(t0 * SR) : int(t1 * SR)], 30)
            pos = 0
            for cue, c in zip(cues, s["cues"], strict=True):
                i = text.index(c["text"], pos)
                j = i + len(c["text"]) - 1
                pos = j + 1
                cue.start, cue.end = t + st[i] - t0, t + en[j] - t0
            for m in re.finditer(r"[\w$'-]+", text):
                sc.words.append((m[0], t + st[m.start()] - t0))
            sc.segments.append((t, seg))
            t += len(seg) / SR
        else:
            for cue, c in zip(cues, s["cues"], strict=True):
                rec = next(
                    (p for e in ("wav", "mp3", "m4a") if (p := NARR / f"{c['id']}.{e}").exists()),
                    None,
                )
                sources.add("recorded clips" if rec else f"draft ({voice})")
                seg = trim_quiet(decode(rec or draft_tts(c["text"], voice, rate)))
                cue.start, cue.end = t + 0.1, t + len(seg) / SR - 0.1
                for m in re.finditer(r"[\w$'-]+", c["text"]):
                    k = m.start() / max(1, len(c["text"]))
                    sc.words.append((m[0], cue.start + k * (cue.end - cue.start)))
                sc.segments.append((t, seg))
                t += len(seg) / SR + GAP
            t -= GAP
        t += TAIL + float(s.get("hold", 0))
        sc.end = t
        scenes.append(sc)
    allc = [c for sc in scenes for c in sc.cues]
    for c, nxt in zip(allc, [*allc[1:], None], strict=True):
        c.show_end = c.end + 0.15 if nxt is None else min(c.end + 0.15, nxt.start - 0.04)
    return scenes, t, " + ".join(sorted(sources))


def write_narration(scenes: list[Scene], total: float) -> Path:
    buf = np.zeros(int(math.ceil(total * SR)) + SR, dtype=np.float32)
    for s in scenes:
        for t, seg in s.segments:
            i = int(round(t * SR))
            buf[i : i + len(seg)] += seg
    pcm = (np.clip(buf[: int(total * SR)], -1, 1) * 32767).astype(np.int16)
    out = CACHE / "narration_raw.wav"
    with wave.open(str(out), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    clean = CACHE / "narration.wav"
    hp = ffpipe(["-i", out, "-af", "highpass=f=80"], None)
    den = nlmeans(np.frombuffer(hp, np.float32))
    ffpipe(["-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-ar", SR, "-c:a", "pcm_s16le", clean], den)
    return clean


def ts(t: float, sep: str) -> str:
    ms = round(t * 1000)
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02}:{m:02}:{s:02}{sep}{ms:03}"


def write_subtitles(scenes: list[Scene]) -> None:
    """SRT and VTT: at most two lines of about 46 characters; longer cues are split in time."""
    import textwrap

    srt, vtt, n = [], ["WEBVTT", ""], 0
    for c in (c for s in scenes for c in s.cues):
        lines = textwrap.wrap(c.caption, 46)
        chunks = [lines[i : i + 2] for i in range(0, len(lines), 2)]
        total = sum(len(" ".join(ch)) for ch in chunks)
        t0, span = c.start, c.show_end - c.start
        for ch in chunks:
            t1 = t0 + span * len(" ".join(ch)) / total
            n += 1
            srt += [str(n), f"{ts(t0, ',')} --> {ts(t1, ',')}", *ch, ""]
            vtt += [f"{ts(t0, '.')} --> {ts(t1, '.')}", *ch, ""]
            t0 = t1
    (OUT / f"{NAME}.en.srt").write_text("\n".join(srt), encoding="utf-8")
    (OUT / f"{NAME}.en.vtt").write_text("\n".join(vtt), encoding="utf-8")


# ----------------------------------------------------------------------------- visuals
_img_cache: dict[str, Image.Image] = {}
PAD = 600


def source(name: str) -> Image.Image:
    """A capture or photo, padded with its own edge colour so the camera can leave its edges."""
    if name not in _img_cache:
        path = HERO if name == "hero" else SHOTS / f"{name}.jpg"
        im = Image.open(path).convert("RGB")
        bg = Image.new(
            "RGB", (im.width + 2 * PAD, im.height + 2 * PAD), im.getpixel((4, im.height - 4))
        )
        bg.paste(im, (PAD, PAD))
        _img_cache[name] = bg
    return _img_cache[name]


LOGO = Image.open(SRC / "assets" / "sa-monogram-1024.png").convert("RGBA")
LOGO = LOGO.crop(LOGO.getbbox())
_logo_cache: dict[int, Image.Image] = {}


def logo(h: int) -> Image.Image:
    if h not in _logo_cache:
        _logo_cache[h] = LOGO.resize((round(LOGO.width * h / LOGO.height), h), Image.LANCZOS)
    return _logo_cache[h]


# panel (image viewport) geometry
PX, PY, PW, PH = 688, 168, 1136, 720
LX, LW = 96, 520  # left text column


@dataclass
class Cam:
    cx: float
    cy: float
    w: float


def cam_at(a: Cam, b: Cam, e: float) -> Cam:
    return Cam(lerp(a.cx, b.cx, e), lerp(a.cy, b.cy, e), lerp(a.w, b.w, e))


def draw_panel(img: Image.Image, name: str, cam: Cam, hl: list[tuple[tuple, float]]) -> None:
    """Image viewport with highlight boxes given in source pixels and opacity."""
    src = source(name)
    h = cam.w * PH / PW
    x0, y0 = cam.cx - cam.w / 2 + PAD, cam.cy - h / 2 + PAD
    view = src.resize((PW, PH), Image.BICUBIC, box=(x0, y0, x0 + cam.w, y0 + h))
    if any(a > 0 for _, a in hl):
        ov = Image.new("RGBA", (PW, PH), (0, 0, 0, 0))
        od = ImageDraw.Draw(ov)
        k = PW / cam.w
        for (bx0, by0, bx1, by1), a in hl:
            if a <= 0:
                continue
            r = [(bx0 + PAD - x0) * k, (by0 + PAD - y0) * k]
            r += [(bx1 + PAD - x0) * k, (by1 + PAD - y0) * k]
            od.rounded_rectangle(r, radius=10, outline=(*hexrgb(BRONZE), round(255 * a)), width=5)
        view = Image.alpha_composite(view.convert("RGBA"), ov).convert("RGB")
    img.paste(view, (PX, PY))
    ImageDraw.Draw(img).rectangle((PX - 1, PY - 1, PX + PW, PY + PH), outline=GRID, width=1)


def chrome(img: Image.Image, d: ImageDraw.ImageDraw) -> None:
    lg = logo(46)
    img.paste(lg, (LX, 52), lg)
    x = LX + lg.width + 18
    d.text((x, 50), PROJECT, font=sans_sb(23), fill=FOREST)
    tracked(d, (x, 82), "SIGNAL & STRUCTURE", mono(15), MUTED, 0.18)
    label, f = "FICTIONAL NETWORK  ·  SYNTHETIC FLEET DATA", mono_m(16)
    wch = f.getlength(label) + 0.16 * 16 * (len(label) - 1) + 40
    d.rounded_rectangle((W - 96 - wch, 56, W - 96, 92), radius=18, outline=BRONZE, width=2)
    tracked(d, (W - 96 - wch / 2, 64), label, f, BRONZE, 0.16, anchor="m")


def kicker(d, t, t0, num, label, y=210):
    a = fade(t, t0)
    tracked(d, (LX, y), f"{num}  {label}", mono_m(18), mix(BRONZE, IVORY, a), 0.2)


def text_block(d, t, t0, xy, text, f, color, width, lh=1.22, rise=14):
    a = fade(t, t0, 0.5)
    if a <= 0:
        return xy[1]
    x, y = xy
    y += (1 - a) * rise
    for line in wrap(text, f, width):
        d.text((x, y), line, font=f, fill=mix(color, IVORY, a))
        y += f.size * lh
    return y


def stat(d, t, t0, x, y, value, label, color=FOREST, size=64, width=LW):
    a = fade(t, t0, 0.5)
    if a <= 0:
        return
    y += (1 - a) * 12
    d.text((x, y), value, font=serif(size), fill=mix(color, IVORY, a))
    yy = y + size * 1.08
    for line in wrap(label, sans(21), width):
        d.text((x, yy), line, font=sans(21), fill=mix(MUTED, IVORY, a))
        yy += 28


def caption(d: ImageDraw.ImageDraw, scenes: list[Scene], T: float) -> None:
    for s in scenes:
        for c in s.cues:
            if c.start - 0.05 <= T <= c.show_end:
                a = min(fade(T, c.start - 0.05, 0.12), 1 - fade(T, c.show_end - 0.12, 0.12))
                f = sans_m(36)
                lines = wrap(c.caption, f, 1500)
                y = 1012 - len(lines) * 46
                for ln in lines:
                    d.text((W / 2, y), ln, font=f, fill=mix(FOREST, IVORY, a), anchor="ma")
                    y += 46
                return


def card(d, box, a: float) -> None:
    d.rectangle(box, fill=mix(APPBG, IVORY, a), outline=mix(GRID, IVORY, a))


def pct(v: float, signed: bool = True) -> str:
    s = f"{abs(v) * 100:.1f}%"
    return (MINUS if v < 0 else "+" if signed else "") + s


# ---- charts and scenes
def usd(v: float, dec: int = 1) -> str:
    return f"US$ {v:,.{dec}f}"


def bezier(p0, p1, n: int = 24) -> list[tuple[float, float]]:
    """Horizontal S-curve from p0 to p1."""
    (x0, y0), (x1, y1) = p0, p1
    mx = (x0 + x1) / 2
    pts = []
    for i in range(n + 1):
        u = i / n
        a, b, c, e = (1 - u) ** 3, 3 * u * (1 - u) ** 2, 3 * u * u * (1 - u), u**3
        pts.append((a * x0 + b * mx + c * mx + e * x1, a * y0 + b * y0 + c * y1 + e * y1))
    return pts


COLS = ["Mine", "Plant", "Railway", "Port"]
COL_HEAD = ["MINES", "PLANTS", "RAILWAY", "PORTS"]


def flows(f: Facts) -> dict[tuple[str, str], float]:
    """Base-month flows on every link, Mt per month (reports/tables/lp_base.json)."""
    out: dict[tuple[str, str], float] = {}
    for k, v in f.lp["x"].items():
        m, p, _ = k.split()
        out[(m, p)] = out.get((m, p), 0) + v
    for k, v in f.lp["y"].items():
        p = k.split()[0]
        out[(p, "Railway")] = out.get((p, "Railway"), 0) + v
    for o, v in f.lp["port_throughput"].items():
        out[("Railway", o)] = v
    return out


def flow_diagram(d, f: Facts, box, col_a, flow_a=0.0, util_a=0.0, shadow_a=0.0, bg=APPBG):
    """The network as nodes and links; optionally base-month flows, utilization and duals."""
    x0, y0, x1, y1 = box
    nw, nh = 200, 96
    cx = [x0 + nw / 2 + i * (x1 - x0 - nw) / 3 for i in range(4)]
    pos: dict[str, tuple[float, float]] = {}
    top = y0 + 64
    for i, k in enumerate(COLS):
        nodes = f.kind(k)
        a = col_a[i]
        if a > 0:
            tracked(d, (cx[i], y0), COL_HEAD[i], mono_m(16), mix(MUTED, bg, a), 0.2, anchor="m")
        span = (y1 - top) / len(nodes)
        for j, n in enumerate(nodes):
            pos[n.id] = (cx[i], top + span * (j + 0.5))
    fl = flows(f)
    links = [(m, p.id) for p in f.kind("Plant") for m in p.feeds]
    links += [(p.id, "Railway") for p in f.kind("Plant")]
    links += [("Railway", o.id) for o in f.kind("Port")]
    for s, e in links:
        ci = COLS.index(f.nodes[s].kind)
        a = min(col_a[ci], col_a[ci + 1])
        if a <= 0:
            continue
        p0 = (pos[s][0] + nw / 2, pos[s][1])
        p1 = (pos[e][0] - nw / 2, pos[e][1])
        wdt = round(3 + fl.get((s, e), 0) * 0.4 * flow_a)
        col = mix(mix(FOREST, SAGE, 0.35 + 0.4 * flow_a), bg, a)
        d.line(bezier(p0, p1), fill=col, width=max(2, wdt), joint="curve")
        if flow_a > 0 and fl.get((s, e), 0) > 0:
            mx, my = bezier(p0, p1)[12]
            lab, fnt = f"{fl[(s, e)]:.1f}", mono_m(15)
            tw = fnt.getlength(lab)
            ab = a * flow_a
            d.rounded_rectangle(
                (mx - tw / 2 - 7, my - 12, mx + tw / 2 + 7, my + 12),
                radius=11,
                fill=mix(IVORY, bg, ab),
                outline=mix(GRID, bg, ab),
            )
            d.text((mx, my), lab, font=fnt, fill=mix(TEXT, bg, ab), anchor="mm")
    for i, k in enumerate(COLS):
        a = col_a[i]
        if a <= 0:
            continue
        for n in f.kind(k):
            x, y = pos[n.id]
            r = (x - nw / 2, y - nh / 2, x + nw / 2, y + nh / 2)
            bind = n.shadow > 0
            ol = mix(BRONZE, GRID, util_a) if bind else GRID
            d.rounded_rectangle(
                r, radius=8, fill=mix(IVORY, bg, a), outline=mix(ol, bg, a), width=2
            )
            d.text((r[0] + 16, r[1] + 12), n.label, font=sans_sb(20), fill=mix(FOREST, bg, a))
            spec = f"{n.cap_year:.0f} Mt/yr" + (f" · {n.fe:.0f}% Fe" if n.fe else "")
            d.text((r[0] + 16, r[1] + 42), spec, font=mono(15), fill=mix(MUTED, bg, a))
            bx0, bx1, by = r[0] + 16, r[2] - 16, r[3] - 18
            d.rectangle((bx0, by, bx1, by + 6), fill=mix(GRID, bg, a))
            if util_a > 0:
                u = n.util * util_a
                col = BRONZE if bind else FOREST
                d.rectangle((bx0, by, bx0 + (bx1 - bx0) * u, by + 6), fill=mix(col, bg, a))
                d.text(
                    (r[2] - 16, r[1] + 14),
                    f"{n.util * 100:.0f}%",
                    font=mono_m(14),
                    fill=mix(col, bg, a * util_a),
                    anchor="ra",
                )
            if shadow_a > 0:
                lab = f"{usd(n.shadow)}/t" if bind else "US$ 0/t"
                d.text(
                    (x, r[3] + 10),
                    lab,
                    font=sans_sb(18) if bind else sans(17),
                    fill=mix(BRONZE if bind else MUTED, bg, a * shadow_a),
                    anchor="ma",
                )


HERO_CROP = (0, 0, 2000, 328)  # the photo without the dashboard's label strip
BAND = (0, 132, W, 132 + 315)
_hero: Image.Image | None = None


def sc_problem(img, d, s: Scene, t, f: Facts):
    global _hero
    chrome(img, d)
    if _hero is None:
        _hero = Image.open(HERO).convert("RGB").crop(HERO_CROP)
    bw, bh = BAND[2] - BAND[0], BAND[3] - BAND[1]
    e = ease(t / (s.end - s.start))
    z = lerp(1.03, 1.08, e)
    cw, ch = _hero.width / z, _hero.height / z
    cxx = lerp(_hero.width / 2 - 20, _hero.width / 2 + 20, e)
    box = (cxx - cw / 2, (_hero.height - ch) / 2, cxx + cw / 2, (_hero.height + ch) / 2)
    img.paste(_hero.resize((bw, bh), Image.BICUBIC, box=box), (BAND[0], BAND[1]))
    k = bw / _hero.width
    for word, x, lab in (
        ("mine", 280, "MINES AND HAUL TRUCKS"),
        ("plant", 860, "PLANTS"),
        ("rail", 1290, "RAILWAY"),
        ("port", 1760, "PORTS"),
    ):
        a = fade(t, s.w(word) - 0.1)
        if a <= 0:
            continue
        xx = x * k
        d.line((xx, BAND[3], xx, BAND[3] + 18 * a), fill=BRONZE, width=3)
        tracked(d, (xx, BAND[3] + 28), lab, mono_m(17), mix(FOREST, IVORY, a), 0.2, anchor="m")
    kicker(d, t, 0.1, "01", "THE PROBLEM", y=578)
    y = text_block(d, t, s.c(1), (LX, 624), "Which limit should be", serif(64), FOREST, 900, 1.1)
    text_block(d, t, s.c(1) + 0.25, (LX, y), "relieved first?", serif_i(64), BRONZE, 900, 1.1)
    text_block(
        d,
        t,
        s.c(1) + 0.6,
        (1040, 630),
        "Mines, plants, one railway and two ports share one monthly plan. Each stage has its "
        "own capacity, and the binding one changes with rain, outages and prices.",
        sans(25),
        MUTED,
        784,
        1.4,
    )


def sc_network(img, d, s: Scene, t, f: Facts):
    chrome(img, d)
    kicker(d, t, 0.1, "02", "THE NETWORK")
    text_block(d, t, 0.2, (LX, 262), "Fictional network, public scale.", serif(46), FOREST, LW)
    mine_cap = sum(n.cap_year for n in f.kind("Mine"))
    stat(d, t, s.w("Vale") - 0.2, LX, 400, f"{mine_cap:.0f} Mt", "mine capacity a year", width=240)
    stat(
        d,
        t,
        s.w("Vale"),
        LX + 270,
        400,
        f"{f.target_year:.0f} Mt",
        "Vale's 2026 guidance midpoint",
        width=240,
    )
    rows = [
        ("PUBLIC", "Vale production reports, 4Q23 to 3Q26", s.w("Vale") + 0.3),
        ("PUBLIC", "World Bank Pink Sheet, iron ore 62% Fe", s.w("Vale") + 0.6),
        ("FICTIONAL", "Grades, costs, capacities, links", s.w("fictional")),
        ("SYNTHETIC", f"{f.n_trucks} haul trucks, {f.n_records} failure records", s.w("truck")),
    ]
    for i, (tag, txt, t0) in enumerate(rows):
        a = fade(t, t0)
        if a <= 0:
            continue
        y = 640 + i * 52
        col = FOREST if tag == "PUBLIC" else BRONZE
        tracked(d, (LX, y + 3), tag, mono_m(15), mix(col, IVORY, a), 0.16)
        d.text((LX + 140, y), txt, font=sans(21), fill=mix(TEXT, IVORY, a))
    card(d, (PX, PY, PX + PW, PY + PH), 1)
    words = ["mines", "plants", "railway", "ports"]
    col_a = [fade(t, s.w(w) - 0.15, 0.5) for w in words]
    flow_diagram(d, f, (PX + 48, PY + 40, PX + PW - 48, PY + PH - 40), col_a)


METHOD = [
    (
        "01  OPTIMIZE",
        "Linear program",
        "Maximize monthly margin within mine, plant, rail and port capacity, demand and the "
        "Fe grade of each product.",
    ),
    (
        "02  PRICE",
        "Shadow prices",
        "The dual of each capacity: margin gained per extra tonne, in US$/t. Zero where the "
        "plan leaves slack.",
    ),
    (
        "03  RELIABILITY",
        "Weibull fleet model",
        "Censored maximum likelihood on truck failures. Fleet availability scales mine capacity "
        "in the LP.",
    ),
]
_weib: Image.Image | None = None


def sc_method(img, d, s: Scene, t, f: Facts):
    global _weib
    chrome(img, d)
    kicker(d, t, 0.1, "03", "METHOD")
    text_block(
        d, t, 0.2, (LX, 262), "Plan the month, then price every limit.", serif(46), FOREST, LW
    )
    text_block(
        d,
        t,
        0.5,
        (LX, 430),
        "One average month, flows in Mt. Mine capacity is scaled by the season and by truck "
        "fleet availability.",
        sans(22),
        MUTED,
        LW,
        1.4,
    )
    cw, gap = (PW - 2 * 28) / 3, 28
    starts = [s.c(0) - 0.1, s.c(1) - 0.1, s.c(2) - 0.1]
    lp = f.lp
    blocks = [
        [
            "max  sum(margin × flow)",
            "s.t. flow <= capacity",
            "     sum((g − G)·x) >= 0",
            "     x, y >= 0",
        ],
        [
            f"Z* = {usd(lp['objective'])}M",
            f"shipped {lp['shipped']:.2f} Mt",
            "CBC (PuLP) and Excel",
            "Solver: same margin",
        ],
    ]
    for i, (k, title, body) in enumerate(METHOD):
        a = fade(t, starts[i], 0.55)
        if a <= 0:
            continue
        x = PX + i * (cw + gap)
        y = PY + (1 - a) * 22
        card(d, (x, y, x + cw, y + 610), a)
        tracked(d, (x + 26, y + 28), k, mono_m(16), mix(BRONZE, IVORY, a), 0.18)
        yy = y + 64
        for ln in wrap(title, serif(32), cw - 52):
            d.text((x + 26, yy), ln, font=serif(32), fill=mix(FOREST, IVORY, a))
            yy += 38
        yy += 10
        for ln in wrap(body, sans(19), cw - 52):
            d.text((x + 26, yy), ln, font=sans(19), fill=mix(MUTED, IVORY, a))
            yy += 27
        if i < 2:
            by = y + 360
            d.line((x + 26, by - 18, x + cw - 26, by - 18), fill=mix(GRID, IVORY, a))
            for j, ln in enumerate(blocks[i]):
                d.text((x + 26, by + j * 34), ln, font=mono(18), fill=mix(FOREST, IVORY, a))
            continue
        if _weib is None:
            im = Image.open(FIGS / "weibull_plot.png").convert("RGB").crop((120, 175, 1250, 690))
            _weib = im.resize(
                (int(cw - 24), round(im.height * (cw - 24) / im.width)), Image.LANCZOS
            )
        tx, ty = int(x + 12), int(y + 340)
        if a >= 1:
            img.paste(_weib, (tx, ty))
        else:
            region = img.crop((tx, ty, tx + _weib.width, ty + _weib.height))
            img.paste(Image.blend(region, _weib, a), (tx, ty))
        cap = (
            f"shape {f.rel['beta']:.2f} · scale {f.rel['eta_h']:.0f} h",
            f"{f.n_records} records, {f.rel['censored']} censored",
        )
        for j, ln in enumerate(cap):
            d.text(
                (x + 26, ty + _weib.height + 14 + j * 26),
                ln,
                font=mono(16),
                fill=mix(MUTED, IVORY, a),
            )


def sc_demo(img, d, s: Scene, t, f: Facts):
    chrome(img, d)
    kicker(d, t, 0.1, "04", "THE REPORT")
    text_block(d, t, 0.2, (LX, 262), "Six pages for a monthly S&OP meeting.", serif(46), FOREST, LW)
    text_block(
        d,
        t,
        0.5,
        (LX, 430),
        "Power BI report generated from specs. Every measure was checked against the Python "
        "outputs.",
        sans(22),
        MUTED,
        LW,
        1.4,
    )
    text_block(
        d,
        t,
        s.w("binds") + 0.2,
        (LX, 600),
        f"Base month: bottleneck mine M1, shadow price {usd(f.shadow['mine M1'])}/t.",
        sans(22),
        FOREST,
        LW,
        1.4,
    )
    e1 = ease((t - 0.2) / max(1.0, s.w("binds")))
    cam = cam_at(Cam(728, 420, 1320), Cam(700, 375, 1180), e1)
    ships = ((305, 190, 577, 278), fade(t, s.w("ships") - 0.1))
    binds = ((875, 190, 1146, 278), fade(t, s.w("binds") - 0.1))
    chart = ((20, 290, 727, 522), fade(t, s.w("binds") + 0.3))
    draw_panel(img, "02_plan", cam, [ships, binds, chart])


def sc_bottleneck(img, d, s: Scene, t, f: Facts):
    chrome(img, d)
    kicker(d, t, 0.1, "05", "THE BOTTLENECK")
    m1 = f.nodes["M1"]
    stat(
        d,
        t,
        s.w("tonne"),
        LX,
        262,
        f"{usd(f.shadow['mine M1'])}/t",
        f"mine M1 ({m1.fe:.0f}% Fe): the tonne ships, and it lets more low-grade ore into the "
        "blend",
        color=BRONZE,
        size=72,
    )
    stat(
        d,
        t,
        s.w("port"),
        LX,
        470,
        f"{usd(f.shadow['port PO1'])}/t",
        "port PO1: only the rail freight saved against port PO2",
        size=72,
    )
    stat(
        d,
        t,
        s.w("port") + 0.8,
        LX,
        650,
        f"{f.lp['slacks']['rail']:.2f} Mt",
        "railway slack a month: not binding in the base month",
        size=72,
    )
    card(d, (PX, PY, PX + PW, PY + PH), 1)
    flow_diagram(
        d,
        f,
        (PX + 48, PY + 40, PX + PW - 48, PY + PH - 50),
        [1, 1, 1, 1],
        flow_a=fade(t, 0.1, 0.8),
        util_a=fade(t, s.w("binds") - 0.2, 0.6),
        shadow_a=fade(t, s.w("tonne"), 0.5),
    )
    d.text(
        (PX + PW - 30, PY + PH - 34),
        "Base month. Link labels: flow, Mt per month. Bars: utilization.",
        font=sans(17),
        fill=MUTED,
        anchor="ra",
    )


def invest_chart(d, f: Facts, box, grow: float, hl_alone: float, hl_pkg: float) -> None:
    x0, y0, x1, y1 = box
    d.text((x0, y0), "Margin added by each capacity step", font=serif(32), fill=FOREST)
    d.text(
        (x0, y0 + 46),
        "US$ M per month; the LP re-plans the base month for each step. Capex not modeled.",
        font=sans(19),
        fill=MUTED,
    )
    steps = f.inv["steps"]
    bx0, bx1 = x0 + 330, x1 - 150
    vmax = 50.0
    ry0, ry1 = y0 + 130, y1 - 40
    step = (ry1 - ry0) / len(steps)
    xs = lambda v: bx0 + (bx1 - bx0) * v / vmax  # noqa: E731
    for v in (0, 10, 20, 30, 40, 50):
        d.line((xs(v), ry0 - 6, xs(v), ry1), fill=GRID, width=1)
        d.text((xs(v), ry1 + 6), f"{v}", font=mono(16), fill=MUTED, anchor="ma")
    tracked(d, (x1, ry0 - 34), "SHIPPED", mono_m(14), MUTED, 0.16, anchor="r")
    for i, st in enumerate(steps):
        g = ease((grow - i * 0.08) / 0.5)
        yc = ry0 + step * (i + 0.5)
        bh = step * 0.56
        v = st["margin_change_usd_m_month"]
        col = SAGE
        if st["label"] == PACKAGE:
            col = mix(BRONZE, SAGE, hl_pkg)
        elif st["label"] == M1_ALONE:
            col = mix("#E4C0A0", SAGE, hl_alone)
        lab = st["label"].replace(" Mt/year", "").replace(" and ", " + ")
        d.text((x0, yc), lab, font=sans_m(19), fill=TEXT, anchor="lm")
        if g > 0:
            d.rectangle((bx0, yc - bh / 2, xs(v * g), yc + bh / 2), fill=col)
            d.text((xs(v * g) + 10, yc), f"+{v:.1f}", font=mono_m(17), fill=TEXT, anchor="lm")
            d.text(
                (x1, yc),
                f"+{st['shipped_mt_year_change']:.1f} Mt/yr",
                font=mono(16),
                fill=MUTED,
                anchor="rm",
            )
        if st["label"] == M1_ALONE and hl_alone > 0:
            d.text(
                (xs(v) + 80, yc),
                "railway full",
                font=sans(17),
                fill=mix(BRONZE, APPBG, hl_alone),
                anchor="lm",
            )


def sc_invest(img, d, s: Scene, t, f: Facts):
    chrome(img, d)
    kicker(d, t, 0.1, "06", "WHERE TO INVEST")
    alone, pkg = f.step(M1_ALONE), f.step(PACKAGE)
    stat(
        d,
        t,
        s.w("stalls"),
        LX,
        262,
        f"+{usd(alone['margin_change_usd_m_month'])}M",
        f"a month from M1 +6 Mt/year alone: the railway had "
        f"{f.inv['base_rail_slack_mt_year']:.1f} Mt a year of slack",
        size=72,
    )
    stat(
        d,
        t,
        s.w("both"),
        LX,
        470,
        f"+{usd(pkg['margin_change_usd_m_month'])}M",
        f"a month, {usd(pkg['margin_change_usd_m_year'], 0)}M a year, with M1 and the railway "
        "+6 Mt/year each (modeled margin)",
        color=BRONZE,
        size=72,
    )
    stat(
        d,
        t,
        s.w("month") + 0.3,
        LX,
        680,
        f"+{usd(f.step(PORT_STEP)['margin_change_usd_m_month'])}M",
        "a month for port PO1 +30 Mt/year",
        size=72,
    )
    card(d, (PX, PY, PX + PW, PY + PH), 1)
    invest_chart(
        d,
        f,
        (PX + 40, PY + 36, PX + PW - 40, PY + PH - 10),
        grow=t / 1.6,
        hl_alone=fade(t, s.w("stalls") - 0.2),
        hl_pkg=fade(t, s.w("both")),
    )


def fleet_chart(d, f: Facts, box, grow: float, rail_a: float, today_a: float) -> None:
    x0, y0, x1, y1 = box
    d.text((x0, y0), "LP margin against truck fleet availability", font=serif(32), fill=FOREST)
    d.text(
        (x0, y0 + 46),
        "US$ M per month. Mine capacity scaled by availability relative to today's.",
        font=sans(19),
        fill=MUTED,
    )
    c = pd.DataFrame(f.fleet["curve"])
    top, bottom, lft, rgt = y0 + 130, y1 - 50, x0 + 80, x1 - 20
    lo, hi = 1400.0, 1520.0
    ys = lambda v: bottom - (bottom - top) * (v - lo) / (hi - lo)  # noqa: E731
    xs = lambda a: lft + (rgt - lft) * (a - 0.85) / 0.10  # noqa: E731
    for v in range(1400, 1521, 40):
        d.line((lft, ys(v), rgt, ys(v)), fill=GRID, width=1)
        d.text((lft - 12, ys(v)), f"{v:,}", font=mono(16), fill=MUTED, anchor="rm")
    for a in (0.85, 0.87, 0.89, 0.91, 0.93, 0.95):
        d.text((xs(a), bottom + 10), f"{a:.2f}", font=mono(16), fill=MUTED, anchor="ma")
    full = c[c.shipped_mt_month >= f.nodes["Railway"].cap_month - 1e-3].availability.min()
    if rail_a > 0:
        xr = xs(full)
        d.rectangle((xr, top, rgt, bottom), fill=mix("#F3E4D6", APPBG, 0.7 * rail_a))
        for yy in range(int(top), int(bottom), 16):
            d.line((xr, yy, xr, min(yy + 8, bottom)), fill=mix(BRONZE, APPBG, rail_a), width=2)
        d.text(
            (xr + 14, top + 14),
            f"railway full: {f.nodes['Railway'].cap_month:.2f} Mt/month",
            font=sans_sb(18),
            fill=mix(BRONZE, APPBG, rail_a),
        )
    pts = [(xs(a), ys(m)) for a, m in zip(c.availability, c.margin_usd_m_month, strict=True)]
    # draw the polyline up to `grow` (0..1) of its length along x
    xe = lft + (rgt - lft) * ease(grow)
    vis = [p for p in pts if p[0] <= xe]
    if len(vis) < len(pts) and vis:
        nxt = pts[len(vis)]
        p = vis[-1]
        u = (xe - p[0]) / (nxt[0] - p[0])
        vis.append((xe, lerp(p[1], nxt[1], u)))
    if len(vis) >= 2:
        d.line(vis, fill=FOREST, width=4, joint="curve")
    if today_a > 0:
        cur = f.fleet["current"]
        x, y = xs(cur["availability"]), ys(cur["margin_usd_m_month"])
        d.ellipse((x - 9, y - 9, x + 9, y + 9), fill=mix(BRONZE, APPBG, today_a))
        d.text(
            (x + 14, y + 14),
            f"today {cur['availability']:.3f}",
            font=sans_m(18),
            fill=mix(TEXT, APPBG, today_a),
        )


def sc_fleet(img, d, s: Scene, t, f: Facts):
    chrome(img, d)
    kicker(d, t, 0.1, "07", "FLEET RELIABILITY")
    lo, hi = f.rel["beta_ci95"]
    stat(
        d,
        t,
        0.3,
        LX,
        262,
        f"{usd(f.fleet['value_per_point_usd_m_month'])}M",
        f"a month per point of fleet availability, from today's {f.rel['availability']:.3f}",
        color=BRONZE,
        size=72,
    )
    stat(
        d,
        t,
        s.w("point") + 0.4,
        LX,
        470,
        f"{f.rel['beta']:.2f}",
        f"Weibull shape (beta), 95% CI {lo:.2f} to {hi:.2f}: wear-out, so the failure rate "
        "rises with age",
        size=72,
    )
    stat(
        d,
        t,
        s.w("rail"),
        LX,
        680,
        f"{f.age['interval_h']:.0f} h",
        f"preventive interval: {f.age['saving_pct']:.0f}% lower maintenance cost per hour "
        "(illustrative costs)",
        size=72,
    )
    card(d, (PX, PY, PX + PW, PY + PH), 1)
    fleet_chart(
        d,
        f,
        (PX + 40, PY + 36, PX + PW - 40, PY + PH - 20),
        grow=t / 2.4,
        rail_a=fade(t, s.w("rail") - 0.1),
        today_a=fade(t, 0.8),
    )


def sc_close(img, d, s: Scene, t, f: Facts):
    a = fade(t, 0.15, 0.6)
    if a > 0:
        lg = logo(150).copy()
        lg.putalpha(lg.getchannel("A").point(lambda v: round(v * a)))
        img.paste(lg, (W // 2 - lg.width // 2, 210), lg)
    d.text((W / 2, 400), PROJECT, font=serif(96), fill=mix(FOREST, IVORY, a), anchor="ma")
    rw = 160 * ease((t - 0.4) / 0.6)
    if rw > 0:
        d.rectangle((W / 2 - rw / 2, 548, W / 2 + rw / 2, 552), fill=BRONZE)
    b = fade(t, s.c(0) + 0.6)
    tracked(
        d, (W / 2, 578), "SIGNAL & STRUCTURE", mono_m(28), mix(FOREST, IVORY, b), 0.3, anchor="m"
    )
    d.text(
        (W / 2, 640),
        "Linear programming, shadow prices and fleet reliability for an iron ore chain",
        font=sans(24),
        fill=mix(MUTED, IVORY, b),
        anchor="ma",
    )
    c = fade(t, s.c(1))
    d.text(
        (W / 2, 724),
        "github.com/stephanyalves-eng/p4-mine-to-port-planning   ·   "
        "Power BI report linked in the README",
        font=mono(22),
        fill=mix(MUTED, IVORY, c),
        anchor="ma",
    )
    d.text(
        (W / 2, 770),
        "Fictional network and synthetic fleet data, scaled to Vale's public reports and the "
        "World Bank Pink Sheet. Model results, not realized gains.",
        font=sans_m(22),
        fill=mix(BRONZE, IVORY, c),
        anchor="ma",
    )


SCENES = {
    "problem": sc_problem,
    "network": sc_network,
    "method": sc_method,
    "demo": sc_demo,
    "bottleneck": sc_bottleneck,
    "invest": sc_invest,
    "fleet": sc_fleet,
    "close": sc_close,
}


def scene_frame(s: Scene, T: float, f: Facts) -> Image.Image:
    img = Image.new("RGB", (W, H), IVORY)
    d = ImageDraw.Draw(img)
    SCENES[s.id](img, d, s, T - s.start, f)
    return img


def frame(scenes: list[Scene], T: float, f: Facts, captions: bool) -> Image.Image:
    i = next((k for k, s in enumerate(scenes) if s.end > T), len(scenes) - 1)
    s = scenes[i]
    img = scene_frame(s, T, f)
    if i > 0 and T - s.start < XFADE:
        prev = scene_frame(scenes[i - 1], T, f)
        img = Image.blend(prev, img, ease((T - s.start) / XFADE))
    if captions:
        caption(ImageDraw.Draw(img), scenes, T)
    return img


# ----------------------------------------------------------------------------- outputs
def thumbnail(f: Facts) -> None:
    img = Image.new("RGB", (W, H), IVORY)
    d = ImageDraw.Draw(img)
    chrome(img, d)
    tracked(d, (LX, 222), "OPERATIONS RESEARCH", mono_m(20), BRONZE, 0.2)
    y = 272
    for ln, fnt, col in (
        ("Which limit", serif(84), FOREST),
        ("to relieve", serif(84), FOREST),
        ("first?", serif_i(84), BRONZE),
    ):
        d.text((LX, y), ln, font=fnt, fill=col)
        y += 94
    for i, ln in enumerate(
        (
            "Linear program on a fictional iron ore chain.",
            f"Mine M1 capacity: {usd(f.shadow['mine M1'])} per tonne.",
            "Weibull fleet reliability feeds the plan.",
        )
    ):
        d.text((LX, y + 40 + i * 42), ln, font=sans(27), fill=MUTED)
    card(d, (PX, PY, PX + PW, PY + PH + 120), 1)
    flow_diagram(d, f, (PX + 48, PY + 40, PX + PW - 48, PY + PH + 70), [1, 1, 1, 1], 1, 1, 1)
    img.save(OUT / f"{NAME}-thumbnail.png", optimize=True)


def render(scenes, total, f, captions, out: Path, audio: Path) -> None:
    n = int(round(total * FPS))
    tmp = out.with_suffix(".partial.mp4")
    cmd = [
        FF,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{W}x{H}",
        "-r",
        str(FPS),
        "-i",
        "-",
        "-i",
        str(audio),
        "-map",
        "0:v",
        "-map",
        "1:a",
        "-c:v",
        "libx264",
        "-preset",
        "slow",
        "-crf",
        "18",
        "-profile:v",
        "high",
        "-level",
        "4.1",
        "-x264-params",
        "colorprim=bt709:transfer=bt709:colormatrix=bt709",
        "-pix_fmt",
        "yuv420p",
        "-g",
        str(FPS * 2),
        "-bf",
        "2",
        "-color_primaries",
        "bt709",
        "-color_trc",
        "bt709",
        "-colorspace",
        "bt709",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-ar",
        "48000",
        "-t",
        f"{n / FPS:.3f}",
        "-movflags",
        "+faststart",
        str(tmp),
    ]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    assert p.stdin
    for k in range(n):
        p.stdin.write(frame(scenes, k / FPS, f, captions).tobytes())
        if k % (FPS * 5) == 0:
            print(f"  {k / FPS:5.1f}s / {total:.1f}s", flush=True)
    p.stdin.close()
    if p.wait():
        sys.exit("ffmpeg failed")
    try:
        os.replace(tmp, out)
    except PermissionError:
        sys.exit(
            f"{out.name} is open in another program; close it and rename {tmp.name} to {out.name}."
        )


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--draft-voice", default="Microsoft Zira Desktop")
    ap.add_argument("--draft-rate", type=int, default=0)
    ap.add_argument(
        "--elevenlabs-voice", help="generate missing clips with this ElevenLabs voice name"
    )
    ap.add_argument("--elevenlabs-model", default="eleven_multilingual_v2")
    ap.add_argument("--stability", type=float, default=0.55)
    ap.add_argument("--similarity", type=float, default=0.7)
    ap.add_argument(
        "--speed", type=float, default=1.12, help="ElevenLabs speaking speed (0.7 to 1.2)"
    )
    ap.add_argument("--stills", action="store_true", help="write key frames to .cache/stills only")
    ap.add_argument(
        "--no-captions",
        action="store_true",
        help="also render a version without burned-in captions",
    )
    a = ap.parse_args()
    f = load_facts()
    check_narration(f)
    if a.elevenlabs_voice:
        elevenlabs_takes(a.elevenlabs_voice, a.elevenlabs_model, a.stability, a.similarity, a.speed)
    scenes, total, source = build_timeline(a.draft_voice, a.draft_rate)
    print(f"narration: {source}; duration {total:.2f} s")
    if a.stills:
        st = CACHE / "stills"
        st.mkdir(parents=True, exist_ok=True)
        for s in scenes:
            for k, T in enumerate((s.start + 0.2, (s.start + s.end) / 2, s.end - 0.1)):
                frame(scenes, T, f, True).save(st / f"{s.id}_{k}.png")
        thumbnail(f)
        return
    audio = write_narration(scenes, total)
    write_subtitles(scenes)
    thumbnail(f)
    render(scenes, total, f, True, OUT / f"{NAME}.mp4", audio)
    if a.no_captions:
        render(scenes, total, f, False, OUT / f"{NAME}-nocaptions.mp4", audio)
    (OUT / f"{NAME}.render.json").write_text(
        json.dumps(
            {
                "duration_s": round(total, 3),
                "fps": FPS,
                "size": [W, H],
                "narration": source,
                "cues": [
                    {"id": c.id, "start": round(c.start, 3), "end": round(c.end, 3)}
                    for s in scenes
                    for c in s.cues
                ],
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print("done")


if __name__ == "__main__":
    main()
