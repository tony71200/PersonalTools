# Manager Folder v3: cây đệ quy, menu bar, đổi tên, dọn dẹp

Ngày: 2026-12-03 · Nhánh: `20261203_manager-folder-v3-menu-cleanup` (tách từ `20261201_manager-folder-v3`)
Thư mục: `manager_image/030_managerFolder/`

## Mục tiêu

1. Cây folder hiện cả folder con và ảnh ở **mọi cấp**, kể cả ảnh nằm thẳng trong folder chính.
2. Menu bar gom mọi chức năng và phím tắt. Thêm chức năng đặt mẫu tên folder theo tag, đánh số lại folder, đổi tên (F2) và đổi tên ảnh hàng loạt.
3. Dọn dẹp:
   - a) đưa các folder rỗng vào Thùng rác;
   - b) gỡ các folder chỉ có 1 ảnh: ảnh ra folder cha, xóa folder.

## Ràng buộc giữ nguyên

- App vẫn chạy độc lập trong `030_managerFolder`, không import từ thư mục khác của repo.
- Không bao giờ xóa vĩnh viễn: chỉ đưa vào Thùng rác (`QFile.moveToTrash`). Riêng `rmdir` chỉ dùng cho folder đã rỗng.
- Natural sort ở mọi danh sách.
- File đi kèm (cùng stem, cùng folder) luôn đi theo ảnh.
- Quy tắc trùng tên khi chuyển file giữ như cũ:
  - giống hệt (size + SHA-1): bỏ qua;
  - khác nội dung: đổi thành `stem_k`, có báo.
- Settings vẫn ở `%APPDATA%\ManagerFolder3\settings.json`.

## 1. Tag và mẫu tên

### Bộ tag

Mẫu tên (template) là danh sách token. Khi lưu vào settings, mỗi token là một dict:

| Tag | Dict | Ra gì | Dùng cho |
|---|---|---|---|
| Chữ | `{"tag": "text", "value": "Group"}` | Chữ tự gõ | folder, ảnh |
| Folder cha | `{"tag": "parent"}` | Tên folder cha (với ảnh: folder chứa ảnh) | folder, ảnh |
| Ngày | `{"tag": "date"}` | Ngày hôm nay `YYYYMMDD` | folder, ảnh |
| Tên gốc | `{"tag": "stem"}` | Tên cũ của ảnh, không có đuôi | ảnh |
| Số | `{"tag": "num", "width": 2}` | Số thứ tự, đệm 0 theo `width` (1–4) | folder, ảnh: **bắt buộc** |

- Các token nối với nhau bằng `_`.
- Mẫu luôn có đúng **một** tag Số, và tag Số luôn **nằm cuối**. Nhờ vậy tên tạo ra luôn khớp `parse_folder_name`, và cách tính "số lớn nhất + 1" giữ nguyên.
- Mẫu chỉ có tag Số thì ra tên toàn số, ví dụ `007`.
- Một tag (trừ Số) có thể dùng nhiều lần.

### Hàm mới trong `folder_ops.py`

- `validate_template(tokens) -> str | None`: trả lý do lỗi, hoặc `None` nếu mẫu hợp lệ. Mẫu lỗi khi:
  - không có hoặc có nhiều hơn một tag Số;
  - tag Số không nằm cuối;
  - tag lạ;
  - `width` ngoài khoảng 1–4;
  - Chữ rỗng.
- `template_prefix(tokens, parent: Path, stem: str = "", today: date | None = None) -> str`: nối các token trừ Số.
- `render_name(tokens, number, parent, stem="", today=None) -> str`: dùng `format_folder_name(prefix, number, width)`.
- `next_template_name(parent: Path, tokens, today=None) -> str`: lấy số lớn nhất + 1 trong các folder con của `parent` cùng tiền tố. Nếu chưa có folder nào cùng tiền tố thì bắt đầu từ 1.

### Settings

- Thêm 2 khóa: `folder_template` và `image_template`.
- Nếu chưa có `folder_template`:
  - Split và Folder mới gợi ý tên như hiện nay: `next_folder_name(parent, sample)`.
  - Dialog đặt mẫu mở với mẫu mặc định `[Chữ: Group] [Số: 1]`.
- Nếu đã có `folder_template`: gợi ý tên bằng `next_template_name(parent, folder_template)`.
- Mẫu ảnh mặc định: `[Folder cha] [Số: 3]`.

### Dialog `TemplateDialog`

- **Hàng nút tag.** Bấm một nút thì chip của tag đó được chèn ngay trước chip Số. Riêng nút Số dùng để đổi độ rộng.
- **Hàng chip.** Chip có nút ×, chip Số không xóa được. Đổi thứ tự bằng nút ◀ ▶ trên chip; chip Số luôn khóa ở cuối.
- Chip Chữ có ô nhập text. Chip Số có ô chọn độ rộng 1–4.
- **Xem trước.** Dòng chữ hiện tên mẫu, ví dụ `Group_01`. Nếu mẫu lỗi thì hiện lý do và khóa OK.
- Dùng cho cả folder và ảnh. Ở chế độ folder thì ẩn nút "Tên gốc".

## 2. Cây folder đệ quy

### Nạp cây

- **Cấp gốc:** các folder con của folder chính, rồi các ảnh của folder chính, natural sort.
- **Mỗi nút folder:** có một con giả để hiện mũi tên mở. Khi mở ra lần đầu thì nạp folder con trước, ảnh sau (lazy, như `LOADED_ROLE` hiện tại).

### Cột #Ảnh

- Hiện `direct` hoặc `direct (+deep)`. `deep` là tổng số ảnh trong mọi folder con cháu, chỉ hiện khi `deep > 0`.
- Hàm mới: `count_images_deep(folder) -> int`, dùng `os.walk` và bỏ qua lỗi truy cập. Hàm này đếm đồng bộ khi tạo nút folder.
- `ponytail:` cây hàng chục nghìn folder sẽ nạp chậm. Khi đó mới chuyển sang đếm ở luồng nền.

### Thumbnail

- Chế độ Thumb/Tên áp dụng cho ảnh ở mọi cấp.
- Folder vẫn hiện bằng icon folder.

### Double-click

| Click vào | Kết quả |
|---|---|
| Folder | Mở folder vào docker, như hiện nay. |
| Ảnh | Mở folder chứa ảnh vào docker, rồi docker chọn và cuộn tới ảnh đó. Ảnh nằm thẳng trong folder chính thì folder chính được mở vào docker. |

### Docker

Docker chỉ hiện ảnh của đúng folder đó. Docker không hiện folder con.

### Folder cha khi Split, Folder mới, Merge

- **Split:** folder mới được tạo trong `pane.folder.parent`, đánh số theo các folder anh em.
- **Folder mới:**
  - Tạo trong cha của folder đang chọn trên cây.
  - Nếu đang chọn ảnh thì tạo trong folder chứa ảnh.
  - Nếu không chọn gì thì tạo trong folder chính.
- **Merge:** chỉ áp dụng khi mọi folder đã chọn cùng cha. Khác cha thì báo "Chỉ gộp được các folder cùng cấp." rồi dừng.
- Hai dialog `NameDialog` và `TransferDialog` (Folder mới… trong dialog chuyển) nhận `parent` thay cho `self.base`.
- Nếu nguồn là chính folder chính thì folder mới được tạo **trong** folder chính, không tạo ra ngoài.
- `TransferDialog` liệt kê mọi folder ở mọi cấp: đầu tiên là folder chính, ghi `(folder chính)`, sau đó là các folder khác theo đường dẫn tương đối.
  - Ô lọc tìm theo đường dẫn tương đối.
  - Hàm mới `all_folders(base)` trả mọi folder con cháu, theo thứ tự của cây.

### Kéo thả

Kéo ảnh lên bất kỳ nút folder nào, ở bất kỳ cấp nào, đều chuyển ảnh vào folder đó. Kéo folder sang vùng docker để mở folder đó.

### Làm mới

`refresh_all` nạp lại cây và giữ trạng thái mở/đóng của các nút. Các nút cần mở lại được nhận diện theo đường dẫn.

## 3. Đổi tên

### Logic chung trong `folder_ops.py`

`rename_paths(pairs: list[tuple[Path, Path]]) -> Report`

- Đổi tên qua 2 bước:
  1. mọi `old` sang tên tạm `.__mf3_tmp_<i>_<name>` trong cùng folder;
  2. tên tạm sang `new`.
- Nhờ 2 bước, các trường hợp đổi chéo nhau như `1→2, 2→3` hay `a↔b` không bị đè.
- `Report.mode = "move"`. `report.done` ghi **từng bước thật**, kể cả bước qua tên tạm, nên `undo()` hiện có đi ngược được mà không phải sửa.
- Lỗi ở bước 1: dừng lại, đưa các file đã đổi về tên cũ, ghi lỗi.
- Lỗi ở bước 2: ghi lỗi. File đó giữ tên tạm và được báo trong popup.

Các hàm khác:

- `image_rename_pairs(images, tokens, today=None) -> list[tuple[Path, Path]]`:
  - Số thứ tự chạy 1, 2, 3… theo natural sort của tên cũ.
  - Mỗi ảnh kéo theo file đi kèm. File đi kèm giữ đuôi riêng và dùng chung stem mới.
- `folder_rename_pairs(folders, tokens, today=None)`: tương tự, mỗi folder một số.
- `rename_conflicts(pairs) -> list[Path]`: trả các `new` bị trùng.
  - Trùng nhau trong danh sách.
  - Trùng một file hoặc folder đang có mà không nằm trong các `old`. So sánh không phân biệt hoa thường (`normcase`).
- `validate_name(name)`: dùng chung kiểm tra ký tự cấm với `create_folder`, tách thành hàm riêng.
- `Report` thêm field `label: str = ""` để thông báo hoàn tác đúng tên thao tác, ví dụ "Đổi tên 12 ảnh".

### F2: Đổi tên…

- **Áp lên:** đúng một mục đang chọn.
  - Focus ở cây: folder hoặc ảnh đang chọn.
  - Focus ở docker: ảnh đang chọn trong docker active.
- **Dialog:** ô nhập sẵn tên cũ, ảnh thì không có đuôi. Tên trùng hoặc không hợp lệ thì báo lỗi ngay trong dialog.
- Ảnh: đổi cả nhóm file đi kèm.
- Undo được.

### Đánh số lại folder…

- **Áp lên:**
  - các folder đang chọn trên cây; chúng phải cùng cha;
  - nếu không chọn gì: mọi folder con của folder chính.
- **Dialog:** `TemplateDialog` (mẫu khởi đầu là `folder_template`) cộng bảng `Tên cũ → Tên mới`.
  - Dòng bị trùng tô đỏ và khóa OK.
  - Dòng có tên không đổi thì bỏ qua.
- Mẫu dùng ở đây được lưu thành `folder_template`.

### Đặt format tên folder…

Chỉ mở `TemplateDialog` rồi lưu `folder_template`. Không đổi tên folder nào.

### Đổi tên hàng loạt ảnh…

- **Áp lên:**
  - các ảnh đang chọn trong docker active;
  - nếu không chọn gì: mọi ảnh của folder đó.
  - Không có docker active thì báo rồi dừng.
- **Dialog:** như Đánh số lại, dùng `image_template`. Mẫu dùng được lưu lại.

### Docker sau khi đổi tên

Sau khi đổi tên, và cả khi Ctrl+Z một lần đổi tên, mọi docker đang mở một folder bị đổi tên được trỏ sang đường dẫn mới. Áp dụng cả khi folder bị đổi tên là cha hoặc ông của folder trong docker. Cách làm: so tiền tố đường dẫn với các cặp đổi tên folder trong `report.done`.

## 4. Dọn dẹp

`JUNK_FILES = {"thumbs.db", "desktop.ini", ".ds_store"}`: file rác hệ thống, so sánh không phân biệt hoa thường.

### a) Xóa folder rỗng…

`find_empty_folders(base) -> list[Path]`

- Duyệt hậu thứ tự (post-order). Một folder được coi là rỗng khi:
  - không có file nào ngoài `JUNK_FILES`;
  - mọi folder con đều rỗng.
- Chỉ trả folder rỗng ở **cấp cao nhất**: folder cha đã rỗng thì không liệt kê folder con của nó.
- Không bao giờ trả `base`.
- Kết quả xếp natural sort theo đường dẫn tương đối.

Giao diện, dialog `CleanupDialog`:

- Danh sách có ô tick, tất cả tick sẵn. Mỗi dòng là đường dẫn tương đối so với folder chính.
- Có nút "Chọn hết" và "Bỏ hết".
- Danh sách trống thì báo "Không có folder rỗng." rồi dừng, không mở dialog.
- Bấm OK: mỗi folder được tick được đưa vào Thùng rác bằng `ops.trash`, file rác đi cùng folder.
- **Không có Ctrl+Z.** Muốn lấy lại thì khôi phục từ Thùng rác Windows.
- Lỗi ghi vào log và hiện popup.

### b) Gỡ folder chỉ có 1 ảnh…

`find_single_image_folders(base) -> list[tuple[Path, Path]]` trả các cặp `(folder, ảnh)`. Folder được chọn khi đủ các điều kiện:

- không phải `base`;
- có đúng 1 ảnh;
- không có folder con;
- mọi file khác hoặc là file đi kèm của ảnh đó (cùng stem), hoặc thuộc `JUNK_FILES`.

`flatten_folders(items) -> Report`

- Với mỗi cặp:
  1. `transfer([ảnh], folder.parent, "move")`, theo quy tắc trùng tên cũ;
  2. đưa file rác còn lại vào Thùng rác;
  3. `rmdir` nếu folder đã rỗng.
- Gộp `done`, `renamed`, `identical` và `errors` của mọi folder vào **một** `Report`, với `label = "Gỡ N folder 1 ảnh"` và `dest = base`.
- Ctrl+Z chạy `undo()` hiện có: file về chỗ cũ, và `mkdir(parents=True)` tạo lại folder. File rác không được khôi phục.
- Nếu ở folder cha đã có ảnh giống hệt, ảnh trong folder vào Thùng rác theo quy tắc cũ, folder vẫn bị xóa, và có báo trong popup. Ảnh này không được khôi phục khi Ctrl+Z.
- Folder chuyển lỗi thì giữ nguyên và được báo trong popup.
- Chỉ chạy một lượt. Nếu folder cha vừa trở thành folder 1 ảnh thì người dùng chạy lại.

Giao diện: `CleanupDialog` giống mục a, mỗi dòng dạng `Group_3/sub → img.png`. Kết quả đi qua `finish_report` như các thao tác chuyển file khác.

## 5. Menu bar

| Menu | Mục | Phím |
|---|---|---|
| Tệp | Chọn folder chính… | Ctrl+O |
| | Làm mới | F5 |
| | Thoát | Ctrl+Q |
| Sửa | Hoàn tác | Ctrl+Z |
| | Đổi tên… | F2 |
| | Đưa vào Thùng rác | Delete |
| Folder | Folder mới… | Ctrl+Shift+N |
| | Tách ra folder mới… | Ctrl+N |
| | Merge folder đã chọn | Ctrl+M |
| | Đặt format tên folder… | |
| | Đánh số lại folder… | |
| Ảnh | Copy tới… | Ctrl+Shift+C |
| | Move tới… | Ctrl+Shift+M |
| | Đổi tên hàng loạt… | |
| Dọn dẹp | Xóa folder rỗng… | |
| | Gỡ folder chỉ có 1 ảnh… | |
| Xem | Cây: Thumb/Tên | Ctrl+T |
| | Docker: Lưới/Ảnh đơn | Ctrl+G |
| | Hiện/ẩn Log | Ctrl+L |

- Mỗi `QAction` được tạo **một lần** rồi dùng chung cho menu bar, thanh công cụ và phím tắt. Thanh công cụ giữ các nút hiện có.
- Các mục cần folder chính bị mờ khi chưa chọn folder chính.
- Copy tới và Move tới lấy ảnh đang chọn theo focus, cùng quy tắc với Delete.
- "Ctrl khi thả = Copy" vẫn như cũ.

## 6. Test (`test_folder_ops.py`)

**Logic**
- **Mẫu tên:**
  - `validate_template` với từng loại lỗi;
  - `render_name` với từng tag; tham số `today` cố định;
  - `next_template_name` có folder cùng và khác tiền tố.
- **Đếm:** `count_images_deep` với folder lồng 3 cấp.
- **Đổi tên:**
  - đổi chéo `1→2, 2→3, 3→1` rồi undo về đúng tên cũ;
  - ảnh có file đi kèm;
  - `rename_conflicts` với trùng trong danh sách, trùng file ngoài danh sách và khác hoa thường.
- **Folder rỗng:** lồng nhau, chỉ trả cấp cao nhất; folder có `Thumbs.db`; không trả `base`.
- **Folder 1 ảnh:**
  - được chọn: có file đi kèm; có `desktop.ini`;
  - không được chọn: có file lạ; có folder con; có 2 ảnh.
- **Gỡ folder 1 ảnh:**
  - cha có file trùng tên khác nội dung thì đổi thành `_1`;
  - cha có file giống hệt thì ảnh nguồn vào Thùng rác và folder bị xóa;
  - undo tạo lại folder và trả ảnh về.

**UI smoke (offscreen)**
- Cây có ảnh ở cấp gốc và folder lồng nhau.
- Cột #Ảnh hiện `(+N)`.
- Double-click ảnh mở đúng folder chứa ảnh.
- Menu bar có đủ menu, và các phím tắt ở bảng trên được gán đúng.
- Split trong folder lồng nhau tạo folder anh em.

Các dialog modal không được mở trong test: test gọi thẳng hàm logic, hoặc dùng các phương thức `MainWindow` nhận tham số sẵn.

## 7. README

Cập nhật:
- mục Thao tác: cây đệ quy, đổi tên, dọn dẹp;
- bảng phím tắt theo menu;
- các bước kiểm tay mới.

## Ngoài phạm vi

- Docker hiện folder con.
- Đếm ảnh ở luồng nền.
- Gỡ folder 1 ảnh nhiều lượt liên tiếp.
- Tag Số ở đầu hoặc giữa tên.
- Ctrl+Z cho xóa folder rỗng.
- Đổi tên hàng loạt bằng regex.
