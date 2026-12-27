"""DeepSeek 接口连通性自检：API Key 从本机 config.json 读取，不写入源码。"""
import requests
import config

API_KEY = config.load_config().get("api_key", "")
URL = "https://api.deepseek.com/chat/completions"

if not API_KEY:
    print("请先在应用设置或 config.json 中填写 DeepSeek API Key")
    raise SystemExit(0)

headers = {
    "Authorization": f"Bearer {API_KEY}",
    "Content-Type": "application/json"
}
data = {
    "model": config.load_config().get("model", "deepseek-chat"),
    "messages": [{"role": "user", "content": "回复 ok"}],
    "stream": False
}

try:
    resp = requests.post(URL, headers=headers, json=data, timeout=30)
    print("状态码:", resp.status_code)
    print("返回内容:", resp.text)
except Exception as e:
    print("请求出错:", e)
