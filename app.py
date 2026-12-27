import os
import sys
from pathlib import Path
import webview
from api import Api

BASE_DIR = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
WEB_DIR = BASE_DIR / "web"
os.chdir(str(BASE_DIR))

def main():
    api = Api()
    html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    win = webview.create_window(
        "小北学习助手",
        html=html,
        js_api=api,
        width=1180,
        height=780,
        min_size=(960, 640)
    )
    api.set_window(win)
    webview.start()

if __name__ == "__main__":
    main()