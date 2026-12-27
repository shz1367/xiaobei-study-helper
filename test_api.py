import requests

API_KEY = "<REDACTED_API_KEY>"
URL = "https://api.deepseek.com/chat/completions"

headers = {
    "Authorization": f"Bearer {API_KEY}",
    "Content-Type": "application/json"
}
data = {
    "model": "deepseek-chat",
    "messages": [{"role": "user", "content": "回复 ok"}],
    "stream": False
}

try:
    resp = requests.post(URL, headers=headers, json=data, timeout=30)
    print("状态码:", resp.status_code)
    print("返回内容:", resp.text)
except Exception as e:
    print("请求出错:", e)