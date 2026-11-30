# Thiết kế checkDuplicate3.py — metadata đúng format và so sánh nhanh

- **Ngày** 2026-11-30
- **File mới** `manager_image/checkDuplicate3.py` (không sửa `checkDuplicate2.py`)
- **Môi trường** Python 3.12, numpy, torch 2.5.1+cu121 (không bắt buộc), RTX 3050 Laptop 4GB, 16 core CPU, Windows
- **Quy mô** mỗi lần quét dưới 1.000 ảnh

## Bối cảnh và nguyên nhân đã đo

- `extract_image_metadata` của v2 gộp mọi chunk PNG thành một chuỗi. Ảnh ComfyUI có thêm chunk `prompt` (graph JSON) và `workflow` (JSON UI, 19KB–105KB). Chuỗi so sánh của ảnh Krea2 dài 137.150 ký tự, trong khi prompt thật chỉ khoảng 2.700 ký tự.
- Hai ảnh Krea2 có prompt khác nhau vẫn ra `SequenceMatcher.ratio() = 0.999`, vì phần chung là JSON workflow. Với trọng số metadata mặc định 0.9, các ảnh cùng workflow bị gom nhầm vào một nhóm.
- Mỗi cặp Krea2 mất 2,68 giây cho `SequenceMatcher`. 62 ảnh có 1.891 cặp, mất khoảng 85 phút. Tính feature ảnh chỉ mất khoảng 0,05 giây mỗi ảnh. Thời gian chậm nằm ở bước so chuỗi trên CPU một luồng, không nằm ở GPU.
- Chunk `parameters` của Krea2 có chữ `Negative prompt:` ở giữa dòng trong thân prompt do LLM sinh ra. Dòng negative thật là dòng cuối cùng bắt đầu bằng `Negative prompt:`.
- numpy tính các ma trận N×N (hash, màu, cosine prompt) cho 1.000 ảnh trong 0,06 giây trên CPU. Đưa phần này lên GPU gần như không được lợi gì. SSIM trên CPU tốn khoảng 2ms mỗi cặp, nên đây là phần duy nhất đáng chạy GPU.
- Folder `H:\004_Learn\stablediff\ZImage_2026_09_18` có 29 ảnh, ảnh nào cũng đủ `parameters`, `prompt` và `workflow`. Khi dò graph và dùng ô preview của node `Text_Splitter` làm nguồn dự phòng, 7/29 ảnh ra sai prompt, vì ô preview giữ prompt của lượt chạy trước. Với quy tắc chặt bên dưới, cả folder ZImage và Krea2 không có ảnh nào ra prompt sai: 2 ảnh dựng lại đúng, còn lại báo không lấy được.

## Đọc metadata

- Hàm `read_generation_metadata(img)` nhận ảnh PIL đã mở sẵn. Hàm trả về `{"format", "positive", "negative"}`, hoặc `None` khi ảnh không có metadata sinh ảnh. `format` nhận một trong các giá trị `A1111`, `ComfyUI+A1111`, `ComfyUI`.
- Ảnh có graph ComfyUI khi `img.info["prompt"]` parse được thành dict JSON và có ít nhất một node chứa `class_type`.
- Ảnh có text A1111 khi `img.info["parameters"]` là chuỗi không rỗng, hoặc khi EXIF `UserComment` (tag 37510) giải mã được.
  - EXIF bắt đầu bằng `UNICODE\0` thì giải mã UTF-16. Byte đầu của phần thân là `\0` thì dùng BE, còn lại dùng LE. Không thử lần lượt, vì giải mã sai chiều không báo lỗi mà ra chuỗi rác.
  - EXIF bắt đầu bằng `ASCII\0\0\0` thì giải mã ASCII.
- Có cả graph và text thì `format` là `ComfyUI+A1111`, prompt lấy từ text. Chỉ có text thì là `A1111`. Chỉ có graph thì là `ComfyUI`, prompt lấy bằng cách dò graph. Chunk `workflow` không được dùng.
- `parse_a1111(text)` trả về `(positive, negative)`.
  - Dòng tham số là dòng cuối không rỗng, bắt đầu bằng một key A1111 đã biết và theo sau là `: `. Các key: `Steps`, `Size`, `Seed`, `Sampler`, `CFG scale`, `Model`, `Model hash`, `Lora hashes`, `Version`. Nhờ vậy, một dòng prompt như `Appearance: ...` không bị nhận nhầm là dòng tham số.
  - Mốc negative là dòng cuối cùng (trước dòng tham số) bắt đầu bằng `Negative prompt:`. Positive là phần trước mốc. Negative là phần sau chữ `Negative prompt:` cho đến trước dòng tham số.
  - Không có mốc thì toàn bộ phần trước dòng tham số là positive, negative rỗng. Không có dòng tham số thì toàn bộ text là positive.
- `trace_comfy_prompt(graph)` trả về `(positive, negative)`.
  - Node nguồn là node có input `positive`, `negative` hoặc `conditioning` dạng link `[node_id, index]`. `conditioning` được tính là positive.
  - `resolve` đi ngược theo link:
    - gặp chuỗi thì lấy chuỗi đó;
    - node có input `text`, `text_g` hoặc `value` thì resolve input đó;
    - `StringConcatenate` ghép `string_a + delimiter + string_b`;
    - node có đúng một input dạng link (reroute, switch một nhánh, node điều kiện) thì đi theo link đó.
  - Gặp node khác ở bất kỳ đâu trên đường dò thì cả nguồn đó không lấy được, kể cả khi đã ghép được một phần. Ví dụ: switch nhiều nhánh, node đọc file, LLM. Ô preview không được dùng, vì có thể giữ prompt của lượt chạy trước.
  - Độ sâu tối đa 25. Node đã thăm không đi lại.
  - Có nhiều nguồn thì lấy positive dài nhất. Không lấy được nguồn nào thì positive là chuỗi rỗng, và ảnh vẫn có `format` là `ComfyUI`.
- `normalize_prompt(text)` làm lần lượt: viết thường, bỏ `<lora:...>`, `<lyco:...>` và `<hypernet:...>`, đổi `(word:1.2)` thành `word`, rồi tách thành token `\w+`. Ngoặc và escape tự rơi ra khi tách token. Prompt chuẩn hoá xong mà rỗng thì khi so sánh được tính là ảnh không có prompt.

## Pipeline so sánh

- `scan_directory` giữ như v2.
- `load_record(path)` mở ảnh một lần. Hàm tính pHash, dHash, màu trung bình, độ sáng trung bình và ảnh xám 128×128 giống v2, rồi gọi `read_generation_metadata`. Các ảnh chạy song song bằng `ThreadPoolExecutor(max_workers=os.cpu_count())`. Ảnh lỗi được in cảnh báo và bỏ qua.
- Ma trận N×N tính bằng numpy, cùng một đường code cho cả hai chế độ:
  - Hash: khoảng cách Hamming qua phép nhân ma trận bit, `hash_sim = 0.5*(1 - ham(phash)/64) + 0.5*(1 - ham(dhash)/64)`.
  - Màu: `color_sim = 1 - ‖c_i - c_j‖/441.67`.
  - Độ sáng: `bright_sim = 1 - |b_i - b_j|/255`.
  - `base_image_sim = 0.50*hash_sim + 0.15*color_sim + 0.05*bright_sim`, giống v2.
- `prompt_sim`: dựng từ vựng từ các token đã chuẩn hoá, tạo ma trận đếm N×V, chuẩn hoá L2 theo hàng rồi tính `X @ X.T`. `has_prompt[i]` đúng khi ảnh có ít nhất một token.
- Lọc trước SSIM, chỉ xét cặp `i < j`. Đặt `upper = base_image_sim + 0.30`. Nếu cả hai ảnh có prompt thì `max_final = img_w*upper + meta_w*prompt_sim`, còn không thì `max_final = upper`. Giữ cặp có `max_final >= threshold`.
- SSIM dùng cửa sổ trung bình 7×7, `c1=(0.01*255)^2`, `c2=(0.03*255)^2`, giống `ssim_batch_gpu` của v2. Hai bản dùng chung một hàm công thức:
  - `ssim_pairs_gpu`: torch trên CUDA, batch 1.024, gom điểm trên GPU rồi chuyển về CPU một lần.
  - `ssim_pairs_cpu`: numpy, lọc trung bình bằng ảnh tích luỹ (integral image), batch 128.
  - Chọn GPU mà SSIM GPU lỗi thì in cảnh báo và chạy lại bằng `ssim_pairs_cpu`.
- `image_score = base_image_sim + 0.30*ssim`. Nếu cả hai ảnh có prompt thì `final = img_w*image_score + meta_w*prompt_sim`, còn không thì `final = image_score`. Cặp có `final >= threshold` được union.
- Chọn thiết bị:
  - torch chưa cài hoặc không có CUDA: dùng CPU và không hỏi.
  - Có CUDA: hỏi GPU/CPU như v2.
  - Chọn CPU thì torch không được dùng.
- Input (folder, threshold mặc định 0.9, img_weight mặc định 0.1), UnionFind, phần in kết quả và `move_duplicate_groups` giữ như v2.
- Mỗi file trong kết quả in kèm `[format]` và 80 ký tự đầu của positive prompt. Không có metadata thì in `[No Metadata]`. Có format nhưng prompt rỗng thì in `(prompt not recoverable)`.
- In thời gian của từng bước: đọc ảnh, ma trận, SSIM, gom nhóm.

## Thư viện

- Dòng comment đầu tiên của file: `# Install: pip install pillow imagehash numpy tqdm`.
- Dòng thứ hai: `# Optional GPU (CUDA SSIM): pip install torch --index-url https://download.pytorch.org/whl/cu121`.
- torch không bắt buộc. File phải import và chạy được ở chế độ CPU khi chưa cài torch. Không dùng `scipy` hay `skimage` trực tiếp.

## Ngoài phạm vi

- Cache, model deep learning (DINOv2/CLIP), giao diện đồ hoạ, sửa `checkDuplicate2.py`.

## Tiêu chí kiểm tra

Unit test nằm trong `manager_image/test_checkDuplicate3.py` (unittest):

- `parse_a1111` với 3 mẫu: SD chuẩn có `Steps:`, ZImage chỉ có dòng `Size:`, Krea2 có `Negative prompt:` giữa dòng. Với mẫu Krea2, positive phải chứa đoạn "Negative prompt: Anime" trong thân và negative thật phải rỗng.
- `trace_comfy_prompt` trên graph tự tạo gồm `PrimitiveString`, `StringConcatenate`, `CLIPTextEncode`, `KSampler`. Graph có vòng lặp thì không treo. Đường dò qua node đọc file, có ô preview, thì ra chuỗi rỗng và không trả về một phần.
- `normalize_prompt` bỏ được LoRA tag và weight.
- `prompt_sim`: hai prompt giống nhau ra 1, hai prompt không chung từ nào ra 0.
- `ssim_pairs_cpu`: hai ảnh giống hệt ra 1, ảnh nhiễu ra thấp. Khi có CUDA thì `ssim_pairs_gpu` khớp với `ssim_pairs_cpu` sai số dưới 1e-3.
- Import và chạy CPU được khi chặn torch (`sys.modules["torch"] = None`).
- Test tích hợp trên 4 ảnh mẫu ở ổ `H:`: kiểm tra format và đầu positive prompt. Thêm một test so graph với `parameters` trên folder ZImage và Krea2: không ảnh nào cho prompt dò được khác với `parameters`. Test tự skip khi không có file.

Manual test ghi ở `docs/20261130_manual_test_checkDuplicate3.html`:

- Chạy bản copy của folder `H:\00_Inbox\Krea2_2026_11_21_2` (62 ảnh) trên GPU và trên CPU, ghi thời gian từng bước.
- Mong đợi: tổng thời gian dưới 1 phút, GPU và CPU cho cùng số nhóm, và không gom các ảnh khác prompt vào một nhóm chỉ vì chung workflow.
