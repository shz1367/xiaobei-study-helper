import os
import sys
from pathlib import Path
import webview
from api import Api

BASE_DIR = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
RES_DIR = Path(getattr(sys, "_MEIPASS", BASE_DIR))
WEB_DIR = RES_DIR / "web" if (RES_DIR / "web" / "index.html").exists() else BASE_DIR / "web"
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

def selftest():
    """打包后自检：验证本地数据库读写、PPT 解析、异常提示，不弹窗。"""
    import json
    import api
    import config
    out = {"steps": [], "ok": True}
    def step(name, cond, detail=""):
        out["steps"].append({"name": name, "ok": bool(cond), "detail": str(detail)})
        if not cond:
            out["ok"] = False
    try:
        a = api.Api()
        step("数据库初始化", (BASE_DIR / "xiaobei.db").exists())
        r = a.load_sample_ppt()
        step("示例PPT导入解析", r.get("ok"), r.get("message"))
        ppt = a.get_ppt(r["ppt_id"])
        step("PPT详情读取", ppt.get("ok") and len(ppt["item"]["slides"]) == 7)
        step("PPT文件存在性", ppt["item"].get("file_exists") is True)
        bad = a._import_file(BASE_DIR / "not_a_ppt.txt")
        step("非pptx异常处理", not bad.get("ok") and ".pptx" in bad.get("message", ""))
        a.save_doubt(r["ppt_id"], "all", "自检问题", "自检回答", "2")
        qs = a.list_doubts()
        step("疑惑本写入读取", len(qs.get("items", [])) == 1)
        a.toggle_doubt(qs["items"][0]["id"])
        step("疑惑本状态更新", a.list_doubts("resolved")["items"][0]["status"] == "resolved")
        import ai
        ppt_item = ppt["item"]
        no_key = ai.answer_question(ppt_item, "all", "变量是什么？", {"api_key": "", "base_url": "https://api.deepseek.com", "model": "deepseek-chat"})
        step("无API Key提示", not no_key.get("ok") and "API Key" in no_key.get("message", ""))
        bad_net = ai.answer_question(ppt_item, "all", "变量是什么？", {"api_key": "invalid-demo-key", "base_url": "http://127.0.0.1:9", "model": "deepseek-chat"})
        step("断网/接口失败提示不崩溃", not bad_net.get("ok") and bool(bad_net.get("message")))
        step("配置读取正常", isinstance(a.get_config(), dict))
    except Exception as e:
        import traceback
        out["ok"] = False
        out["exception"] = traceback.format_exc()
    (BASE_DIR / "selftest.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")

if __name__ == "__main__":
    try:
        if "--selftest" in sys.argv:
            selftest()
        else:
            main()
    except Exception:
        import traceback
        (BASE_DIR / "error.log").write_text(traceback.format_exc(), encoding="utf-8")
        raise