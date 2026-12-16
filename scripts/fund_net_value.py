#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
天天基金净值查询模块
提供基金最新净值的查询功能
"""

import requests
import re
import time
from typing import List, Dict, Optional
from bs4 import BeautifulSoup


# 历史净值API接口
NET_VALUE_API = "http://fund.eastmoney.com/f10/F10DataApi.aspx"


def fetch_fund_net_value(fund_code: str) -> Optional[Dict]:
    """
    获取单只基金的最新净值数据
    
    Args:
        fund_code: 基金代码
        
    Returns:
        基金净值数据字典，失败返回None
        
    数据字段说明：
        - fundcode: 基金代码
        - name: 基金名称（从fund.json中获取）
        - jzrq: 净值日期
        - dwjz: 单位净值
        - ljjz: 累计净值
        - rzl: 日增长率
        - sgzt: 申购状态
        - shzt: 赎回状态
    """
    try:
        # 构建请求参数：获取第1页，每页1条记录（即最新的净值）
        params = {
            'type': 'lsjz',      # 历史净值
            'code': fund_code,    # 基金代码
            'page': 1,            # 第1页
            'per': 1              # 每页1条
        }
        
        response = requests.get(NET_VALUE_API, params=params, timeout=10)
        response.raise_for_status()
        response.encoding = 'utf-8'
        
        # 提取JS变量中的HTML内容
        # 格式: var apidata={ content:"<table>...</table>",records:289,pages:289,curpage:1};
        match = re.search(r'content:"(.*?)",records', response.text)
        if not match:
            print(f"✗ 基金 {fund_code}: 数据格式解析失败")
            return None
        
        html_content = match.group(1)
        # 解码转义的HTML
        html_content = html_content.replace('\\u003c', '<').replace('\\u003e', '>')
        
        # 使用BeautifulSoup解析HTML表格
        soup = BeautifulSoup(html_content, 'html.parser')
        tbody = soup.find('tbody')
        
        if not tbody:
            print(f"✗ 基金 {fund_code}: 未找到数据")
            return None
        
        # 获取第一行数据（最新净值）
        tr = tbody.find('tr')
        if not tr:
            print(f"✗ 基金 {fund_code}: 未找到数据行")
            return None
        
        tds = tr.find_all('td')
        if len(tds) < 6:
            print(f"✗ 基金 {fund_code}: 数据列数不足")
            return None
        
        # 提取数据
        data = {
            'fundcode': fund_code,
            'jzrq': tds[0].get_text(strip=True),      # 净值日期
            'dwjz': tds[1].get_text(strip=True),      # 单位净值
            'ljjz': tds[2].get_text(strip=True),      # 累计净值
            'rzl': tds[3].get_text(strip=True),       # 日增长率
            'sgzt': tds[4].get_text(strip=True),      # 申购状态
            'shzt': tds[5].get_text(strip=True)       # 赎回状态
        }
        
        return data
        
    except requests.exceptions.Timeout:
        print(f"✗ 基金 {fund_code}: 请求超时")
        return None
    except requests.exceptions.RequestException as e:
        print(f"✗ 基金 {fund_code}: 网络请求失败 - {e}")
        return None
    except Exception as e:
        print(f"✗ 基金 {fund_code}: 解析失败 - {e}")
        return None


def fetch_funds_net_value(fund_codes: List[str]) -> List[Dict]:
    """
    批量获取基金净值数据
    
    Args:
        fund_codes: 基金代码列表
        
    Returns:
        基金净值数据列表（仅包含成功获取的数据）
    """
    results = []
    total = len(fund_codes)
    
    print(f"\n开始获取 {total} 只基金的净值数据...\n")
    
    for idx, fund_code in enumerate(fund_codes, 1):
        print(f"[{idx}/{total}] 正在获取基金 {fund_code}...", end=' ')
        
        data = fetch_fund_net_value(fund_code)
        if data:
            results.append(data)
            print(f"✓ 成功 - 净值日期: {data.get('jzrq', '未知')}, 单位净值: {data.get('dwjz', '未知')}")
        
        # 添加延时，避免请求过快
        if idx < total:
            time.sleep(0.5)
    
    print(f"\n完成！成功获取 {len(results)}/{total} 只基金数据\n")
    return results
