#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
天天基金估值查询模块
提供纯粹的估值查询功能，不包含IO操作
"""

import requests
import json
import re
import time
from typing import List, Dict, Optional


# API接口地址
API_URL = "http://fundgz.1234567.com.cn/js/{fundcode}.js"


def fetch_fund_valuation(fund_code: str) -> Optional[Dict]:
    """
    获取单只基金的估值数据
    
    Args:
        fund_code: 基金代码
        
    Returns:
        基金数据字典（原始API返回），失败返回None
        
    数据字段说明：
        - fundcode: 基金代码
        - name: 基金名称
        - dwjz: 单位净值
        - jzrq: 净值日期
        - gsz: 实时估值
        - gszzl: 涨跌幅(%)
        - gztime: 估值时间
    """
    try:
        url = API_URL.format(fundcode=fund_code)
        # 添加时间戳避免缓存
        params = {'rt': int(time.time() * 1000)}
        
        response = requests.get(url, params=params, timeout=10)
        response.raise_for_status()
        
        # 使用正则表达式提取JSON数据
        # 格式: jsonpgz({...})
        # 使用贪婪匹配，确保能正确解析包含括号的基金名称
        match = re.search(r'jsonpgz\((.*)\)', response.text)
        if match:
            json_str = match.group(1)
            data = json.loads(json_str)
            return data
        else:
            print(f"✗ 基金 {fund_code}: 数据格式解析失败")
            return None
            
    except requests.exceptions.Timeout:
        print(f"✗ 基金 {fund_code}: 请求超时")
        return None
    except requests.exceptions.RequestException as e:
        print(f"✗ 基金 {fund_code}: 网络请求失败 - {e}")
        return None
    except json.JSONDecodeError:
        print(f"✗ 基金 {fund_code}: JSON解析失败")
        return None


def fetch_funds_valuation(fund_codes: List[str]) -> List[Dict]:
    """
    批量获取基金估值数据
    
    Args:
        fund_codes: 基金代码列表
        
    Returns:
        基金数据列表（仅包含成功获取的数据）
    """
    results = []
    total = len(fund_codes)
    
    print(f"\n开始获取 {total} 只基金的估值数据...\n")
    
    for idx, fund_code in enumerate(fund_codes, 1):
        print(f"[{idx}/{total}] 正在获取基金 {fund_code}...", end=' ')
        
        data = fetch_fund_valuation(fund_code)
        if data:
            results.append(data)
            print(f"✓ 成功 - {data.get('name', '未知')}")
        
        # 添加延时，避免请求过快
        if idx < total:
            time.sleep(0.5)
    
    print(f"\n完成！成功获取 {len(results)}/{total} 只基金数据\n")
    return results
