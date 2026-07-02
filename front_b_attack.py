"""
Mat tran B - Pha su "thang hang offset" cua Dejavu.

Y tuong: chia audio thanh cac doan ngan (~chunk_sec giay), moi doan resample
voi mot he so toc do lech NGAU NHIEN trong khoang [-max_dev, +max_dev].
=> offset giua ban bien the va ban goc troi kieu random-walk theo thoi gian,
   khien cac hash con song sot roi vao NHIEU gia tri offset_diff khac nhau
   -> co che "bo phieu theo offset thang hang" cua Dejavu bi vo vun.
Cao do chi dao dong nhe (+/- max_dev) nen nghe van kha giong ban goc.
"""
import os

import numpy as np
from scipy.io import wavfile

import dejavu.logic.decoder as decoder
from dejavu import Dejavu
from dejavu.logic.recognizer.file_recognizer import FileRecognizer

config = {
    "database": {"host": "db", "user": "postgres", "password": "password", "database": "dejavu"},
    "database_type": "postgres"
}

ORIGINAL = "mp3/Sean-Fournier--Falling-For-You.mp3"
OUT = "/tmp/frontb"
os.makedirs(OUT, exist_ok=True)


def front_b(input_path: str, out_path: str, chunk_sec: float = 1.0,
            max_dev: float = 0.05, seed: int = 0) -> str:
    """Ap dung Mat tran B len input_path, ghi ra out_path (wav). Tra ve out_path."""
    channels, fs, _ = decoder.read(input_path)
    rng = np.random.default_rng(seed)
    chunk = max(1, int(chunk_sec * fs))
    n = len(channels[0])
    nchunks = (n + chunk - 1) // chunk
    # dung CUNG bo he so cho moi kenh de giu stereo dong bo
    rates = 1.0 + rng.uniform(-max_dev, max_dev, size=nchunks)

    out_channels = []
    for ch in channels:
        pieces = []
        for i, r in enumerate(rates):
            seg = ch[i * chunk:(i + 1) * chunk].astype(np.float64)
            if len(seg) < 2:
                pieces.append(seg)
                continue
            new_len = max(1, int(round(len(seg) / r)))
            x_old = np.linspace(0.0, 1.0, len(seg))
            x_new = np.linspace(0.0, 1.0, new_len)
            pieces.append(np.interp(x_new, x_old, seg))
        out_channels.append(np.concatenate(pieces))

    m = min(len(c) for c in out_channels)
    stereo = np.stack([c[:m] for c in out_channels], axis=-1)
    stereo = np.clip(stereo, -32768, 32767).astype(np.int16)
    wavfile.write(out_path, fs, stereo)
    return out_path


def recognize_top(djv, path):
    res = djv.recognize(FileRecognizer, path)
    r = res.get("results", [])
    return r[0] if r else None


if __name__ == "__main__":
    djv = Dejavu(config)

    # --- DB sach, fingerprint TOAN BO mp3/ (goc + cac bai lam nhieu phan tam) ---
    songs = djv.get_fingerprinted_songs()
    if songs:
        djv.delete_songs_by_id([s["song_id"] for s in songs])
        djv = Dejavu(config)
    djv.fingerprint_directory("mp3", [".mp3"])

    orig_name = decoder.get_audio_name_from_path(ORIGINAL)
    total = next(s["total_hashes"] for s in djv.get_fingerprinted_songs()
                 if s["song_name"] == orig_name)
    print(f"DB co {len(djv.get_fingerprinted_songs())} bai. Ban goc '{orig_name}' = {total} hashes")
    print(f"Target nhan dien dung phai la: {orig_name}\n")

    # --- Sweep cuong do Mat tran B ---
    # (chunk_sec, max_dev)
    SWEEP = [
        (1.0, 0.00),   # 0% = gan nhu ban goc (chi cat doan) -> doi chieu
        (1.0, 0.01),   # +/-1%
        (1.0, 0.02),
        (1.0, 0.03),
        (0.5, 0.03),   # doan ngan hon -> troi nhanh hon
        (1.0, 0.05),
        (0.5, 0.05),
        (0.5, 0.08),
        (0.3, 0.10),
    ]

    print(f"{'chunk':>6}{'max_dev':>8}{'hash khop':>11}{'input_conf':>12}{'fp_conf':>9}   ket qua nhan dien")
    print("-" * 78)
    for chunk_sec, dev in SWEEP:
        out = os.path.join(OUT, f"b_{chunk_sec}_{dev}.wav")
        front_b(ORIGINAL, out, chunk_sec=chunk_sec, max_dev=dev, seed=42)
        top = recognize_top(djv, out)
        if top is None:
            verdict = "KHONG nhan ra (rong)"
            print(f"{chunk_sec:>6}{dev:>8.2f}{0:>11}{'-':>12}{'-':>9}   {verdict}")
        else:
            nm = top["song_name"].decode("utf8") if isinstance(top["song_name"], bytes) else top["song_name"]
            ok = "DUNG" if nm == orig_name else f"SAI -> {nm}"
            print(f"{chunk_sec:>6}{dev:>8.2f}{top['hashes_matched_in_input']:>11}"
                  f"{top['input_confidence']:>12}{top['fingerprinted_confidence']:>9}   {ok}")
