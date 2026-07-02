# Hướng dẫn kiểm nghiệm Mặt trận B — Phá thẳng hàng offset của Dejavu

Tài liệu này mô tả quy trình thử nghiệm: fingerprint bản gốc → tạo bản audio bị phá bằng
**Mặt trận B** (time-warp ngẫu nhiên theo đoạn) → nhận diện lại để xem tỷ lệ khớp tụt bao nhiêu.

> Tất cả lệnh chạy từ thư mục dự án: `d:\Hautx\Yt\Document\dejavu-master`
> Yêu cầu: Docker Desktop đang chạy (dịch vụ `db` + `python` đã `docker-compose up -d`).

---

## Nguyên lý Mặt trận B

Fingerprint của Dejavu là các cặp `(freq1, freq2, t_delta)` của **đỉnh tần số**, và nhận diện
dựa trên việc **"bỏ phiếu" các hash cùng một `offset_diff` (thẳng hàng thời gian)**.

Mặt trận B chia audio thành các đoạn ngắn (~`chunk` giây), mỗi đoạn resample với tốc độ lệch
**ngẫu nhiên** trong khoảng `[-dev, +dev]`. Kết quả: offset giữa bản biến thể và bản gốc **trôi
kiểu random-walk** → các hash sống sót rơi vào **nhiều offset khác nhau** → cơ chế bỏ phiếu bị
vỡ vụn → **điểm tin cậy sụt mạnh** dù phần lớn hash vẫn tồn tại. Cao độ chỉ dao động nhẹ (±`dev`)
nên tai người vẫn thấy khá giống bản gốc.

---

## Bước 1 — Fingerprint bản gốc vào DB (làm 1 lần)

```powershell
docker-compose run --rm python python dejavu.py --config dejavu_pg.cnf --fingerprint mp3 mp3
```

- Fingerprint tất cả file `.mp3` trong thư mục `mp3/`. File nào đã fingerprint sẽ tự bỏ qua.
- Cú pháp: `--fingerprint <thư_mục> <phần_mở_rộng>`

---

## Bước 2 — Tạo bản bị phá bằng Mặt trận B

```powershell
docker-compose run --rm python python front_b.py mp3/Sean-Fournier--Falling-For-You.mp3 sean_b_dev03.mp3 --dev 0.03
```

- Cú pháp: `python front_b.py <input> <output> [--dev X] [--chunk Y] [--seed Z]`
- File output (`sean_b_dev03.mp3`) xuất ra thư mục dự án → **mở nghe được ngay trên Windows**.
- Có thể đổi đuôi output thành `.wav` để tránh nhiễu do nén mp3.

---

## Bước 3 — Nhận diện bản đã phá

```powershell
docker-compose run --rm python python dejavu.py --config dejavu_pg.cnf --recognize file sean_b_dev03.mp3
```

Nhìn `input_confidence` / `fingerprinted_confidence` trong kết quả để so với bản gốc (bản gốc = 1.0).

**Kết quả tham chiếu** (bài Sean, `--dev 0.03`):

| | Bản gốc | Bản B (±3%) |
|---|---|---|
| input_confidence | 1.00 | ~0.21 |
| fingerprinted_confidence | 1.00 | ~0.20 |
| Nhận diện | Đúng | Vẫn đúng bài |

→ ±3% (gần như không nghe ra) đã đánh sập ~80% điểm tin cậy.

---

## Bước 4 — Điều chỉnh tham số để kiểm chứng

Đổi `--dev` và `--chunk` rồi lặp lại Bước 2–3:

```powershell
# Nhẹ (±1%) - gần như không nghe ra
docker-compose run --rm python python front_b.py mp3/Sean-Fournier--Falling-For-You.mp3 sean_b_dev01.mp3 --dev 0.01
docker-compose run --rm python python dejavu.py --config dejavu_pg.cnf --recognize file sean_b_dev01.mp3

# Mạnh hơn (±8%, đoạn ngắn 0.5s) - offset trôi nhanh hơn
docker-compose run --rm python python front_b.py mp3/Sean-Fournier--Falling-For-You.mp3 sean_b_dev08.mp3 --dev 0.08 --chunk 0.5
docker-compose run --rm python python dejavu.py --config dejavu_pg.cnf --recognize file sean_b_dev08.mp3
```

### Ý nghĩa các tham số

| Tham số | Tác dụng | Gợi ý thử |
|---|---|---|
| `--dev` | Biên độ lệch tốc độ mỗi đoạn (0.03 = ±3%). Càng lớn → phá càng mạnh nhưng càng dễ nghe warble | 0.01 → 0.15 |
| `--chunk` | Độ dài mỗi đoạn (giây). Càng **nhỏ** → offset trôi càng nhanh → phá mạnh hơn | 1.0 → 0.2 |
| `--seed` | Đổi số ngẫu nhiên để ra một biến thể khác cùng cường độ | bất kỳ |

---

## Ghi chú

- **Bản gốc**: `mp3/Sean-Fournier--Falling-For-You.mp3` — **Bản đã phá**: `sean_b_dev03.mp3` (thư mục gốc).
- Dejavu **không có ngưỡng tin cậy tối thiểu** → luôn trả về bài top-1 dù điểm rất thấp. Nếu hệ
  thống thật đặt ngưỡng (vd `confidence > 0.3`), bản B ~0.20 đã coi như **không nhận diện được**.
- Mặt trận B một mình khó gây **nhận nhầm** khi DB toàn bài khác biệt; muốn đẩy tới ngưỡng nhận
  nhầm/bó tay hẳn thì kết hợp thêm **Mặt trận A** (pitch-shift + nén bitrate) để xóa bớt hash.

---

## Chi tiết kỹ thuật `front_b.py`

### Thuật toán (từng bước)

1. **Đọc audio** bằng `pydub` → lấy mảng mẫu, tách thành các kênh: `shape = (n_samples, nch)`,
   cùng `frame_rate` (fs) và `sample_width`.
2. **Chia thành các đoạn** dài `chunk` giây → `chunk_n = chunk * fs` mẫu/đoạn.
3. **Sinh hệ số tốc độ ngẫu nhiên** cho mỗi đoạn:
   `rates[i] = 1 + uniform(-dev, +dev)` (dùng chung cho mọi kênh để giữ stereo đồng bộ).
4. **Resample từng đoạn** theo hệ số của nó bằng nội suy tuyến tính (`numpy.interp`):
   đoạn dài `len` mẫu → thành `round(len / rate)` mẫu. `rate > 1` → đoạn ngắn lại (nhanh hơn);
   `rate < 1` → đoạn dài ra (chậm hơn).
5. **Nối các đoạn** lại, ghép kênh, ép kiểu `int16`, rồi **xuất file** (định dạng theo đuôi output).

### Vì sao phá được nhận diện?

- Mỗi đoạn bị **dịch/co giãn thời gian một lượng khác nhau** → offset giữa bản biến thể và bản gốc
  **trôi kiểu random-walk** theo thời gian.
- Nhận diện của Dejavu thắng nhờ **nhiều hash cùng một `offset_diff` (thẳng hàng)**. Khi offset trôi,
  các hash sống sót **rơi vào nhiều `offset_diff` khác nhau** → không nhóm nào gom đủ phiếu → **điểm
  tin cậy sụt mạnh** (dù phần lớn hash vẫn tồn tại — khác với Mặt trận A là xóa hẳn hash).

### Tham số & khoảng giá trị

| Tham số | Mặc định | Ý nghĩa | Khoảng thử |
|---|---|---|---|
| `input` | — | File audio đầu vào (mp3/wav/...) | — |
| `output` | — | File xuất ra; **`.wav`** = không nén (cô lập đúng ảnh hưởng B), `.mp3` = có nén thêm | — |
| `--dev` | `0.03` | Biên độ lệch tốc độ mỗi đoạn (0.03 = ±3%). Càng lớn → phá càng mạnh, càng dễ nghe "rung" | 0.01 → 0.15 |
| `--chunk` | `1.0` | Độ dài mỗi đoạn (giây). Càng **nhỏ** → offset trôi càng nhanh → phá mạnh hơn | 1.0 → 0.2 |
| `--seed` | `42` | Seed ngẫu nhiên; đổi seed → biến thể khác cùng cường độ (tái lập được) | bất kỳ |

### Đặc điểm quan trọng

- **Độ dài gần như không đổi:** vì trung bình `rate ≈ 1`. (Chỉ dài thêm ~0.05% do bất đẳng thức
  Jensen: trung bình của `1/rate` luôn hơi > 1). Nếu trình phát báo lệch vài giây → đó là **lỗi ước
  lượng thời lượng của mp3 tái mã hóa**, không phải audio dài thật.
- **Xuất `.mp3` bị nén lại ~128 kbps** (mặc định pydub) → **vô tình lẫn một chút Mặt trận A**. Muốn
  đo riêng B → xuất **`.wav`**.
- `front_b` **ngầm chứa chút Mặt trận A**: resample mỗi đoạn cũng làm **đổi nhẹ cao độ** đoạn đó
  (±dev) — đây là tiếng "rung/dập dềnh" khi nghe.

### Kết quả tham chiếu (bài Sean, DB 6 bài)

| Cường độ | fingerprinted_confidence | Nhận diện | So với gốc |
|---|---|---|---|
| Gốc | 1.00 | Đúng | — |
| `--dev 0.01` | ~0.30 | Đúng | ↓ 70% |
| `--dev 0.03` | ~0.20 | Đúng | ↓ 80% |
| `--dev 0.10 --chunk 0.3` | ~0.18 | Đúng | ↓ 82% |

> B đơn thuần **hạ điểm mạnh nhưng khó gây nhận nhầm** (điểm chững quanh ~0.18 vì trong mỗi đoạn
> offset vẫn hằng số). Muốn đẩy tới **nhận nhầm hẳn**, kết hợp thêm Mặt trận A — xem `front_ab.py`.

---

## Chi tiết kỹ thuật `front_ab.py` (bản kết hợp A + B)

Mục tiêu: phá fingerprint **mạnh hơn** `front_b.py` — không chỉ hạ điểm mà còn đẩy tới **nhận nhầm
sang bài khác** — nhưng nghe bình thường vẫn **khó nhận ra khác biệt** (không chói tai, không vọng, không ồn).

### Gồm 2 lớp

1. **Lớp B — time-warp ngẫu nhiên theo đoạn** (giống `front_b.py`): phá thẳng hàng offset.
2. **Lớp A — pitch-shift toàn cục RẤT NHẸ, giữ nguyên tốc độ**: dịch các đỉnh tần số sang bin khác
   → **xóa bớt hash** và sinh hash lệch (có thể trùng tình cờ bài khác → gây nhận nhầm).
3. *(tuỳ chọn)* **lowpass**: cắt tần số cao → bỏ bớt đỉnh dải cao (tai người ít nhạy) → thêm hash chết.

> **Vì sao A ở đây không chói?** Pitch-shift vài % chỉ hơi khác tone, và được giữ **nguyên độ dài**
> bằng thủ thuật `asetrate` (đổi cao độ + tốc độ) rồi `atempo` (bù lại tốc độ). Đây là phép ít lộ
> nhất trong nhóm A (so với reverb/echo/nhiễu vốn nghe rõ ngay).

### Tham số & khoảng giá trị

| Tham số | Mặc định | Ý nghĩa | Khoảng thử |
|---|---|---|---|
| `input` / `output` | — | File vào / ra (nên xuất `.wav` để không lẫn nén mp3) | — |
| `--pitch` | `0.02` | **Lớp A**: pitch-shift toàn cục (0.02 = +2%, giữ nguyên tốc độ). `0` = tắt. Đòn mạnh nhất gây nhận nhầm nhưng dễ nghe nhất → giữ ≤ 3–4% | 0.01 → 0.05 |
| `--dev` | `0.015` | **Lớp B**: biên độ warp mỗi đoạn (0.015 = ±1.5%) | 0.01 → 0.05 |
| `--chunk` | `0.75` | **Lớp B**: độ dài mỗi đoạn (giây), càng nhỏ càng phá mạnh | 0.3 → 1.0 |
| `--lowpass` | `0` | **Lớp A tuỳ chọn**: cắt tần số cao trên N Hz. `15000` gần như miễn phí về cảm nhận | 0, 15000, 12000 |
| `--seed` | `42` | Seed ngẫu nhiên (tái lập được) | bất kỳ |

### Cách chạy

```powershell
# Bản mặc định (khá trong suốt): pitch +2%, warp ±1.5%
docker-compose run --rm python python front_ab.py mp3/Sean-Fournier--Falling-For-You.mp3 sean_ab.wav

# Nhận diện lại
docker-compose run --rm python python dejavu.py --config dejavu_pg.cnf --recognize file sean_ab.wav
```

### Bảng gợi ý tinh chỉnh (đánh đổi: lộ tai ↔ mức phá)

| Mục tiêu | Lệnh gợi ý (phần tham số) | Cảm nhận khi nghe |
|---|---|---|
| Tối đa trong suốt | `--pitch 0.015 --dev 0.01` | Gần như không nhận ra |
| **Cân bằng (khuyến nghị)** | `--pitch 0.02 --dev 0.015` (mặc định) | Hơi khác tone, không chói |
| Đẩy tới nhận nhầm | `--pitch 0.035 --dev 0.02 --chunk 0.5` | Nghe rõ hơn nhưng vẫn không chói |
| Thêm cắt tần cao (ẩn) | thêm `--lowpass 15000` | Tai người lớn hầu như không nghe ra |

### Kết quả tham chiếu (bài Sean, DB 6 bài)

| Phương án | Bài đúng (Sean) | Bài SAI đứng #2 | Ghi chú |
|---|---|---|---|
| Gốc | 1.00 | — | — |
| B đơn (`--dev 0.03`) | ~0.20 | ~0 | Chỉ hạ điểm |
| **A+B** (`--pitch 0.02 --dev 0.015`) | ~0.16 | Josh-Woodward **~0.11** | Bài sai trồi lên **sát** bài đúng ⚠️ |

> Điểm khác biệt cốt lõi: thêm lớp A khiến một **bài sai trồi lên gần bài đúng** → chỉ cần tăng nhẹ
> `--pitch` là có thể **lật thành nhận nhầm hẳn** — thứ mà Mặt trận B đơn thuần không làm được.

### Nguyên tắc chọn tham số

- `--pitch` = đòn hiệu quả nhất cho **nhận nhầm** (dịch đỉnh → sinh hash lệch), nhưng dễ nghe nhất → giữ ≤ 3–4%.
- `--dev` (B) = rẻ và kín → giữ 1.5–2%.
- `--lowpass 15000` = gần như miễn phí về cảm nhận mà vẫn xóa thêm hash dải cao.

---

## Các file liên quan

| File | Vai trò |
|---|---|
| `front_b.py` | Công cụ Mặt trận B (tạo bản audio bị phá) |
| `front_ab.py` | Công cụ kết hợp Mặt trận A + B (trong suốt với tai người, đẩy tới nhận nhầm) |
| `dejavu_pg.cnf` | Config kết nối Postgres (dùng cho `dejavu.py`) |
| `dejavu.py` | CLI gốc của Dejavu (fingerprint / recognize) |
| `robustness_test.py` | Script khảo sát độ bền với nhiều phép biến đổi (Mặt trận A) |
| `front_b_attack.py` | Script sweep tự động nhiều cường độ Mặt trận B |
