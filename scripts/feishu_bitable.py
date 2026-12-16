#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
飞书多维表格模块
负责将基金估值数据写入飞书多维表格（Bitable），支持按基金代码覆盖更新
"""

import os
import requests
import time
from typing import List, Dict, Optional


# ==================== 配置 ====================
# 飞书配置必须通过环境变量提供，避免将凭据提交到版本库。
FEISHU_APP_TOKEN = os.environ.get("FEISHU_APP_TOKEN")
FEISHU_APP_ID = os.environ.get("FEISHU_APP_ID")
FEISHU_APP_SECRET = os.environ.get("FEISHU_APP_SECRET")

# API 基础地址
FEISHU_BASE_URL = "https://open.feishu.cn/open-apis/bitable/v1/apps"
FEISHU_TOKEN_URL = "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal"

# 字段映射：基金数据 key -> 飞书多维表格列名
FIELD_MAPPING = {
    "fundcode": "基金代码",
    "name": "基金名称",
    "dwjz": "单位净值",
    "jzrq": "净值日期",
    "gsz": "实时估值",
    "gszzl": "涨跌幅",
    "gztime": "估值时间",
}

# 缓存 tenant_access_token，避免重复获取
_cached_tenant_token: Optional[str] = None


def get_tenant_access_token() -> Optional[str]:
    """
    使用 app_id 和 app_secret 自动获取 tenant_access_token

    该 token 有效期 2 小时，每次程序运行时自动获取，无需手动更新。

    Returns:
        tenant_access_token 字符串，失败返回 None
    """
    global _cached_tenant_token
    if _cached_tenant_token:
        return _cached_tenant_token

    if not FEISHU_APP_ID or not FEISHU_APP_SECRET:
        print("✗ 请设置 FEISHU_APP_ID 和 FEISHU_APP_SECRET 环境变量")
        return None

    payload = {
        "app_id": FEISHU_APP_ID,
        "app_secret": FEISHU_APP_SECRET,
    }
    try:
        resp = requests.post(FEISHU_TOKEN_URL, json=payload, timeout=10)
        resp.raise_for_status()
        data = resp.json()

        if data.get("code") != 0:
            print(f"✗ 获取 tenant_access_token 失败: {data.get('msg')}")
            return None

        token = data.get("tenant_access_token")
        if token:
            _cached_tenant_token = token
            print("✓ 自动获取 tenant_access_token 成功")
            return token
        else:
            print("✗ 响应中未找到 tenant_access_token")
            return None

    except Exception as e:
        print(f"✗ 获取 tenant_access_token 异常: {e}")
        return None


def _get_headers() -> dict:
    """获取请求头（自动使用 tenant_access_token）"""
    token = get_tenant_access_token()
    if not token:
        raise RuntimeError("无法获取 tenant_access_token，请检查 app_id 和 app_secret 配置")
    return {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json; charset=utf-8",
    }




def get_table_id(app_token: str) -> Optional[str]:
    """
    获取多维表格中第一个数据表的 table_id

    Args:
        app_token: 多维表格的 app_token

    Returns:
        table_id 字符串，失败返回 None
    """
    url = f"{FEISHU_BASE_URL}/{app_token}/tables"
    try:
        resp = requests.get(url, headers=_get_headers(), timeout=10)
        resp.raise_for_status()
        data = resp.json()

        if data.get("code") != 0:
            print(f"✗ 获取数据表失败: {data.get('msg')}")
            return None

        items = data.get("data", {}).get("items", [])
        if not items:
            print("✗ 多维表格中没有数据表")
            return None

        table_id = items[0]["table_id"]
        table_name = items[0].get("name", "未知")
        print(f"✓ 找到数据表: {table_name} (table_id={table_id})")
        return table_id

    except Exception as e:
        print(f"✗ 获取数据表异常: {e}")
        return None


def list_existing_records(
    app_token: str, table_id: str
) -> Dict[str, str]:
    """
    列出数据表中已有的所有记录，返回 {基金代码: record_id} 映射

    Args:
        app_token: 多维表格 app_token
        table_id: 数据表 ID

    Returns:
        字典 {基金代码: record_id}
    """
    fund_code_to_record_id = {}
    page_token = None
    has_more = True

    while has_more:
        url = f"{FEISHU_BASE_URL}/{app_token}/tables/{table_id}/records"
        params = {"page_size": 500}
        if page_token:
            params["page_token"] = page_token

        try:
            resp = requests.get(url, headers=_get_headers(), params=params, timeout=15)
            resp.raise_for_status()
            data = resp.json()

            if data.get("code") != 0:
                print(f"✗ 列出记录失败: {data.get('msg')}")
                break

            items = data.get("data", {}).get("items", [])
            for item in items:
                fields = item.get("fields", {})
                fund_code = fields.get("基金代码", "")
                record_id = item.get("record_id", "")
                if fund_code and record_id:
                    fund_code_to_record_id[fund_code] = record_id

            has_more = data.get("data", {}).get("has_more", False)
            page_token = data.get("data", {}).get("page_token")

        except Exception as e:
            print(f"✗ 列出记录异常: {e}")
            break

    print(f"✓ 已有 {len(fund_code_to_record_id)} 条记录在表中")
    return fund_code_to_record_id


def _build_fields(fund: Dict) -> Dict:
    """
    将基金原始数据转换为飞书多维表格的 fields 格式

    Args:
        fund: 基金原始数据字典

    Returns:
        飞书 fields 字典
    """
    fields = {}
    for raw_key, column_name in FIELD_MAPPING.items():
        value = fund.get(raw_key, "")
        if value == "":
            continue
        # 涨跌幅和估值用数字类型存储
        if raw_key in ("gszzl", "gsz", "dwjz"):
            try:
                value = float(value)
            except (ValueError, TypeError):
                pass
        fields[column_name] = value
    return fields


def batch_create_records(
    app_token: str, table_id: str, funds: List[Dict]
) -> bool:
    """
    批量新增记录

    Args:
        app_token: 多维表格 app_token
        table_id: 数据表 ID
        funds: 基金数据列表

    Returns:
        是否成功
    """
    if not funds:
        return True

    url = f"{FEISHU_BASE_URL}/{app_token}/tables/{table_id}/records/batch_create"
    records = [{"fields": _build_fields(fund)} for fund in funds]

    # 飞书 API 单次最多 500 条，按 500 分批
    for i in range(0, len(records), 500):
        batch = records[i: i + 500]
        payload = {"records": batch}
        try:
            resp = requests.post(
                url, headers=_get_headers(), json=payload, timeout=30
            )
            data = resp.json()
            if resp.status_code != 200 or data.get("code") != 0:
                print(f"✗ 批量新增记录失败 (HTTP {resp.status_code}): {data.get('msg', resp.text)}")
                return False
            print(f"  ✓ 新增 {len(batch)} 条记录成功")
        except Exception as e:
            print(f"✗ 批量新增记录异常: {e}")
            return False
        # 避免请求过快
        if i + 500 < len(records):
            time.sleep(0.5)

    return True


def batch_update_records(
    app_token: str,
    table_id: str,
    funds: List[Dict],
    fund_code_to_record_id: Dict[str, str],
) -> bool:
    """
    批量更新已有记录

    Args:
        app_token: 多维表格 app_token
        table_id: 数据表 ID
        funds: 基金数据列表
        fund_code_to_record_id: {基金代码: record_id} 映射

    Returns:
        是否成功
    """
    if not funds:
        return True

    url = f"{FEISHU_BASE_URL}/{app_token}/tables/{table_id}/records/batch_update"
    records = []
    for fund in funds:
        fund_code = fund.get("fundcode", "")
        record_id = fund_code_to_record_id.get(fund_code)
        if not record_id:
            continue
        records.append({
            "record_id": record_id,
            "fields": _build_fields(fund),
        })

    for i in range(0, len(records), 500):
        batch = records[i: i + 500]
        payload = {"records": batch}
        try:
            resp = requests.post(
                url, headers=_get_headers(), json=payload, timeout=30
            )
            data = resp.json()
            if resp.status_code != 200 or data.get("code") != 0:
                print(f"✗ 批量更新记录失败 (HTTP {resp.status_code}): {data.get('msg', resp.text)}")
                return False
            print(f"  ✓ 更新 {len(batch)} 条记录成功")
        except Exception as e:
            print(f"✗ 批量更新记录异常: {e}")
            return False
        if i + 500 < len(records):
            time.sleep(0.5)

    return True


def sync_to_feishu(results: List[Dict]) -> bool:
    """
    将基金估值数据同步到飞书多维表格（核心入口函数）

    逻辑：
    1. 获取数据表 table_id
    2. 列出已有记录，建立 {基金代码: record_id} 映射
    3. 根据基金代码区分：已有的走更新，新增的走创建

    Args:
        results: 基金估值数据列表

    Returns:
        是否成功
    """
    if not results:
        print("没有数据需要同步到飞书")
        return False

    print("\n" + "=" * 60)
    print(f"{'同步数据到飞书多维表格':^54}")
    print("=" * 60 + "\n")

    app_token = FEISHU_APP_TOKEN
    if not app_token:
        print("✗ 请设置 FEISHU_APP_TOKEN 环境变量")
        return False

    # 1. 获取 table_id
    table_id = get_table_id(app_token)
    if not table_id:
        return False

    # 2. 列出已有记录
    fund_code_to_record_id = list_existing_records(app_token, table_id)

    # 3. 区分新增和更新
    to_create = []
    to_update = []
    for fund in results:
        fund_code = fund.get("fundcode", "")
        if fund_code in fund_code_to_record_id:
            to_update.append(fund)
        else:
            to_create.append(fund)

    print(f"\n本次同步: 新增 {len(to_create)} 条, 更新 {len(to_update)} 条\n")

    success = True

    # 4. 执行新增
    if to_create:
        print(">> 新增记录...")
        if not batch_create_records(app_token, table_id, to_create):
            success = False

    # 5. 执行更新
    if to_update:
        print(">> 更新记录...")
        if not batch_update_records(
            app_token, table_id, to_update, fund_code_to_record_id
        ):
            success = False

    if success:
        print("\n✓ 飞书多维表格同步完成！")
    else:
        print("\n✗ 飞书多维表格同步存在部分失败")

    return success
