"""Small, fixed-endpoint Responses API client. Never return provider errors or credentials."""

import http.client
import json
import os
import re
import stat
from pathlib import Path

# Standard, short context. Values are micro-USD per token.
# https://developers.openai.com/api/docs/pricing
SOL = "gpt-6.2-sol"
ASTRA = "gpt-6.3-astra"
RATES = {SOL: (2, 10), ASTRA: (8, 40)}
MAX_INPUT_BYTES = 18_000
MAX_OUTPUT = {"morning": 4000, "decision": 5000, "ask": 3500, "weekly": 6000}
# At most one token per UTF-8 byte for ordinary text, plus a margin for the envelope.
INPUT_RESERVE = MAX_INPUT_BYTES + 2048
KEY_PATH = Path.home() / ".config" / "funddesk" / "openai.env"
SENSITIVE = re.compile(
    r"bearer\s+[^\s，。！？、；）]+|(?<![a-z0-9])(?:sk|rk)-[a-z0-9_.-]+"
    r"|(?:openai[_ -]?)?(?:api[_ -]?key|access[_ -]?token|password|密钥|密码)[\"'\s]*[:=：][\"'\s]*[^\s，。！？、；）]+",
    re.I,
)


class ProviderError(Exception):
    def __init__(self, message, uncertain=True):
        super().__init__(message)
        self.uncertain = uncertain


def load_key():
    key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not key:
        try:
            info = KEY_PATH.lstat()
            if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077 or info.st_uid != os.getuid():
                return ""
            for line in KEY_PATH.read_text("utf-8").splitlines():
                if line.startswith("OPENAI_API_KEY="):
                    key = line.split("=", 1)[1].strip().strip("\"'")
                    break
        except (OSError, UnicodeError):
            return ""
    return key if re.fullmatch(r"[A-Za-z0-9._-]{20,512}", key) else ""


def model_for(kind):
    return ASTRA if kind == "weekly" else SOL


def cost(model, tokens_in, tokens_out):
    inp, out = RATES[model]
    return inp * tokens_in + out * tokens_out


def ceiling(kind):
    return cost(model_for(kind), INPUT_RESERVE, MAX_OUTPUT[kind])


def _post(body, key):
    conn = http.client.HTTPSConnection("api.openai.com", timeout=90)
    try:
        conn.request("POST", "/v1/responses", body, {
            "Content-Type": "application/json", "Authorization": "Bearer " + key,
        })
        response = conn.getresponse()
        if response.status != 200:
            # Error bodies can contain credentials and input fragments.
            messages = {
                400: "模型不接受当前请求，请检查模型参数",
                401: "API 密钥无效，请在服务器更新",
                403: "当前项目没有模型访问权限",
                404: "当前项目无法使用此模型",
                429: "API 限流或额度不足，请查看 OpenAI 账单",
            }
            raise ProviderError(messages.get(response.status, "模型服务暂时不可用"),
                                uncertain=response.status not in messages)
        return json.loads(response.read(512 * 1024))
    except (OSError, http.client.HTTPException, ValueError):
        raise ProviderError("模型未正常响应，已保留本地分析") from None
    finally:
        conn.close()


def generate(kind, instructions, prompt):
    key = load_key()
    if not key:
        raise ProviderError("未配置可用的 API 密钥", False)
    if (len((instructions + prompt).encode()) > MAX_INPUT_BYTES or
            key in instructions + prompt or SENSITIVE.search(instructions + prompt)):
        raise ProviderError("输入超长或含疑似敏感信息，未发送", False)
    payload = dict(model=model_for(kind), input=prompt, instructions=instructions,
                   max_output_tokens=MAX_OUTPUT[kind], reasoning={"effort": "low"},
                   store=False, service_tier="default")
    res = _post(json.dumps(payload, ensure_ascii=False).encode(), key)
    if not isinstance(res, dict) or not isinstance(res.get("usage"), dict):
        raise ProviderError("未收到有效用量，已按上限预留费用")
    u = res["usage"]
    counts = [u.get("input_tokens"), u.get("output_tokens")]
    if not all(type(n) is int and 0 <= n <= 1_100_000 for n in counts):
        raise ProviderError("用量数据缺失，已按上限预留费用")
    parts = [p["text"] for message in (res.get("output") or [])
             if isinstance(message, dict) and message.get("type") == "message"
             for p in (message.get("content") or [])
             if isinstance(p, dict) and p.get("type") == "output_text" and isinstance(p.get("text"), str)]
    body = "\n".join(parts).strip()
    # Partial responses can omit risks or sources. Settle the cost but never publish them.
    if res.get("status") != "completed" or not body:
        return "", counts, "回答不完整，未作为研判展示"
    return SENSITIVE.sub("[已隐藏]", body.replace(key, "[已隐藏]")), counts, ""
