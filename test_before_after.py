from dejavu import Dejavu
from dejavu.logic.recognizer.file_recognizer import FileRecognizer

config = {
    "database": {"host": "db", "user": "postgres", "password": "password", "database": "dejavu"},
    "database_type": "postgres"
}

TARGET = "mp3/Sean-Fournier--Falling-For-You.mp3"


def _s(v):
    return v.decode("utf8") if isinstance(v, bytes) else v


def show(results):
    r = results.get("results", [])
    if not r:
        print("  -> KHONG nhan dien duoc (DB chua co bai nao khop)")
        return
    top = r[0]
    print(f"  -> Top match : {_s(top['song_name'])}")
    print(f"     input_confidence        = {top['input_confidence']}  (khop / tong hash cua input)")
    print(f"     fingerprinted_confidence= {top['fingerprinted_confidence']}  (khop / tong hash trong DB)")
    print(f"     hashes_matched          = {top['hashes_matched_in_input']}")


if __name__ == "__main__":
    djv = Dejavu(config)

    # --- Xoa sach DB de co diem xuat phat "trang" ---
    songs = djv.get_fingerprinted_songs()
    if songs:
        djv.delete_songs_by_id([s["song_id"] for s in songs])
        djv = Dejavu(config)  # nap lai de reset cache hash
    print(f"So bai trong DB ban dau: {len(djv.get_fingerprinted_songs())}")

    print("\n========== TRUOC khi fingerprint ==========")
    print(f"Nhan dien: {TARGET}")
    show(djv.recognize(FileRecognizer, TARGET))

    print("\n========== Fingerprint toan bo thu muc mp3/ ==========")
    djv.fingerprint_directory("mp3", [".mp3"])
    songs = djv.get_fingerprinted_songs()
    print(f"Da fingerprint {len(songs)} bai:")
    for s in songs:
        print(f"  - {_s(s['song_name'])}  ({s['total_hashes']} hashes)")

    print("\n========== SAU khi fingerprint ==========")
    print(f"Nhan dien lai: {TARGET}")
    show(djv.recognize(FileRecognizer, TARGET))
