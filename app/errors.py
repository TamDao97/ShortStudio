import threading


class Cancelled(Exception):
    """Người dùng đã hủy công việc."""


class UserError(Exception):
    """Lỗi có thông báo dễ hiểu để hiển thị cho người dùng."""


def run_cancellable(fn, cancel: threading.Event | None, on_cancel=None):
    """Chạy fn() ở luồng phụ, chờ xong nhưng dừng ngay khi người dùng bấm Hủy.

    Dùng cho các lệnh chờ lâu không tự kiểm tra lệnh hủy (gọi AI dịch / viết nội dung).
    on_cancel() được gọi để cắt kết nối đang chờ (nếu có); luồng phụ tự kết thúc sau."""
    if cancel is None:
        return fn()
    result: dict = {}

    def work():
        try:
            result["value"] = fn()
        except BaseException as e:  # chuyển lỗi về luồng chính
            result["error"] = e

    t = threading.Thread(target=work, daemon=True)
    t.start()
    while t.is_alive():
        t.join(0.25)
        if cancel.is_set():
            if on_cancel:
                try:
                    on_cancel()
                except Exception:
                    pass
            raise Cancelled()
    if "error" in result:
        raise result["error"]
    return result.get("value")
