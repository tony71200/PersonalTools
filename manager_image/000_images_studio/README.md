# 000_images_studio — Image Folder Studio

Ứng dụng PyQt5 để so sánh hai cây thư mục ảnh theo tên file, quản lý file và xem dung lượng ổ đĩa.

## Các file

| File | Chức năng |
|---|---|
| `image_folder_studio.py` | Cửa sổ chính, có 3 tab **So sánh thư mục**, **Quản lý thư mục** và **Dung lượng**. Chạy file này. |
| `image_folder_studio_core.py` | Logic không dùng giao diện: quét cây thư mục, so tên ảnh, copy/move/đưa vào Thùng rác, tạo thư mục đánh số. |
| `image_folder_studio_widgets.py` | Widget dùng chung: lưới xem trước ảnh, tải ảnh ở nền, tô màu ảnh khớp. |
| `image_folder_studio_usage.py` | Tab **Dung lượng**: danh sách ổ trong This PC và dung lượng từng nhánh thư mục. |
| `MacOS.qss` | Stylesheet của giao diện, được đọc từ cùng thư mục với `image_folder_studio.py`. Đây là bản copy của `manager_image/MacOS.qss`, vì `manager_folder2.py` vẫn dùng bản gốc. |
| `test_image_folder_studio.py` | Test cho tab So sánh, tab Quản lý và phần core. |
| `test_image_folder_studio_usage.py` | Test cho tab Dung lượng. |

## Chức năng

- **So sánh thư mục**: quét cả thư mục con và tính tỷ lệ khớp theo hai chiều. Ảnh khớp theo tên đầy đủ (gồm cả phần mở rộng, không phân biệt hoa/thường) được tô xanh. Chọn một ảnh ở bên này thì ảnh cùng tên ở bên kia cũng được chọn.
- **Quản lý thư mục**: duyệt cây, xem ảnh, tạo thư mục đánh số. Có thể sao chép, di chuyển hoặc đưa file vào Thùng rác.
- **Dung lượng**: xem dung lượng các ổ trong **This PC**, hoặc chọn một thư mục để xem từng nhánh chiếm bao nhiêu phần trăm so với thư mục gốc.

## Cài thư viện

Chạy trên Windows với Python 3 và Qt 5.15.

```powershell
pip install PyQt5
```

## Cách chạy

```powershell
cd D:\001_PersonalProject\PersonalTools\manager_image\000_images_studio
python image_folder_studio.py
```

## Chạy test

Test tự bật chế độ `offscreen`, nên không mở cửa sổ.

```powershell
cd D:\001_PersonalProject\PersonalTools\manager_image\000_images_studio
python -m unittest test_image_folder_studio test_image_folder_studio_usage -v
```
