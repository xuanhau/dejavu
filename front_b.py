"""
front_b.py - Cong cu "Mat tran B": pha su THANG HANG OFFSET cua audio fingerprint (Dejavu).

Nguyen ly:
    Chia audio thanh cac doan ngan (~chunk giay). Moi doan duoc resample voi mot he so
    toc do lech NGAU NHIEN trong khoang [-dev, +dev]. Vi mean ~ 1.0 nen do dai tong the
    gan nhu giu nguyen, nhung offset thoi gian giua ban bien the va ban goc TROI kieu
    random-walk. Hau qua: cac hash con song sot roi vao NHIEU gia tri offset_diff khac
    nhau -> co che "bo phieu theo offset thang hang" cua Dejavu bi vo vun -> diem tin cay
    (confidence) sut manh, du phan lon hash van ton tai. Cao do chi dao dong nhe (+/- dev)
    nen tai nguoi nghe van thay kha giong ban goc.

Cach dung (chay trong container Docker cua du an):
    python front_b.py <input.mp3> <output.mp3|wav> [--dev 0.03] [--chunk 1.0] [--seed 42]

Vi du:
    python front_b.py mp3/Sean-Fournier--Falling-For-You.mp3 sean_b_dev03.mp3 --dev 0.03
"""
import argparse

import numpy as np
from pydub import AudioSegment


def front_b(input_path: str, output_path: str, dev: float = 0.03,
            chunk: float = 1.0, seed: int = 42) -> str:
    """
    Ap dung Mat tran B len file audio.

    :param input_path:  duong dan audio dau vao (mp3/wav/...).
    :param output_path: duong dan xuat ra (dinh dang suy ra tu duoi file: .mp3 / .wav).
    :param dev:   bien do lech toc do toi da moi doan (0.03 = +/-3%).
    :param chunk: do dai moi doan, tinh bang giay (cang nho -> offset troi cang nhanh).
    :param seed:  seed ngau nhien (de tai lap duoc ket qua).
    :return: output_path
    """
    audio = AudioSegment.from_file(input_path)
    fs = audio.frame_rate
    nch = audio.channels
    sw = audio.sample_width  # bytes/sample (thuong 2 = int16)

    # Lay mang mau, tach thanh cac kenh: shape (n_samples, nch)
    samples = np.array(audio.get_array_of_samples())
    samples = samples.reshape((-1, nch))

    rng = np.random.default_rng(seed)
    chunk_n = max(1, int(chunk * fs))
    n = samples.shape[0]
    nchunks = (n + chunk_n - 1) // chunk_n
    # CUNG bo he so cho moi kenh -> giu stereo dong bo
    rates = 1.0 + rng.uniform(-dev, dev, size=nchunks)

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
            x_old = np.linspace(0.0, 1.0, len(seg))
            x_new = np.linspace(0.0, 1.0, new_len)
            pieces.append(np.interp(x_new, x_old, seg))
        out_cols.append(np.concatenate(pieces))

    m = min(len(c) for c in out_cols)
    interleaved = np.stack([c[:m] for c in out_cols], axis=-1).reshape(-1)
    interleaved = np.clip(np.round(interleaved), -32768, 32767).astype(np.int16)

    out_audio = AudioSegment(
        data=interleaved.tobytes(),
        sample_width=sw,
        frame_rate=fs,
        channels=nch,
    )
    fmt = output_path.rsplit(".", 1)[-1].lower()
    out_audio.export(output_path, format=fmt)

    dur_in = len(audio) / 1000.0
    dur_out = out_audio.duration_seconds
    print(f"[front_b] input : {input_path}  ({dur_in:.1f}s, {fs} Hz, {nch}ch)")
    print(f"[front_b] output: {output_path}  ({dur_out:.1f}s)")
    print(f"[front_b] tham so: dev=+/-{dev*100:.1f}%  chunk={chunk}s  seed={seed}  ({nchunks} doan)")
    return output_path


if __name__ == "__main__":
    p = argparse.ArgumentParser(
        description="Mat tran B - pha thang hang offset cua audio fingerprint.")
    p.add_argument("input", help="File audio dau vao (mp3/wav)")
    p.add_argument("output", help="File xuat ra (mp3 hoac wav)")
    p.add_argument("--dev", type=float, default=0.03,
                   help="Bien do lech toc do toi da moi doan, vd 0.03 = +/-3%% (mac dinh 0.03)")
    p.add_argument("--chunk", type=float, default=1.0,
                   help="Do dai moi doan (giay), cang nho offset troi cang nhanh (mac dinh 1.0)")
    p.add_argument("--seed", type=int, default=42, help="Seed ngau nhien (mac dinh 42)")
    args = p.parse_args()

    front_b(args.input, args.output, dev=args.dev, chunk=args.chunk, seed=args.seed)
