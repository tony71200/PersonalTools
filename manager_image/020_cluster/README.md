# 020_cluster — Gom nhóm ảnh

Hai script dòng lệnh để chia ảnh trong một folder vào các folder con. `cluster_image.py` chia theo nội dung prompt, `groupImage_baseonID.py` chia theo số index trong tên file.

## Các file

| File | Chức năng |
|---|---|
| `cluster_image.py` | Đọc prompt trong chunk `parameters` (định dạng A1111) của ảnh PNG, làm sạch các từ chung chung, vector hoá bằng TF-IDF rồi gom cụm bằng KMeans. Script hỏi lịch đăng (Civitai, Instagram hoặc Custom) rồi **di chuyển** ảnh vào các folder `Day<n>_...` theo lịch, mỗi folder từ 4 đến 20 ảnh. |
| `groupImage_baseonID.py` | Đọc `index` từ tên file theo format bạn khai báo, rồi **copy hoặc move** ảnh vào folder con theo index. Có hai kiểu format: mẫu đánh số `1_2_3_4_56`, hoặc template dạng `{content}_{date}_{trigger}_{index}_{seed}{ext}`. Viết `{*}` để bỏ qua một đoạn. |

## Cài thư viện

`cluster_image.py` cần:

```powershell
pip install pillow scikit-learn pandas tqdm
```

`groupImage_baseonID.py` chỉ dùng thư viện chuẩn của Python, không cần cài thêm.

## Cách chạy

### cluster_image.py

> Script **di chuyển file** ngay trong folder nhập vào. Nên chạy thử trên bản copy. Cần ít nhất 4 ảnh có prompt hợp lệ.

```powershell
cd D:\001_PersonalProject\PersonalTools\manager_image\020_cluster
python cluster_image.py
```

Script sẽ hỏi lần lượt:

1. đường dẫn folder chứa ảnh PNG;
2. nền tảng: `1` Civitai, `2` Instagram, `3` Custom;
3. số ngày, số bài mỗi ngày hoặc khung giờ, tuỳ nền tảng đã chọn.

### groupImage_baseonID.py

```powershell
cd D:\001_PersonalProject\PersonalTools\manager_image\020_cluster
python groupImage_baseonID.py
```

Script sẽ hỏi lần lượt:

1. format tên file (Enter để dùng `1_2_3_4_56`);
2. xác nhận lại format;
3. folder chính;
4. `c` (copy), `m` (move), hoặc Enter để huỷ.

Muốn kiểm tra nhanh phần parse tên file mà không đụng tới file nào:

```powershell
python groupImage_baseonID.py --test
```
