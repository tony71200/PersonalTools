# Thiết kế checkDuplicate3.py — metadata đúng format và so sánh nhanh trên GPU

- **Ngày** 2026-11-30
- **File mới** `manager_image/checkDuplicate3.py` (không sửa `checkDuplicate2.py`)
- **Môi trường** Python 3.12, torch 2.5.1+cu121, RTX 3050 Laptop 4GB, 16 core CPU, Windows
- **Quy mô** mỗi lần quét dưới 1.000 ảnh

## Bối cảnh và nguyên nhân đã đo

- `extract_image_metadata` của v2 gộp mọi chunk PNG thành một chuỗi. Ảnh ComfyUI có thêm chunk `prompt` (graph JSON) và `workflow` (JSON UI, 19KB–105KB). Chuỗi so sánh của ảnh Krea2 dài 137.150 ký tự, trong đó prompt thật chỉ khoảng 2.700 ký tự.
- Hai ảnh Krea2 có prompt khác nhau vẫn ra `SequenceMatcher.ratio() = 0.999`, vì phần chung là JSON workflow. Với trọng số metadata mặc định 0.9, các ảnh cùng workflow bị gom nhầm vào một nhóm.
- Mỗi cặp Krea2 mất 2,68 giây cho `SequenceMatcher`. 62 ảnh có 1.891 cặp, tốn khoảng 85 phút. Trong khi đó, tính feature ảnh chỉ mất khoảng 0,05 giây mỗi ảnh. Thời gian chậm nằm ở bước so chuỗi trên CPU một luồng, không nằm ở GPU.
- Chunk `parameters` của Krea2 có chữ `Negative prompt:` nằm giữa dòng trong thân prompt do LLM sinh ra. Dòng negative thật là dòng cuối cùng bắt đầu bằng `Negative prompt:`.

## Đọc metadata

- Hàm `read_generation_metadata(img)` nhận ảnh PIL đã mở sẵn. Hàm trả về `{"format", "positive", "negative"}`, hoặc `None` khi ảnh không có metadata sinh ảnh. Giá trị `format` là `A1111`, `ComfyUI+A1111` hoặc `ComfyUI`.
- Có graph ComfyUI khi `img.info["prompt"]` parse được thành dict JSON và có ít nhất một node chứa `class_type`. Có text A1111 khi `img.info["parameters"]` là chuỗi không rỗng, hoặc khi EXIF `UserComment` (tag 37510) giải mã được. EXIF bắt đầu bằng `UNICODE\0` thì giải mã UTF-16. Byte đầu của phần thân là `\0` thì dùng BE, còn lại dùng LE, vì giải mã sai chiều không báo lỗi mà ra chuỗi rác. EXIF bắt đầu bằng `ASCII\0\0\0` thì giải mã ASCII.
- Có cả hai thì format là `ComfyUI+A1111` và prompt lấy từ text A1111. Chỉ có text thì là `A1111`. Chỉ có graph thì là `ComfyUI` và prompt lấy bằng cách dò graph. Chunk `workflow` không được dùng.
- `parse_a1111(text)` trả về `(positive, negative)`.
  - Dòng tham số là dòng cuối không rỗng bắt đầu bằng một key A1111 đã biết: `Steps`, `Size`, `Seed`, `Sampler`, `CFG scale`, `Model`, `Model hash`, `Lora hashes` hoặc `Version`, theo sau là `: `. Một dòng prompt như `Appearance: ...` không được nhận nhầm là dòng tham số.
  - Mốc negative là dòng cuối cùng (trước dòng tham số) bắt đầu bằng `Negative prompt:`. Positive là phần trước mốc. Negative là phần sau chữ `Negative prompt:` đến trước dòng tham số.
  - Không có mốc thì toàn bộ phần trước dòng tham số là positive và negative rỗng. Không có dòng tham số thì toàn bộ text là positive.
- `trace_comfy_prompt(graph)` trả về `(positive, negative)`.
  - Node nguồn là node có input `positive`, `negative` hoặc `conditioning` dạng link `[node_id, index]`. `conditioning` được xem là positive.
  - Hàm `resolve` đi ngược theo link. Gặp chuỗi thì lấy luôn. Node có input `text`, `text_g` hoặc `value` thì resolve input đó. `StringConcatenate` ghép `string_a + delimiter + string_b`. Node khác có widget chứa chữ `Preview Positive` thì lấy widget đó. Còn lại thì đi theo input link đầu tiên, áp dụng cho switch, reroute và node điều kiện.
  - Độ sâu tối đa 25. Node đã thăm không đi lại. Không resolve được thì trả chuỗi rỗng.
  - Có nhiều sampler thì lấy positive dài nhất.
- `normalize_prompt(text)`: chuyển thành chữ thường, bỏ `<lora:...>`, `<lyco:...>` và `<hypernet:...>`, đổi `(word:1.2)` thành `word`, bỏ ngoặc `()[]{}` cùng escape `\(`, rồi tách thành token gồm chữ, số và `_`. Prompt chuẩn hoá ra rỗng được xem là không có metadata khi so sánh.

## Pipeline so sánh

- `scan_directory` giữ như v2.
- `load_record(path)` mở ảnh một lần. Hàm tính pHash, dHash, màu trung bình, độ sáng trung bình và ảnh xám 128×128 giống v2, đồng thời gọi `read_generation_metadata`. Các ảnh chạy song song bằng `ThreadPoolExecutor(max_workers=os.cpu_count())`. Ảnh lỗi được in cảnh báo rồi bỏ qua.
- Toàn bộ phần tính dùng tensor torch trên `device` là `cuda` hoặc `cpu`. Thiết bị chọn như v2. Lỗi CUDA trong lúc tính thì in cảnh báo và chạy lại phần tính trên CPU.
- Các ma trận N×N:
  - `hash_sim = 0.5*(1 - cdist_L1(phash)/64) + 0.5*(1 - cdist_L1(dhash)/64)`;
  - `color_sim = 1 - cdist_L2(color)/441.67`;
  - `bright_sim = 1 - |b_i - b_j|/255`;
  - `base_image_sim = 0.50*hash_sim + 0.15*color_sim + 0.05*bright_sim`, giống v2.
- `prompt_sim`: dựng từ vựng từ token đã chuẩn hoá, rồi tạo ma trận đếm N×V. Ma trận được chuẩn hoá L2 theo hàng và tính bằng `X @ X.T`. `has_prompt[i]` đúng khi ảnh có token.
- Lọc trước SSIM, chỉ xét tam giác trên `i < j`:
  - `upper = base_image_sim + 0.30`;
  - `max_final = img_w*upper + meta_w*prompt_sim` khi cả hai ảnh có prompt, còn không thì `max_final = upper`;
  - giữ cặp có `max_final >= threshold`.
- SSIM chạy trên các cặp còn lại, theo công thức và cửa sổ 7×7 giống `ssim_batch_gpu` của v2, với batch 1.024. Điểm được gom trên device và chuyển về CPU một lần.
- `image_score = base_image_sim + 0.30*ssim`. `final = img_w*image_score + meta_w*prompt_sim` khi cả hai ảnh có prompt, còn không thì `final = image_score`. Cặp có `final >= threshold` được union.
- Input (folder, threshold mặc định 0.9, img_weight mặc định 0.1), UnionFind, phần in kết quả và `move_duplicate_groups` giữ như v2.
- Mỗi file trong kết quả in kèm `[format]` và 80 ký tự đầu của positive prompt, hoặc `[No Metadata]`.
- In thời gian của từng bước: đọc ảnh, tính ma trận, SSIM, gom nhóm.

## Thư viện

- Dòng comment đầu tiên của file ghi lệnh cài:
  `pip install pillow imagehash numpy tqdm torch`. Ghi chú thêm bản CUDA: `pip install torch --index-url https://download.pytorch.org/whl/cu121`.
- torch là bắt buộc. Không còn dùng `scipy` và `skimage`.

## Ngoài phạm vi

- Cache, model deep learning (DINOv2/CLIP), giao diện đồ hoạ, sửa `checkDuplicate2.py`.

## Tiêu chí kiểm tra

- `manager_image/test_checkDuplicate3.py` (unittest):
  - `parse_a1111` với 3 mẫu: SD chuẩn có `Steps:`, ZImage chỉ có dòng `Size:`, Krea2 có `Negative prompt:` giữa dòng. Positive của Krea2 phải chứa đoạn "Negative prompt: Anime" trong thân, và negative thật rỗng.
  - `trace_comfy_prompt` trên graph tự tạo gồm `PrimitiveString`, `StringConcatenate`, `CLIPTextEncode` và `KSampler`. Graph có vòng lặp không được treo.
  - `normalize_prompt` bỏ LoRA tag và weight.
  - `prompt_sim` của hai prompt giống nhau là 1, của hai prompt không chung từ là 0.
  - Test tích hợp trên 4 ảnh mẫu ở ổ `H:` kiểm tra format nhận diện và đầu positive prompt. Test tự skip khi không có file.
- Manual test `docs/20261130_manual_test_checkDuplicate3.html`: chạy folder `H:\00_Inbox\Krea2_2026_11_21_2` (62 ảnh) trên GPU và CPU. Ghi thời gian từng bước. Mong đợi tổng thời gian dưới 1 phút và không gom các ảnh khác prompt vào cùng nhóm chỉ vì chung workflow.
