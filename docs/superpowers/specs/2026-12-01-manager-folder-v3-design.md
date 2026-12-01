# Thiết kế Manager Folder v3: cây folder, 4 docker ảnh, kéo thả, split/merge

- **Ngày** 2026-12-01
- **Thư mục mới** `manager_image/030_managerFolder/`. Không sửa `manager_image/manager_folder2.py`.
- **Môi trường** Python 3.13, PyQt5 5.15, Windows 11
- **Dữ liệu mẫu** `D:\001_Personal_Proj\Comfy\ComfyResult\Krea2_2026_11_21\duplicate_groups`
  - Có 34 folder `Group_1` … `Group_34`, số không có số 0 đứng đầu.
  - Mỗi folder chứa 1–15 file `.png`. Tên file có dấu cách, ví dụ `Krea2_I2I_v4_261121_Ivan_Ryo and Aust1n_0_224_00001.png`.
  - Không có folder lồng nhau.
- **Quy mô** mỗi folder có thể tới vài nghìn ảnh.

## Bối cảnh

- `manager_folder2.py` có 945 dòng PyQt5 trong một file.
  - Giao diện gồm cây folder cấp 1 có cột số ảnh, tab Grid và Detail, chuyển cả folder Nguồn→Đích, và split theo checkbox sang folder `DayN_1`.
  - Rename theo lịch / Patreon mới là stub.
  - Ảnh xóa chỉ được đánh dấu, khi đóng app mới xóa vĩnh viễn.
  - Thumbnail tải trên luồng giao diện, nên folder lớn bị đơ.
  - Sắp xếp dùng `natsort` nếu có cài. Nếu không có thì sắp theo chữ, ra `Group_1, Group_10, Group_11, …, Group_2`.
- `000_images_studio` đã có các hàm copy/move/Thùng rác dùng lại được. Nhưng app v3 phải **đứng riêng** để mang sang máy khác mà không cần cả repo, nên không import từ đó.

## Mục tiêu

1. Cây folder: mỗi folder ghi số ảnh, mở ra thì thấy ảnh dạng thumbnail hoặc dạng tên, sắp theo số tự nhiên.
2. Tối đa 4 docker, mỗi docker hiện 1 folder. Kéo thả ảnh giữa các docker để move hoặc copy.
3. Split ảnh sang folder mới. Merge nhiều folder về folder có số nhỏ nhất.
4. Chọn nhiều ảnh, chuột phải chọn Copy/Move, rồi chọn đích trong dialog.
5. Docker có 2 chế độ:
   - Ảnh đơn: zoom, pan, có ◀ ▶.
   - Lưới: thumbnail lớn nhất có thể.

Không làm:
- Tự làm mới khi file bị đổi từ ngoài app (dùng F5 thay thế).
- Nhớ layout docker giữa các lần mở.
- Build `.exe`.
- Đổi tên bằng click, Rename theo lịch / Patreon.
- Chuyển cả folder Nguồn→Đích (đã có merge và kéo thả thay thế).

## Cấu trúc file

| File | Vai trò |
|---|---|
| `manager_folder3.py` | Giao diện: cửa sổ chính, cây folder, docker, các dialog. Chạy file này. |
| `folder_ops.py` | Logic không dùng widget: sắp xếp, đặt tên folder, transfer, merge, undo, settings. Chỉ import `QtCore` (để dùng `QFile.moveToTrash`). |
| `test_folder_ops.py` | `unittest` cho `folder_ops.py`, cộng 1 smoke test giao diện ở chế độ `offscreen`. |
| `MacOS.qss` | Bản copy của `manager_image/MacOS.qss`, đọc từ cùng thư mục với `manager_folder3.py`. |
| `requirements.txt` | `PyQt5>=5.15` |
| `README.md` | Cách cài, cách chạy, cách chạy test, phím tắt. |

## Quy ước chung

- **Đuôi ảnh**: `.jpg .jpeg .png .bmp .gif .webp`, không phân biệt hoa/thường.
- **Sắp theo số tự nhiên**: `natural_key(name)` tách tên thành các đoạn chữ và số, đoạn số so như số nguyên, đoạn chữ so viết thường. Dùng cho folder trong cây, ảnh trong cây và ảnh trong docker. Không dùng `natsort`.
- **Nhóm file**: một ảnh cùng các file đi kèm, tức là mọi file thường trong **cùng folder** có cùng `stem` (phần tên trước đuôi cuối), ví dụ `001.png` + `001.txt` + `001.json`. Move, copy và đưa vào Thùng rác luôn làm trên cả nhóm. Hai ảnh cùng stem khác đuôi (`001.png` + `001.jpg`) cũng nằm chung một nhóm. Số ảnh của folder chỉ tính file ảnh.
- **Không xóa vĩnh viễn**: mọi thao tác xóa file hoặc folder đều dùng `QFile.moveToTrash`.

## Tên folder

- `parse_folder_name(name)` trả về `(tiền_tố, số, độ_rộng)` hoặc `None`.
  - Khớp `^(.*)_(\d+)$`: tiền tố là phần trước `_` cuối cùng, ví dụ `Group_12` → `("Group", 12, 2)`.
  - Khớp `^(\d+)$`: tiền tố rỗng, ví dụ `007` → `("", 7, 3)`.
  - Không khớp (ví dụ `misc`) thì trả về `None`.
- `format_folder_name(tiền_tố, số, độ_rộng)` dùng zero-pad theo độ rộng gốc: `("", 8, 3)` → `008`, `("Group", 35, 1)` → `Group_35`.
  - Số dài hơn độ rộng thì giữ nguyên, ví dụ `Post_99` → `Post_100`.
  - Tiền tố rỗng thì không có dấu `_`.
- `next_folder_name(base, mẫu)` lấy `số lớn nhất + 1` trong các folder cấp 1 của `base` **cùng tiền tố** với `mẫu`, độ rộng lấy theo `mẫu`.
  - Ví dụ có `Group_1` … `Group_34` và mẫu là `Group_12` thì kết quả là `Group_35`.
  - Mẫu không có số (`misc`) thì kết quả là `misc_1`.
- `merge_target(folders)` trả về folder có `(số, natural_key(tên))` nhỏ nhất trong số các folder có số, không xét tiền tố. Không folder nào có số thì trả về `None`.

## Transfer: move và copy

`transfer(files, dest, mode) -> Report`, với `mode` là `"move"` hoặc `"copy"`. Đây là hàm duy nhất chuyển file. Kéo thả, dialog chuột phải, split và merge đều gọi hàm này.

1. Mở rộng `files` thành các nhóm file. Ảnh chọn trùng nhau chỉ tính một lần.
2. Nhóm nằm sẵn trong `dest` (nguồn = đích) thì không làm gì và ghi `same_folder`. Nếu **mọi** nhóm đều như vậy thì giao diện chặn từ trước và báo "Nguồn và đích là một folder".
3. Với mỗi file trong nhóm, kiểm tra trong `dest` có sẵn file cùng tên không:
   - Không có: chuyển sang bình thường.
   - Có và **giống hệt** (cùng kích thước, rồi cùng SHA-1): bỏ qua, ghi `identical`. Nếu đang move thì đưa file nguồn vào Thùng rác.
   - Có nhưng khác nội dung: phải đổi tên.
4. Đổi tên làm theo **cả nhóm**. Tìm `k` nhỏ nhất (bắt đầu từ 1) sao cho `stem_k` chưa có ở bất kỳ đuôi nào của nhóm trong `dest`, rồi đổi tên mọi file còn lại của nhóm thành `stem_k.ext`. Ghi `renamed` (tên cũ → tên mới).
5. Move dùng `QFile.rename`, copy dùng `QFile.copy`. Lỗi của từng file được ghi vào `errors`, không làm dừng cả lô.
6. `Report` gồm `done`, `renamed`, `identical`, `same_folder`, `errors`, cùng danh sách `(nguồn, đích)` thật sự đã chuyển, để làm undo.

### Hiển thị trên giao diện

- Báo ở thanh trạng thái và log, ví dụ: `Move 5 ảnh Group_2 → Group_3 (1 đổi tên, 1 trùng hệt)`.
- Popup tổng kết chỉ hiện khi có `renamed`, `identical` hoặc `errors`. Popup liệt kê từng file.
- Mỗi thao tác có **từ 20 ảnh** trở lên thì hỏi xác nhận trước. Câu hỏi ghi rõ số ảnh, Move hay Copy, nguồn và đích.
- Sau thao tác, cây folder (số ảnh) và mọi docker đang mở nguồn hoặc đích đều tự làm mới.

### Undo

- Mỗi transfer thành công tạo 1 bản ghi undo trên một stack trong bộ nhớ. Undo được nhiều bước, chỉ trong phiên đang mở.
- `Ctrl+Z` hoặc nút Undo hoàn tác thao tác gần nhất:
  - move thì chuyển từng file ngược về đường dẫn gốc;
  - copy thì đưa các bản copy vào Thùng rác.
- Đường dẫn gốc đã có file khác chiếm thì bỏ qua file đó và báo. Không ghi đè.
- File bị bỏ qua vì `identical` khi move đã nằm trong Thùng rác, nên undo không khôi phục chúng. Popup undo ghi rõ điều này.
- Split và merge cũng tạo bản ghi undo cho phần file đã move. Folder mới tạo hoặc đã đưa vào Thùng rác thì không khôi phục. Folder nguồn đã bị xoá vì rỗng sẽ được tạo lại để chứa file trả về.
- Phím Delete **không** nằm trong undo.

## Split

1. Chọn ảnh trong một docker, chuột phải chọn **Tách ra folder mới…** (hoặc phím `Ctrl+N`).
2. Dialog hỏi tên, ô tên điền sẵn `next_folder_name(base, folder nguồn)`.
   - Bấm OK mà ô trống thì dùng tên điền sẵn.
   - Bấm Cancel thì hủy.
   - Tên đã tồn tại hoặc không hợp lệ trên Windows thì báo lỗi ngay trong dialog.
3. Tạo folder trong folder chính, rồi `transfer(ảnh đã chọn, folder mới, "move")`.
4. Folder mới hiện trong cây ở đúng vị trí theo thứ tự số.

## Merge

1. Chọn ≥ 2 folder trong cây, chuột phải chọn **Merge**.
2. Xác định đích:
   - Đích là `merge_target`.
   - Nếu `None` thì hỏi chọn một trong các folder đang chọn.
3. Dialog xác nhận liệt kê folder đích và các folder sẽ bị gộp kèm số file. Các folder khác tiền tố cũng được ghi rõ.
4. Với mỗi folder nguồn, `transfer(mọi file thường trong folder, đích, "move")`. Mọi file được tính, không riêng ảnh.
5. Folder nguồn rỗng sau khi move thì xóa bằng `rmdir`.
6. Folder nguồn còn sót file (do lỗi khi move) hoặc có folder con:
   - liệt kê những gì còn sót và hỏi **Giữ lại** hay **Đưa vào Thùng rác**;
   - chọn Thùng rác thì cả folder vào Thùng rác.
7. Docker đang mở folder đã biến mất thì đóng lại. Docker của folder đích thì làm mới.

## Xóa ảnh

- Ảnh đang chọn trong docker hoặc trong cây, bấm phím Delete hoặc chuột phải chọn **Đưa vào Thùng rác**: cả nhóm file vào Thùng rác ngay, không hỏi.
- Thanh trạng thái báo số file đã đưa vào Thùng rác.

## Giao diện

### Cửa sổ chính

- **Thanh công cụ:**
  - **Chọn folder chính…**: dialog mở ở folder chính lần trước. Nếu chưa có hoặc folder đó không còn thì mở ở thư mục chứa `manager_folder3.py`. Đường dẫn hiện cạnh nút.
  - **Làm mới (F5)**: quét lại cây và làm mới mọi docker.
  - **Undo (Ctrl+Z)**: hoàn tác thao tác gần nhất.
- **Bên trái**: cây folder.
- **Giữa**: vùng docker, dùng `QMainWindow` với `setDockNestingEnabled(True)`, xếp 2×2.
- **Dưới**: thanh trạng thái, cộng một docker Log thu gọn được.
- Khi mở app, nếu folder chính lần trước còn tồn tại thì tự nạp luôn.

### Cây folder (`QTreeWidget`)

- Có 2 cột: Tên, #Ảnh. Cấp 1 là các folder con trực tiếp của folder chính, sắp bằng `natural_key`. Không đệ quy.
- Ảnh con được nạp khi mở rộng folder (lazy), cũng sắp bằng `natural_key`.
- Nút chuyển **Thumb / Tên** đặt trên cây:
  - Thumb: icon 48px, tải ở nền.
  - Tên: chỉ hiện tên file.
- Chọn được nhiều folder (`ExtendedSelection`).
- Mở folder vào docker bằng double-click, hoặc kéo folder thả vào vùng docker.
- Chuột phải lên folder: **Mở vào docker**, **Merge** (khi chọn ≥ 2), **Folder mới…**, **Đưa vào Thùng rác** (có hỏi xác nhận).
- Folder trong cây nhận thả ảnh, áp dụng cùng quy tắc move/copy như docker.

### Docker ảnh (`QDockWidget`, tối đa 4)

- Mỗi docker gắn với đúng 1 folder. Tiêu đề là `tên folder · N ảnh`.
- Mở một folder đang mở sẵn ở docker khác thì không tạo docker mới, chỉ đưa docker đó lên và focus.
- Đã có 4 docker thì folder mới thay folder của **docker active** (docker được focus hoặc click gần nhất).
- Docker đóng, tách nổi và gộp thành tab được (tính năng có sẵn của `QDockWidget`).
- Đầu docker có nút **Ảnh đơn ⇄ Lưới**. Hai chế độ dùng chung danh sách ảnh và ảnh đang chọn.

**Chế độ lưới** (`QListView` IconMode):
- Số cột tính bằng `grid_columns(rộng_viewport) = max(1, min(3, rộng_viewport // 400))`.
- Cỡ thumbnail bằng `(rộng_viewport − khoảng cách) / cột`, nên luôn lấp đầy chiều ngang và xấp xỉ 400px trở lên (trừ đi khoảng cách giữa các ô). Viewport hẹp hơn 400px thì 1 cột và thumbnail co theo.
- Tính lại khi docker đổi kích thước.
- Chọn nhiều ảnh bằng Ctrl/Shift/kéo vùng. Double-click ảnh thì chuyển sang ảnh đơn ở đúng ảnh đó.
- Chuột phải: **Copy tới…**, **Move tới…**, **Tách ra folder mới…**, **Đưa vào Thùng rác**.

**Chế độ ảnh đơn** (`QGraphicsView`):
- Mặc định fit theo docker.
- Con lăn để zoom quanh con trỏ, giới hạn 5%–1600%.
- Khi đã zoom khác fit, kéo chuột trái để pan.
- Double-click để chuyển giữa fit và 100%.
- Nút ◀ ▶ nổi 2 bên, kèm phím ←/→. Đến cuối danh sách thì quay về đầu.
- Thanh đầu docker (bên phải) có nút −, Fit, + và % zoom hiện tại, chỉ hiện ở chế độ ảnh đơn.
- Khi đang ở fit, kéo ảnh sang docker khác hoặc lên cây thì chuyển ảnh đó.

### Kéo thả

- Nguồn kéo có thể là ảnh trong lưới, ảnh đang xem ở chế độ ảnh đơn, hoặc ảnh trong cây.
- Đích thả có thể là docker khác (cả hai chế độ) hoặc folder trong cây.
- Không giữ Ctrl thì là **move**, giữ Ctrl thì là **copy**. Kiểu thao tác được xác định lúc thả.
- Khi đang kéo qua đích, thanh trạng thái hiện `Move N ảnh → <đích> · Ctrl = Copy` (hoặc `Copy N ảnh → …`). Đích hợp lệ có viền nổi bật.
- Thả lên chính docker hoặc folder nguồn thì không làm gì.
- Thả folder từ cây vào vùng docker thì mở folder đó, không move.

### Dialog Copy/Move tới…

- Tiêu đề: `Chuyển N ảnh từ <nguồn> tới…`.
- Có ô lọc theo tên, và danh sách folder cấp 1 sắp bằng `natural_key` kèm số ảnh. Folder nguồn bị làm mờ, không chọn được.
- Nút **Folder mới…** tạo folder trong folder chính, tên điền sẵn bằng `next_folder_name`, rồi chọn luôn folder đó.
- Nút **Browse…** để chọn folder bất kỳ.
- Hai nút **Copy** và **Move**. Phải chọn đích thì mới bấm được. Nếu chưa chọn mà bấm thì báo lỗi ngay trong dialog.

### Tải thumbnail

- Tải bằng `QThreadPool` và `QImageReader` có `setScaledSize`, nên chỉ giải mã đúng kích thước cần.
- Kết quả gửi về luồng giao diện bằng signal.
- Cache trong bộ nhớ theo khóa `(đường dẫn, mtime, cỡ)`.
- Chỉ ô đang được vẽ (đang nhìn thấy) mới gửi yêu cầu tải, nên đổi folder không để lại hàng đợi lớn.
- Cache giới hạn 300 ảnh, bỏ ảnh dùng lâu nhất trước (LRU).
- Cỡ thumbnail trong lưới được làm tròn lên bội số 100px, để khi kéo đổi kích thước docker không phải giải mã lại liên tục.
- Ảnh hỏng hoặc không đọc được thì hiện ô xám có chữ "Không đọc được".

## Settings

- File `%APPDATA%\ManagerFolder3\settings.json`. Trên máy không có `APPDATA` thì dùng `~/.manager_folder3/settings.json`.
- Nội dung: `{"last_base": "<đường dẫn>", "geometry": "<base64 của saveGeometry>"}`.
- Ghi khi chọn folder chính và khi đóng app. Ghi ra file tạm rồi `os.replace`, để không bị hỏng file nếu app tắt giữa chừng.
- File không có, JSON lỗi hoặc thiếu key thì dùng mặc định, không báo lỗi.

## Xử lý lỗi

- Lỗi ở từng file (khóa file, không có quyền, đường dẫn quá dài) được ghi vào `Report.errors` và log, rồi làm tiếp các file khác.
- Folder chính hoặc folder trong docker biến mất thì báo ở thanh trạng thái, gỡ folder đó khỏi cây và đóng docker của nó.
- `moveToTrash` thất bại (ví dụ ổ mạng không có Thùng rác) thì giữ nguyên file và báo lỗi. Không chuyển sang xóa vĩnh viễn.

## Phím tắt

| Phím | Tác dụng |
|---|---|
| F5 | Làm mới |
| Ctrl+Z | Undo |
| Delete | Đưa ảnh đang chọn vào Thùng rác |
| ←/→ | Ảnh trước/sau (chế độ ảnh đơn) |
| Ctrl+N | Tách ảnh đang chọn ra folder mới |
| Ctrl khi thả | Copy thay vì Move |

## Test

`python -m unittest test_folder_ops -v`. Test tự bật `QT_QPA_PLATFORM=offscreen` và chạy trên `tempfile.TemporaryDirectory`.

- `natural_key`: `Group_1, Group_2, …, Group_10` sắp đúng thứ tự. Tên có dấu cách và có nhiều đoạn số cũng đúng.
- `parse_folder_name` / `format_folder_name`: `Group_12`, `007`, `misc`, `a_b_3`, và `Post_99` → `Post_100`.
- `next_folder_name`: lấy theo cùng tiền tố, giữ độ rộng, và mẫu không có số.
- `merge_target`: các số khác tiền tố, không có folder nào có số, và hai folder bằng số.
- `transfer`:
  - move/copy thường;
  - mang theo file đi kèm;
  - trùng hệt (move thì nguồn vào Thùng rác, copy thì bỏ qua);
  - trùng tên khác nội dung thì cả nhóm thành `_1`, và `_2` khi `_1` đã có;
  - nguồn = đích;
  - file nguồn không tồn tại thì vào `errors`.
- Undo:
  - move rồi undo thì file về chỗ cũ;
  - copy rồi undo thì bản copy vào Thùng rác;
  - chỗ cũ đã bị chiếm thì bỏ qua và báo.
- Merge: folder rỗng bị xóa, folder còn sót được báo đúng danh sách.
- `grid_columns`: 300, 400, 799, 800, 1199, 1200 và 2000 px.
- Settings: đọc khi không có file, đọc JSON lỗi, ghi rồi đọc lại.
- Smoke test: tạo `MainWindow` với folder chính tạm có 3 folder ảnh, mở 4 docker, mở docker thứ 5 thì thay docker active, rồi chuyển chế độ lưới và ảnh đơn.
- Không test kéo thả bằng chuột thật. Phần này kiểm tra tay theo README.
