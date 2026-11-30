# 010_DuplicateCheck — Tìm ảnh trùng

Script dòng lệnh tìm ảnh trùng trong một folder (quét cả thư mục con), rồi di chuyển các nhóm ảnh trùng vào `<folder>/duplicate_groups/Group_N`.

## Các file

| File | Chức năng |
|---|---|
| `checkDuplicate3.py` | **Bản nên dùng.** Đọc prompt theo đúng format metadata (`A1111`, `ComfyUI+A1111`, `ComfyUI`), so ảnh bằng hash + màu + độ sáng + SSIM, so prompt bằng cosine trên từ ngữ. Folder 62 ảnh chạy khoảng 1 giây. |
| `checkDuplicate2.py` | Bản cũ, giữ lại để đối chiếu. Bản này gộp cả JSON workflow của ComfyUI vào phần so metadata, nên chạy rất chậm (62 ảnh mất khoảng 85 phút) và hay gom nhầm. |
| `test_checkDuplicate3.py` | 41 test cho `checkDuplicate3.py`. `RealSampleTest` dùng ảnh mẫu ở ổ `H:` và tự skip khi không có ổ này. 2 test GPU tự skip khi không có CUDA. |

## Chức năng (`checkDuplicate3.py`)

- **Đọc metadata** của ảnh Stable Diffusion WebUI (chunk `parameters`, hoặc EXIF `UserComment` với JPG/WebP) và ảnh ComfyUI (graph `prompt`). Script không bao giờ đọc chunk `workflow`. Nếu một ảnh ComfyUI có prompt sinh lúc chạy (LLM, đọc file txt) thì không dựng lại được, và ảnh đó chỉ được so bằng hình.
- **Điểm ảnh** `= 0.50*hash + 0.15*màu + 0.05*độ sáng + 0.30*SSIM`.
- **Điểm cuối**: nếu cả hai ảnh đều có prompt thì `img_weight*điểm ảnh + (1-img_weight)*độ giống prompt`. Nếu không thì chỉ dùng điểm ảnh. Cặp có điểm ≥ ngưỡng được tính là trùng.
- **GPU**: chỉ dùng cho SSIM, và chỉ khi có torch + CUDA và bạn chọn `G`. Thiếu torch thì chạy CPU (numpy), không hỏi.

> Với `img_weight` mặc định **0.1**, prompt chiếm 90% điểm. Hai ảnh cùng dòng prompt nhưng khác nhân vật cũng có thể bị gom chung, như ở folder Krea2: 27 nhóm, tổng 55/62 ảnh. Nếu chỉ muốn bắt ảnh trùng về hình, nhập `0.5` trở lên.

## Cài thư viện

```powershell
pip install pillow imagehash numpy tqdm
```

Không bắt buộc, chỉ cần khi muốn chạy SSIM trên GPU:

```powershell
pip install torch --index-url https://download.pytorch.org/whl/cu121
```

## Cách chạy

> Script **di chuyển file**. Nên chạy thử trên một bản copy của folder trước.

```powershell
cd D:\001_PersonalProject\PersonalTools\manager_image\010_DuplicateCheck
python checkDuplicate3.py
```

Script sẽ hỏi lần lượt:

1. đường dẫn folder;
2. ngưỡng (mặc định 0.9);
3. `img_weight` (mặc định 0.1);
4. GPU hay CPU (chỉ hỏi khi có CUDA).

Sau đó script in kết quả và các dòng `[time]` cho từng bước. Mỗi file trong kết quả được in kèm tag format và đầu prompt.

## Chạy test

```powershell
cd D:\001_PersonalProject\PersonalTools\manager_image\010_DuplicateCheck
python -m unittest test_checkDuplicate3 -v
```

Các bước kiểm tra tay nằm trong `docs/20261130_manual_test_checkDuplicate3.html`.
