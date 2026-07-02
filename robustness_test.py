import os
import subprocess

import dejavu.logic.decoder as decoder
from dejavu import Dejavu
from dejavu.logic.recognizer.file_recognizer import FileRecognizer

config = {
    "database": {"host": "db", "user": "postgres", "password": "password", "database": "dejavu"},
    "database_type": "postgres"
}

ORIGINAL = "mp3/Sean-Fournier--Falling-For-You.mp3"
OUT = "/tmp/variants"
os.makedirs(OUT, exist_ok=True)


def ff(args, outfile):
    """Chay ffmpeg tao mot bien the, tra ve duong dan."""
    path = os.path.join(OUT, outfile)
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", ORIGINAL] + args + [path]
    subprocess.run(cmd, check=True)
    return path


# (ten mo ta, danh sach tham so ffmpeg, ten file ra)
TRANSFORMS = [
    ("Ban goc (khong doi)",          ["-c", "copy"],                                              "orig.mp3"),
    ("Cat 15s giua bai",             ["-ss", "30", "-t", "15"],                                   "cut.mp3"),
    ("Giam am luong 70%",            ["-af", "volume=0.3"],                                       "quiet.mp3"),
    ("Nen mp3 32kbps",               ["-b:a", "32k"],                                             "lowbr.mp3"),
    ("Them nhieu trang",             ["-filter_complex",
                                      "anoisesrc=d=300:c=white:a=0.05[n];[0:a][n]amix=inputs=2:duration=shortest"],
                                                                                                  "noise.mp3"),
    ("Tang tempo 8% (giu cao do)",   ["-af", "atempo=1.08"],                                      "fast.mp3"),
    ("Doi cao do +5% (nhanh hon)",   ["-af", "asetrate=46305,aresample=44100"],                   "pitch.mp3"),
]


def recognize(djv, path):
    res = djv.recognize(FileRecognizer, path)
    r = res.get("results", [])
    if not r:
        return None
    return r[0]


if __name__ == "__main__":
    djv = Dejavu(config)

    # DB sach, chi fingerprint DUY NHAT ban goc
    songs = djv.get_fingerprinted_songs()
    if songs:
        djv.delete_songs_by_id([s["song_id"] for s in songs])
        djv = Dejavu(config)
    # fingerprint thu cong (ne bug cua fingerprint_file trong repo)
    song_name = decoder.get_audio_name_from_path(ORIGINAL)
    fingerprints, file_hash = Dejavu.get_file_fingerprints(ORIGINAL, djv.limit, print_output=False)
    sid = djv.db.insert_song(song_name, file_hash, len(fingerprints))
    djv.db.insert_hashes(sid, fingerprints)
    djv.db.set_song_fingerprinted(sid)
    total_db = djv.get_fingerprinted_songs()[0]["total_hashes"]
    print(f"Da fingerprint ban goc: {total_db} hashes\n")

    print(f"{'Bien the':<28}{'hash khop':>10}{'input_conf':>12}{'fp_conf':>10}{'offset(s)':>11}  nhan dien")
    print("-" * 90)
    for name, args, outfile in TRANSFORMS:
        try:
            path = ff(args, outfile)
        except subprocess.CalledProcessError:
            print(f"{name:<28}  (ffmpeg loi, bo qua)")
            continue
        top = recognize(djv, path)
        if top is None:
            print(f"{name:<28}{'0':>10}{'-':>12}{'-':>10}{'-':>11}  KHONG nhan ra")
        else:
            nm = top["song_name"].decode("utf8") if isinstance(top["song_name"], bytes) else top["song_name"]
            print(f"{name:<28}{top['hashes_matched_in_input']:>10}"
                  f"{top['input_confidence']:>12}{top['fingerprinted_confidence']:>10}"
                  f"{top['offset_seconds']:>11}  {nm}")
