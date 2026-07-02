"""
front_ab.py - Ket hop Mat tran A + B mot cach "trong suot" voi tai nguoi.

Muc tieu: pha fingerprint manh hon front_b.py nhung nghe binh thuong VAN kho nhan ra
khac biet (khong chói tai, khong vong, khong on).

Gom 2 lop, deu la nhung phep it lo nhat:
  * Lop B (time-warp ngau nhien theo doan)  -> pha THANG HANG OFFSET (nhu front_b.py).
  * Lop A (pitch-shift toan cuc RAT NHE, GIU NGUYEN toc do) -> dich cac dinh tan so sang
    bin khac => xoa bot hash. Pitch-shift vai % chi hoi khac tone, khong chói.
  * (tuy chon) lowpass tan so cao -> bo bot dinh dai cao (tai nguoi it nhay), them hash chet.

Pitch-shift giu nguyen do dai bang thu thuat: asetrate (doi pitch+speed) -> atempo (bu lai speed).

Cach dung (chay trong container Docker cua du an):
    python front_ab.py <input> <output.wav|mp3> [--pitch 0.02] [--dev 0.015] [--chunk 0.75]
                        [--lowpass 0] [--seed 42]

Vi du (bo mac dinh, kha trong suot):
    python front_ab.py mp3/Sean-Fournier--Falling-For-You.mp3 sean_ab.wav
"""
import argparse
import os
import subprocess
import tempfile

import numpy as np
from pydub import AudioSegment


def random_warp(input_path: str, dev: float, chunk: float, seed: int):
    """Lop B: doc audio, time-warp ngau nhien theo doan. Tra ve (interleaved_int16, fs, nch, sw)."""
    audio = AudioSegment.from_file(input_path)
    fs, nch, sw = audio.frame_rate, audio.channels, audio.sample_width
    samples = np.array(audio.get_array_of_samples()).reshape((-1, nch))

    rng = np.random.default_rng(seed)
    chunk_n = max(1, int(chunk * fs))
    nchunks = (samples.shape[0] + chunk_n - 1) // chunk_n
    rates = 1.0 + rng.uniform(-dev, dev, size=nchunks) if dev > 0 else np.ones(nchunks)

    out_cols = []
    for c in range(nch):
        col = samples[:, c].astype(np.float64)
        pieces = []
        for i, r in enumerate(rates):
            seg = col[i * chunk_n:(i + 1) * chunk_n]
            if len(seg) < 2:
                pieces.append(seg)
                continue
            new_len = max(1, int(round(len(seg) / r)))
            pieces.append(np.interp(np.linspace(0, 1, new_len), np.linspace(0, 1, len(seg)), seg))
        out_cols.append(np.concatenate(pieces))

    m = min(len(c) for c in out_cols)
    interleaved = np.stack([c[:m] for c in out_cols], axis=-1).reshape(-1)
    interleaved = np.clip(np.round(interleaved), -32768, 32767).astype(np.int16)
    return interleaved, fs, nch, sw


def front_ab(input_path: str, output_path: str, pitch: float = 0.02, dev: float = 0.015,
             chunk: float = 0.75, lowpass: int = 0, seed: int = 42) -> str:
    # --- Lop B ---
    interleaved, fs, nch, sw = random_warp(input_path, dev, chunk, seed)
    seg_b = AudioSegment(data=interleaved.tobytes(), sample_width=sw, frame_rate=fs, channels=nch)

    tmp_wav = tempfile.mktemp(suffix=".wav")
    seg_b.export(tmp_wav, format="wav")

    # --- Lop A: pitch-shift giu nguyen do dai (+ tuy chon lowpass) ---
    filters = []
    if pitch and abs(pitch) > 1e-6:
        pf = 1.0 + pitch
        filters.append(f"asetrate={int(fs * pf)}")
        filters.append(f"aresample={fs}")
        filters.append(f"atempo={1.0 / pf:.6f}")
    if lowpass and lowpass > 0:
        filters.append(f"lowpass=f={lowpass}")

    fmt = output_path.rsplit(".", 1)[-1].lower()
    if filters:
        cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", tmp_wav,
               "-af", ",".join(filters), output_path]
    else:
        cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", tmp_wav, output_path]
    subprocess.run(cmd, check=True)
    os.remove(tmp_wav)

    dur = AudioSegment.from_file(output_path).duration_seconds
    print(f"[front_ab] input : {input_path}")
    print(f"[front_ab] output: {output_path}  ({dur:.1f}s, {fmt})")
    print(f"[front_ab] A pitch=+{pitch*100:.1f}%  lowpass={lowpass or 'off'} | "
          f"B dev=+/-{dev*100:.1f}% chunk={chunk}s seed={seed}")
    return output_path


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="Ket hop Mat tran A + B (trong suot voi tai nguoi).")
    p.add_argument("input")
    p.add_argument("output")
    p.add_argument("--pitch", type=float, default=0.02,
                   help="Lop A: pitch-shift toan cuc, 0.02 = +2%% (giu nguyen toc do). 0 = tat")
    p.add_argument("--dev", type=float, default=0.015, help="Lop B: bien do warp, 0.015 = +/-1.5%%")
    p.add_argument("--chunk", type=float, default=0.75, help="Lop B: do dai doan (giay)")
    p.add_argument("--lowpass", type=int, default=0, help="Lop A tuy chon: cat tan so cao tren N Hz (0=tat)")
    p.add_argument("--seed", type=int, default=42)
    args = p.parse_args()

    front_ab(args.input, args.output, pitch=args.pitch, dev=args.dev,
             chunk=args.chunk, lowpass=args.lowpass, seed=args.seed)
