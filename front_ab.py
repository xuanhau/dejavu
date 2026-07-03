"""
front_ab.py - Ket hop Mat tran A + B mot cach "trong suot" voi tai nguoi.

Muc tieu: pha fingerprint manh hon front_b.py nhung nghe binh thuong VAN kho nhan ra
khac biet (khong chói tai, khong vong, khong on).

Gom 2 lop, deu la nhung phep it lo nhat:
  * Lop B (time-warp DAO DONG zero-drift) -> pha THANG HANG OFFSET ma KHONG lam troi phu de:
    toc do phat dao dong len/xuong quanh 1, tich phan ve 0 => do dai giu nguyen tuyet doi.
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
import json
import os
import subprocess
import tempfile

import numpy as np
from pydub import AudioSegment


def random_warp(input_path: str, dev: float, chunk: float, seed: int):
    """Lop B (zero-drift): time-warp dao dong quanh rate=1, tich phan ve 0 nen KHONG troi.

    Toc do phat tuc thoi r(t) = 1 + tong cac sin bien do nho (trung binh = 0). Dich chuyen
    thoi gian d(t) = tich phan (r-1) => bi CHAN va tuan hoan, khong cong don => phu de khong
    lech, va so mau ra = so mau vao => do dai giu nguyen tuyet doi.

    `chunk` duoc dien giai lai la CHU KY dao dong co ban (giay). Tra ve (interleaved_int16, fs, nch, sw).
    """
    audio = AudioSegment.from_file(input_path)
    fs, nch, sw = audio.frame_rate, audio.channels, audio.sample_width
    samples = np.array(audio.get_array_of_samples()).reshape((-1, nch)).astype(np.float64)
    n = samples.shape[0]

    if dev <= 0 or n < 2:
        interleaved = np.clip(np.round(samples.reshape(-1)), -32768, 32767).astype(np.int16)
        return interleaved, fs, nch, sw

    t = np.arange(n) / fs                      # thoi gian dau ra (giay) cho tung mau
    base_T = max(0.05, chunk)                  # chu ky co ban (giay)
    rng = np.random.default_rng(seed)

    # Nhieu sin chu ky khac nhau (khong cong huong) => warp phong phu ma van zero-drift.
    comps = [(0.6, base_T), (0.25, base_T / 1.7), (0.15, base_T * 1.3)]
    disp = np.zeros(n)                          # dich chuyen thoi gian d(t), don vi giay
    for w, T in comps:
        phi = rng.uniform(0, 2 * np.pi)
        amp = dev * w                          # bien do rate cua thanh phan nay
        # r_k(t) = amp*sin(2*pi*t/T + phi) => d_k(t) = -(amp*T/2pi)*(cos(...) - cos(phi))
        disp += -(amp * T / (2 * np.pi)) * (np.cos(2 * np.pi * t / T + phi) - np.cos(phi))

    # Vi tri lay mau tren tin hieu goc (theo mau), bam trong [0, n-1] => giu nguyen so mau.
    src = np.clip(np.arange(n) + disp * fs, 0, n - 1)
    i0 = np.floor(src).astype(np.int64)
    i1 = np.minimum(i0 + 1, n - 1)
    frac = (src - i0)[:, None]

    out = samples[i0] * (1 - frac) + samples[i1] * frac   # noi suy tuyen tinh tren tung kenh
    interleaved = np.clip(np.round(out.reshape(-1)), -32768, 32767).astype(np.int16)
    return interleaved, fs, nch, sw


def _eq_dither_filters(eq_db: float, eq_bands: int, seed: int):
    """Dither EQ vi mo: random gain nho tren nhieu dai hep => hat cac dinh pho on dinh
    ra khoi vi tri 'cuc dai cuc bo' cua Dejavu. Tra ve list chuoi filter 'equalizer'."""
    if not eq_db or eq_db <= 0 or eq_bands <= 0:
        return []
    rng = np.random.default_rng(seed + 12345)          # seed rieng, doc lap voi warp
    freqs = np.geomspace(100, 12000, eq_bands)          # dai log 100Hz -> 12kHz
    out = []
    for f0 in freqs:
        g = rng.uniform(-eq_db, eq_db)
        out.append(f"equalizer=f={f0:.0f}:width_type=o:w=0.5:g={g:.2f}")
    return out


def front_ab(input_path: str, output_path: str, pitch: float = 0.02, dev: float = 0.015,
             chunk: float = 0.75, lowpass: int = 0, seed: int = 42,
             vibrato_hz: float = 0.0, vibrato_depth: float = 0.0,
             eq_db: float = 0.0, eq_bands: int = 24, mp3_bitrate: str = "192k") -> str:
    # --- Lop B ---
    interleaved, fs, nch, sw = random_warp(input_path, dev, chunk, seed)
    n_target = len(interleaved) // nch          # so mau/kenh goc => moc ep do dai chinh xac
    seg_b = AudioSegment(data=interleaved.tobytes(), sample_width=sw, frame_rate=fs, channels=nch)

    tmp_wav = tempfile.mktemp(suffix=".wav")
    seg_b.export(tmp_wav, format="wav")

    # --- Lop A: cac phep GIU NGUYEN do dai (pitch, vibrato, EQ dither, lowpass) ---
    filters = []
    if pitch and abs(pitch) > 1e-6:
        pf = 1.0 + pitch
        filters.append(f"asetrate={int(fs * pf)}")
        filters.append(f"aresample={fs}")
        filters.append(f"atempo={1.0 / pf:.6f}")
    if vibrato_depth and vibrato_depth > 0:      # pitch bien thien theo tg => pha loi cung
        filters.append(f"vibrato=f={vibrato_hz}:d={vibrato_depth}")
    filters += _eq_dither_filters(eq_db, eq_bands, seed)
    if lowpass and lowpass > 0:
        filters.append(f"lowpass=f={lowpass}")

    # Ep do dai chinh xac = n_target mau (thieu -> apad im lang o cuoi; du -> atrim cat).
    # Bu lai sai so lam tron cua khau pitch/atempo/resample => lech ve dung 0.0ms.
    if filters:
        filters.append("apad")
        filters.append(f"atrim=end_sample={n_target}")

    fmt = output_path.rsplit(".", 1)[-1].lower()
    # MP3: encode CBR + BO Xing header (-write_xing 0) de Windows Media Player doc dung
    # do dai (WMP tin so frame trong Xing header, hay bi sai -> bo di, buoc tinh theo bitrate).
    enc = ["-c:a", "libmp3lame", "-b:a", mp3_bitrate, "-write_xing", "0"] if fmt == "mp3" else []
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", tmp_wav]
    if filters:
        cmd += ["-af", ",".join(filters)]
    cmd += enc + [output_path]
    subprocess.run(cmd, check=True)
    os.remove(tmp_wav)

    dur = AudioSegment.from_file(output_path).duration_seconds
    vib = f"{vibrato_hz}Hz/d{vibrato_depth}" if vibrato_depth > 0 else "off"
    eq = f"+/-{eq_db}dB x{eq_bands}" if eq_db > 0 else "off"
    print(f"[front_ab] input : {input_path}")
    print(f"[front_ab] output: {output_path}  ({dur:.1f}s, {fmt})")
    print(f"[front_ab] A pitch=+{pitch*100:.1f}% vibrato={vib} eq={eq} lowpass={lowpass or 'off'} | "
          f"B warp=+/-{dev*100:.1f}% chuky={chunk}s (zero-drift) seed={seed}")
    return output_path


# Gia tri mac dinh goc (dung khi khong co config va khong truyen CLI).
DEFAULTS = {"pitch": 0.02, "dev": 0.015, "chunk": 0.75, "lowpass": 0, "seed": 42,
            "vibrato_hz": 5.0, "vibrato_depth": 0.0, "eq_db": 0.0, "eq_bands": 24,
            "mp3_bitrate": "192k"}


def load_config(path: str) -> dict:
    """Doc file JSON config, tra ve dict cac tham so (chi giu key hop le)."""
    if not path or not os.path.isfile(path):
        return {}
    with open(path) as f:
        data = json.load(f)
    return {k: data[k] for k in DEFAULTS if k in data}


def front_ab_from_config(input_path: str, output_path: str,
                         config_path: str = "front_ab.cnf.json", **overrides) -> str:
    """Goi front_ab nhung MAC DINH nap tham so tu file config JSON.

    Uu tien: overrides (truyen tay) > file config > DEFAULTS goc. Chi truyen override
    nhung key ban muon doi; con lai lay tu config. Dung cho script goi ham (vd test_harden.py).
    """
    cfg = {**DEFAULTS, **load_config(config_path)}
    cfg.update({k: v for k, v in overrides.items() if v is not None})
    return front_ab(input_path, output_path, **{k: cfg[k] for k in DEFAULTS})


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="Ket hop Mat tran A + B (trong suot voi tai nguoi).")
    p.add_argument("input")
    p.add_argument("output")
    p.add_argument("--config", default="front_ab.cnf.json",
                   help="File JSON chua cac tham so (mac dinh: front_ab.cnf.json neu co)")
    # default=None de phan biet "nguoi dung co truyen CLI" hay khong.
    p.add_argument("--pitch", type=float, default=None,
                   help="Lop A: pitch-shift toan cuc, 0.02 = +2%% (giu nguyen toc do). 0 = tat")
    p.add_argument("--dev", type=float, default=None, help="Lop B: bien do warp dao dong, 0.015 = +/-1.5%%")
    p.add_argument("--chunk", type=float, default=None, help="Lop B: chu ky dao dong warp (giay), vd 3.0")
    p.add_argument("--lowpass", type=int, default=None, help="Lop A tuy chon: cat tan so cao tren N Hz (0=tat)")
    p.add_argument("--seed", type=int, default=None)
    p.add_argument("--vibrato-hz", type=float, default=None, dest="vibrato_hz",
                   help="Lop A: tan so vibrato (Hz), vd 5. Chi tac dung khi vibrato-depth>0")
    p.add_argument("--vibrato-depth", type=float, default=None, dest="vibrato_depth",
                   help="Lop A: do sau vibrato 0..1 (pitch bien thien theo tg). 0=tat, vd 0.15")
    p.add_argument("--eq-db", type=float, default=None, dest="eq_db",
                   help="Lop A: bien do dither EQ (dB) tren cac dai hep. 0=tat, vd 1.0")
    p.add_argument("--eq-bands", type=int, default=None, dest="eq_bands",
                   help="Lop A: so dai EQ (mac dinh 24)")
    p.add_argument("--mp3-bitrate", type=str, default=None, dest="mp3_bitrate",
                   help="Bitrate CBR khi xuat .mp3 (mac dinh 192k). Xuat CBR + bo Xing header")
    args = p.parse_args()

    # CLI (khac None) override config; con lai front_ab_from_config lo (config > DEFAULTS).
    overrides = {k: getattr(args, k) for k in DEFAULTS}
    front_ab_from_config(args.input, args.output, config_path=args.config, **overrides)
