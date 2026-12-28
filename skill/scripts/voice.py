"""Build the starter course: the web page, its recordings and a listening check.

    python3 voice.py page  --out course
    python3 voice.py make  --voices DIR --out course/audio
    python3 voice.py check --out course/audio

Needs: pip install piper-tts pathvalidate faster-whisper, ffmpeg, and the voice fr_FR-siwis-medium (CC BY 4.0) from https://huggingface.co/rhasspy/piper-voices. No recording leaves the computer.
"""
from __future__ import annotations

import argparse
import base64
import difflib
import json
import re
import subprocess
import sys
import unicodedata
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

COURSE = Path(__file__).resolve().parent.parent / "assets" / "start_course.json"


def lines() -> dict:
    """{file name: (text, speed)}"""
    out = {}
    for les in json.loads(COURSE.read_text(encoding="utf-8"))["lessons"]:
        n = les["id"]
        for i, (fr, _) in enumerate(les["items"]):
            out[f"{n}-w{i}"] = (fr, 1.1)
        for i, fr in enumerate(les["sound"]["pairs"]):
            out[f"{n}-s{i}"] = (fr, 1.4)
        for i, (fr, _) in enumerate(les["pattern"][1]):
            out[f"{n}-p{i}"] = (fr, 1.25)
        for i, (_, fr, _) in enumerate(les["dialogue"]):
            out[f"{n}-d{i}"] = (fr, 1.2)
        for i, (fr, _) in enumerate(les.get("read", {}).get("lines", [])):
            out[f"{n}-r{i}"] = (fr, 1.2)
    return out


DIGITS = dict(zip("0123456789", "zéro un deux trois quatre cinq six sept huit neuf".split()))


def plain(text: str) -> str:
    text = re.sub(r"[0-9]", lambda m: f" {DIGITS[m[0]]} ", re.sub(r"\b10\b", "dix", text).replace("$", " dollar"))
    text = unicodedata.normalize("NFD", text.lower().replace("’", "'"))
    return " ".join(re.findall(r"[a-z0-9]+", "".join(c for c in text if not unicodedata.combining(c))))


def make(voices: Path, out: Path, part: int, parts: int, only: str) -> None:
    from piper_tts import PiperVoice, SynthesisConfig
    out.mkdir(parents=True, exist_ok=True)
    voice = PiperVoice.load(voices / "fr_FR-siwis-medium.onnx")
    todo = {k: v for k, v in list(lines().items())[part::parts] if not only or k in only.split(",")}
    for name, (text, speed) in todo.items():
        text = text if text[-1] in ".!?" else text + "."
        with wave.open(str(out / f"{name}.wav"), "wb") as f:
            voice.synthesize_wav(text, f, syn_config=SynthesisConfig(length_scale=speed, noise_scale=0.4, noise_w_scale=0.4))
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(out / f"{name}.wav"), "-af", "adelay=80,apad=pad_dur=0.15,loudnorm=I=-18", "-ar", "22050", "-b:a", "32k", str(out / f"{name}.mp3")], check=True)
        (out / f"{name}.wav").unlink()
    print(len(todo), "recordings")


def check(out: Path, model: str, part: int, parts: int, only: str) -> int:
    """What a listening program hears, against what was meant. A low match means a person should listen."""
    import numpy
    from faster_whisper import WhisperModel
    ear, todo = WhisperModel(model, device="cpu", compute_type="int8", cpu_threads=2, num_workers=2), {k: v[0] for k, v in list(lines().items())[part::parts] if not only or k in only.split(",")}

    def listen(name: str) -> str | None:
        raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(out / f"{name}.mp3"), "-f", "f32le", "-ac", "1", "-ar", "16000", "-"], check=True, capture_output=True).stdout
        heard = " ".join(s.text for s in ear.transcribe(numpy.frombuffer(raw, numpy.float32), language="fr", beam_size=3)[0]).strip()
        match = difflib.SequenceMatcher(None, plain(todo[name]), plain(heard)).ratio()
        return None if match >= 0.8 else f"{name}: meant \"{todo[name]}\", heard \"{heard}\" ({match:.0%})"

    with ThreadPoolExecutor(2) as pool:
        odd = []
        for x in pool.map(listen, todo):
            if x:
                odd.append(x)
                print(x, flush=True)
    print(f"{len(todo) - len(odd)} of {len(todo)} heard as written. Listen to the ones above yourself.")
    return 0


def page(out: Path, one_file: Path | None) -> None:
    """The course as one page that works offline: next to its audio folder, or as a single file with the sound inside."""
    out.mkdir(parents=True, exist_ok=True)
    data = COURSE.read_text(encoding="utf-8").replace("<", "\\u003c")
    html = COURSE.with_name("course_page.html").read_text(encoding="utf-8").replace("/*COURSE*/", data)
    (out / "index.html").write_text(html, encoding="utf-8")
    if one_file:
        sound = {f.stem: base64.b64encode(f.read_bytes()).decode() for f in sorted((out / "audio").glob("*.mp3"))}
        one_file.write_text(html.replace('id="sound">{}<', f'id="sound">{json.dumps(sound)}<'), encoding="utf-8")
        unit = {x["id"]: x["unit"] for x in json.loads(data)["lessons"]}
        web = one_file.parent / "sound"  # for a web host: one sound file per unit
        web.mkdir(exist_ok=True)
        for u in sorted(set(unit.values())):
            (web / f"unit-{u}.json").write_text(json.dumps({k: v for k, v in sound.items() if unit[k.split("-")[0]] == u}), encoding="utf-8")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("action", choices=["page", "make", "check"])
    p.add_argument("--voices", type=Path)
    p.add_argument("--one-file", type=Path, help="page: also write one HTML file with the sound inside")
    p.add_argument("--listener", default="small", help="a faster-whisper model name or folder")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--part", default="0/1", help="make, check: 0/2 and 1/2 split the work in two")
    p.add_argument("--only", default="", help="only these recordings, for example L26-r3,L32-d4")
    a = p.parse_args()
    if a.action == "page":
        sys.exit(page(a.out, a.one_file))
    sys.exit(make(a.voices, a.out, *map(int, a.part.split("/")), a.only) if a.action == "make" else check(a.out, a.listener, *map(int, a.part.split("/")), a.only))
