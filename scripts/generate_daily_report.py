#!/usr/bin/env python3
"""Generate a detailed daily fund valuation report and push to Feishu.

Usage: python scripts/generate_daily_report.py <folder_token>

Requires:
- requests
- json
- pathlib
- datetime
- os (for env vars)

Env vars:
 - FEISHU_APP_ID
 - FEISHU_APP_SECRET
"""
import os
import json
import pathlib
import datetime
import requests
import sys

# Auto-load .env file if present
env_path = pathlib.Path(__file__).parent.parent / ".env"
if env_path.exists():
    with env_path.open() as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and"="in line:
                k,v=line.split("=",1)
                os.environ.setdefault(k.strip(), v.strip())

FEISHU_APP_ID = os.environ.get("FEISHU_APP_ID")
FEISHU_APP_SECRET = os.environ.get("FEISHU_APP_SECRET")

if not FEISHU_APP_ID or not FEISHU_APP_SECRET:
    raise RuntimeError("FEISHU_APP_ID and FEISHU_APP_SECRET must be set in env")

if len(sys.argv) < 2:
    print("Usage: python scripts/generate_daily_report.py <folder_token>")
    sys.exit(1)

folder_token = sys.argv[1]

# 1. Load latest valuation JSON
result_dir = pathlib.Path(__file__).parent.parent / "result"
json_files = sorted(result_dir.glob("fund_valuation_*.json"))
if not json_files:
    raise FileNotFoundError("No fund valuation JSON found in result/")
latest_file = json_files[-1]
with latest_file.open("r", encoding="utf-8") as f:
    funds = json.load(f)

# 2. Build detailed Markdown
now = datetime.datetime.now()
report_lines = [
    f"# 基金估值日报 {now:%Y-%m-%d %H:%M}"
]
# Market overview placeholder (extend with real API if desired)
report_lines.extend([
    "## 大盘概况",
    "> 暂缺大盘数据，需使用相应 API 进行补齐。",
    "",
])

report_lines.append("## 基金评估")
report_lines.append("")
# Header table
headers = ["代码", "名称", "单位净值", "估值", "涨跌幅", "持仓占比", "最新净值", "估值日期"]
cols = ['fundcode','name','dwjz','gsz','gszzl','hold_ratio','latest_dwjz','gs_date']
report_lines.append("| " + " | ".join(headers) + " |")
report_lines.append("|" + "---|" * len(headers))
for f in funds[:20]:
    row = [str(f.get(col, "")) for col in cols]
    report_lines.append("| " + " | ".join(row) + " |")

report_lines.append("")
report_lines.append("> 以上为示例摘要，详细数据请查看原始 JSON。")
md_text = "\n".join(report_lines)

# 3. Authenticate
auth_resp = requests.post(
    "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal",
    json={"app_id": FEISHU_APP_ID, "app_secret": FEISHU_APP_SECRET},
)
auth_resp.raise_for_status()
token = auth_resp.json()["tenant_access_token"]
headers_http = {
    "Authorization": f"Bearer {token}",
    "Content-Type": "application/json; charset=utf-8",
}

# 4. Create doc under folder
create_resp = requests.post(
    "https://open.feishu.cn/open-apis/doc/v1/documents",
    headers=headers_http,
    json={
        "parent_node": folder_token,
        "doc_type": "docx",
        "title": f"基金估值日报 {now:%Y-%m-%d %H:%M}",
    },
)
create_resp.raise_for_status()
create_data = create_resp.json()
if create_data["code"] != 0:
    raise RuntimeError(f"Create doc failed: {create_data.get('msg')}")
doc_id = create_data["data"]["document"]["doc_id"]

# 5. Update content (plain text blocks)
blocks = [{"tag": "text", "text": line + "\n"} for line in md_text.split("\n")]
content_payload = {"content": json.dumps(blocks)}
update_resp = requests.put(
    f"https://open.feishu.cn/open-apis/doc/v1/documents/{doc_id}/content",
    headers=headers_http,
    json=content_payload,
)
update_resp.raise_for_status()
update_data = update_resp.json()
if update_data["code"] != 0:
    raise RuntimeError(f"Update doc content failed: {update_data.get('msg')}")

print(f"✅ 文档已创建: https://my.feishu.cn/docs/{doc_id}")

if __name__ == "__main__":
    pass
