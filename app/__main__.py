"""Khởi động ShortStudio: python -m app"""
import socket
import sys
import threading
import webbrowser

HOST, PORT = "127.0.0.1", 8765
URL = f"http://{HOST}:{PORT}"


def _port_busy() -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex((HOST, PORT)) == 0


def _lower_priority():
    """Chạy ở mức ưu tiên "dưới bình thường": Whisper, tách giọng, FFmpeg (tiến trình con thừa hưởng mức này)
    vẫn dùng hết CPU khi máy rảnh, nhưng nhường ngay cho trình duyệt / ứng dụng khác → máy không bị đơ."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        from ctypes import wintypes

        k32 = ctypes.windll.kernel32
        k32.GetCurrentProcess.restype = wintypes.HANDLE  # handle 64-bit: không khai báo thì ctypes cắt còn 32-bit
        k32.SetPriorityClass.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        k32.SetPriorityClass(k32.GetCurrentProcess(), 0x4000)  # BELOW_NORMAL_PRIORITY_CLASS
    except Exception:
        pass


def main():
    no_browser = "--no-browser" in sys.argv
    if _port_busy():
        print(f"ShortStudio đang chạy sẵn tại {URL}")
        if not no_browser:
            webbrowser.open(URL)
        return
    _lower_priority()
    import uvicorn

    from .server import app

    print("=" * 56)
    print(f"  ShortStudio đang chạy tại: {URL}")
    print("  Giữ cửa sổ này mở trong lúc dùng tool. Đóng cửa sổ = tắt tool.")
    print("=" * 56)
    if not no_browser:
        threading.Timer(1.5, lambda: webbrowser.open(URL)).start()
    uvicorn.run(app, host=HOST, port=PORT, log_level="warning")


if __name__ == "__main__":
    main()
