# 030_managerFolder — Manager Folder v3

App PyQt5 để sắp xếp ảnh theo folder. App có cây folder kèm số ảnh, tối đa 4 docker xem ảnh, kéo thả move/copy, tách và gộp folder, và Thùng rác. Thư mục này chạy độc lập: copy cả thư mục sang máy khác là chạy được.

## Các file

| File | Chức năng |
|---|---|
| `manager_folder3.py` | Giao diện. Chạy file này. |
| `folder_ops.py` | Logic không dùng giao diện: sắp xếp, đặt tên folder, chuyển file, undo, settings. |
| `test_folder_ops.py` | Test cho `folder_ops.py` và smoke test giao diện. |
| `MacOS.qss` | Stylesheet. |
| `search_Image.py` | Tìm ảnh trong cây folder (so thumbnail, dùng GPU nếu có): `python search_Image.py <folder> <ảnh1> [ảnh2 ...]`. Cần `torch`, `numpy`, `Pillow`. |

## Cài và chạy

```powershell
pip install -r requirements.txt
python manager_folder3.py
```

Folder chính lần trước được lưu ở `%APPDATA%\ManagerFolder3\settings.json`. Lần đầu mở, dialog chọn folder mở ở thư mục chứa chương trình.

## Thao tác

- **Mở folder vào docker:** double-click folder trong cây, hoặc kéo folder sang vùng bên phải. Tối đa 4 docker. Khi đã đủ 4 thì folder mới thay folder của docker đang chọn.
- **Lưới và ảnh đơn:** dùng nút ở đầu docker. Trong chế độ ảnh đơn:
  - con lăn để zoom;
  - double-click để chuyển giữa fit và 100%;
  - kéo chuột để pan khi đã zoom;
  - ◀ ▶ hoặc phím ←/→ để xem ảnh trước/sau.
- **Move/Copy:** kéo ảnh sang docker khác hoặc lên folder trong cây. Kéo là Move, giữ Ctrl khi thả là Copy. Cũng có thể chuột phải chọn **Copy tới…** hoặc **Move tới…**.
- **File đi kèm** cùng tên (`001.png` + `001.txt`) luôn đi theo ảnh.
- **Khi đích có sẵn file cùng tên:**
  - Giống hệt nội dung: bỏ qua. Nếu đang Move thì file nguồn vào Thùng rác.
  - Khác nội dung: đổi thành `tên_1`, có thông báo.
- **Tách ra folder mới** (chuột phải hoặc Ctrl+N): tên gợi ý là số lớn nhất cùng tiền tố + 1.
- **Merge:** chọn ≥ 2 folder trong cây rồi chuột phải. Ảnh được dồn về folder có số nhỏ nhất. Folder rỗng thì bị xóa, folder còn sót file thì app hỏi.
- **Delete:** đưa ảnh đang chọn vào Thùng rác.
- **Ctrl+Z:** hoàn tác Move/Copy/Split/Merge gần nhất.

## Phím tắt

| Phím | Tác dụng |
|---|---|
| F5 | Làm mới |
| Ctrl+Z | Undo |
| Delete | Đưa ảnh đang chọn vào Thùng rác |
| ←/→ | Ảnh trước/sau (chế độ ảnh đơn) |
| Ctrl+N | Tách ảnh đang chọn ra folder mới |
| Ctrl khi thả | Copy thay vì Move |

## Chạy test

Test tự bật chế độ `offscreen`, không mở cửa sổ và không đưa file thật vào Thùng rác.

```powershell
cd manager_image\030_managerFolder
python -m unittest test_folder_ops -v
```

## Kiểm tra tay

Làm trên **bản copy** của một folder ảnh, đừng làm trên dữ liệu thật.

1. Chọn folder chính. Cây phải xếp `Group_1, Group_2, …, Group_10`, cột #Ảnh đúng số ảnh. Đóng rồi mở lại app: folder chính được nạp lại.
2. Mở rộng một folder: thấy thumbnail. Bấm **Tên** thì chỉ còn tên.
3. Double-click 5 folder: chỉ có 4 docker, xếp 2×2. Folder thứ 5 thay folder của docker vừa click.
4. Kéo cạnh docker cho hẹp và rộng: lưới đổi giữa 1, 2 và 3 cột, thumbnail luôn lấp đầy chiều ngang.
5. Chế độ ảnh đơn:
   - con lăn để zoom, kéo để pan, double-click để chuyển fit/100%;
   - ◀ ▶ và ←/→ chuyển ảnh, đến cuối thì quay về đầu.
6. Kéo 2 ảnh từ docker A sang docker B:
   - thanh trạng thái hiện `Move 2 ảnh → … · Ctrl = Copy`, docker B có viền xanh;
   - thả xong thì số ảnh trên tiêu đề cả hai docker và trong cây đều cập nhật.
7. Giữ Ctrl khi thả: ảnh được copy, nguồn vẫn còn. Ctrl+Z: bản copy vào Thùng rác.
8. Kéo ảnh lên một folder trong cây: ảnh được chuyển vào folder đó.
9. Chuột phải chọn **Move tới…**: folder nguồn bị làm mờ. Thử **Folder mới…** và **Browse…**.
10. Copy một ảnh sang folder đã có ảnh cùng tên khác nội dung: có popup báo đổi tên thành `_1`.
11. Chọn ≥ 20 ảnh rồi kéo: app hỏi xác nhận.
12. Tách ra folder mới: tên gợi ý đúng. Thử để trống, thử nhập tên đã có (báo lỗi ngay trong dialog), thử Cancel.
13. Merge 3 folder: dồn về folder số nhỏ nhất, các folder rỗng biến mất. Tạo folder con trong một folder nguồn trước khi merge: app hỏi Giữ lại hay Thùng rác.
14. Delete một ảnh có `.txt` đi kèm: cả hai vào Thùng rác Windows.
15. Chuột phải lên folder chọn **Đưa vào Thùng rác**: có hỏi xác nhận, folder xuất hiện trong Thùng rác Windows.
