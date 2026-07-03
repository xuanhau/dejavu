"""Thu nghiem bac thang: do moi lop A moi (vibrato, eq dither) bao 'loi cung' them bao nhieu.
Chay trong container:  docker compose run --rm python python test_harden.py
"""
from front_ab import front_ab_from_config, load_config, DEFAULTS
from dejavu import Dejavu
from dejavu.logic.recognizer.file_recognizer import FileRecognizer
from pydub import AudioSegment as A

cfg = {"database": {"host": "db", "user": "postgres", "password": "password",
                    "database": "dejavu"}, "database_type": "postgres"}
djv = Dejavu(cfg)

SRC = "mp3/c.mp3"
CONFIG = "front_ab.cnf.json"
g = A.from_file(SRC).duration_seconds

# In cau hinh goc lay tu file config (chi de tham chieu).
print("Config JSON dang dung:", {**DEFAULTS, **load_config(CONFIG)})

# Moi test chi OVERRIDE vai key; con lai lay tu front_ab.cnf.json.
tests = [
    ("Config JSON (nguyen ban)",   {}),
    ("+ vibrato d0.15",            dict(vibrato_hz=5.0, vibrato_depth=0.15)),
    ("+ eq dither 1.0dB",          dict(eq_db=1.0)),
    ("+ eq dither 2.0dB",          dict(eq_db=2.0)),
    ("FULL vibrato+eq2.0",         dict(vibrato_hz=5.0, vibrato_depth=0.15, eq_db=2.0)),
]


def nm(x):
    return x["song_name"].decode() if isinstance(x["song_name"], bytes) else x["song_name"]


hdr = ("cau hinh", "top1", "hash", "in_conf", "top2", "hash2", "lech_ms")
print("{:<30}{:>7}{:>8}{:>9}{:>7}{:>8}{:>9}".format(*hdr))
print("-" * 80)
for name, extra in tests:
    out = "mp3/modify/step.wav"
    front_ab_from_config(SRC, out, config_path=CONFIG, **extra)   # mac dinh dung config JSON
    d = A.from_file(out).duration_seconds
    r = djv.recognize(FileRecognizer, out)["results"]
    t1 = r[0]
    t2 = r[1] if len(r) > 1 else None
    n2 = nm(t2) if t2 else "-"
    h2 = t2["hashes_matched_in_input"] if t2 else 0
    print("{:<30}{:>7}{:>8}{:>9}{:>7}{:>8}{:>9.1f}".format(
        name, nm(t1), t1["hashes_matched_in_input"], t1["input_confidence"],
        n2, h2, (d - g) * 1000))
