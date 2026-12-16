#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
天天基金历史净值查询模块
提供基金历史净值的批量查询功能
"""

import requests
import re
import time
from datetime import datetime, timedelta
from typing import List, Dict, Optional
from bs4 import BeautifulSoup


# 历史净值API接口
NET_VALUE_API = "http://fund.eastmoney.com/f10/F10DataApi.aspx"


def fetch_fund_history(fund_code: str, start_date: str, end_date: str, 
                       page: int = 1, per_page: int = 100) -> Optional[Dict]:
    """
    获取单只基金的历史净值数据
    
    Args:
        fund_code: 基金代码
        start_date: 开始日期，格式：YYYY-MM-DD
        end_date: 结束日期，格式：YYYY-MM-DD
        page: 页码，默认第1页
        per_page: 每页数量，默认100条
        
    Returns:
        包含数据列表和元信息的字典，失败返回None
        {
            'fundcode': 基金代码,
            'records': 总记录数,
            'pages': 总页数,
            'curpage': 当前页,
            'data': [净值数据列表]
        }
    """
    try:
        # 构建请求参数
        params = {
            'type': 'lsjz',        # 历史净值
            'code': fund_code,      # 基金代码
            'page': page,           # 页码
            'per': per_page,        # 每页数量
            'sdate': start_date,    # 开始日期
            'edate': end_date       # 结束日期
        }
        
        response = requests.get(NET_VALUE_API, params=params, timeout=10)
        response.raise_for_status()
        response.encoding = 'utf-8'
        
        # 提取apidata变量
        # 格式: var apidata={ content:"<table>...</table>",records:289,pages:289,curpage:1};
        match = re.search(r'var apidata=\s*{(.*?)};', response.text)
        if not match:
            return None
        
        apidata_str = match.group(1)
        
        # 提取各个字段
        content_match = re.search(r'content:"(.*?)",records', apidata_str)
        records_match = re.search(r'records:(\d+)', apidata_str)
        pages_match = re.search(r'pages:(\d+)', apidata_str)
        curpage_match = re.search(r'curpage:(\d+)', apidata_str)
        
        if not content_match or not records_match:
            return None
        
        html_content = content_match.group(1)
        total_records = int(records_match.group(1))
        total_pages = int(pages_match.group(1)) if pages_match else 1
        current_page = int(curpage_match.group(1)) if curpage_match else page
        
        # 解码转义的HTML
        html_content = html_content.replace('\\u003c', '<').replace('\\u003e', '>')
        
        # 使用BeautifulSoup解析HTML表格
        soup = BeautifulSoup(html_content, 'html.parser')
        tbody = soup.find('tbody')
        
        if not tbody:
            return {
                'fundcode': fund_code,
                'records': total_records,
                'pages': total_pages,
                'curpage': current_page,
                'data': []
            }
        
        # 解析所有数据行
        data_list = []
        for tr in tbody.find_all('tr'):
            tds = tr.find_all('td')
            if len(tds) >= 4:
                data_list.append({
                    'fundcode': fund_code,
                    'jzrq': tds[0].get_text(strip=True),      # 净值日期
                    'dwjz': tds[1].get_text(strip=True),      # 单位净值
                    'ljjz': tds[2].get_text(strip=True),      # 累计净值
                    'rzl': tds[3].get_text(strip=True)        # 日增长率
                })
        
        return {
            'fundcode': fund_code,
            'records': total_records,
            'pages': total_pages,
            'curpage': current_page,
            'data': data_list
        }
        
    except requests.exceptions.Timeout:
        print(f"✗ 基金 {fund_code}: 请求超时")
        return None
    except requests.exceptions.RequestException as e:
        print(f"✗ 基金 {fund_code}: 网络请求失败 - {e}")
        return None
    except Exception as e:
        print(f"✗ 基金 {fund_code}: 解析失败 - {e}")
        return None


def fetch_all_pages(fund_code: str, start_date: str, end_date: str) -> List[Dict]:
    """
    获取单只基金指定日期范围内的所有历史净值数据（自动分页）
    
    Args:
        fund_code: 基金代码
        start_date: 开始日期，格式：YYYY-MM-DD
        end_date: 结束日期，格式：YYYY-MM-DD
        
    Returns:
        净值数据列表
    """
    all_data = []
    
    # 第一次请求，获取总页数
    result = fetch_fund_history(fund_code, start_date, end_date, page=1, per_page=100)
    
    if not result:
        return []
    
    total_pages = result['pages']
    total_records = result['records']
    all_data.extend(result['data'])
    
    print(f"  基金 {fund_code}: 共 {total_records} 条记录，{total_pages} 页")
    
    # 如果有多页数据，继续获取
    if total_pages > 1:
        for page in range(2, total_pages + 1):
            print(f"  正在获取第 {page}/{total_pages} 页...", end=' ')
            result = fetch_fund_history(fund_code, start_date, end_date, page=page, per_page=100)
            
            if result and result['data']:
                all_data.extend(result['data'])
                print(f"✓ 成功")
            else:
                print(f"✗ 失败")
            
            # 避免请求过快
            time.sleep(0.5)
    
    return all_data


def fetch_funds_history(fund_codes: List[str], days: int = 7) -> List[Dict]:
    """
    批量获取多只基金的历史净值数据
    
    Args:
        fund_codes: 基金代码列表
        days: 获取最近N天的数据，默认7天
        
    Returns:
        所有基金的历史净值数据列表（合并）
    """
    # 计算日期范围
    end_date = datetime.now()
    start_date = end_date - timedelta(days=days)
    
    end_date_str = end_date.strftime('%Y-%m-%d')
    start_date_str = start_date.strftime('%Y-%m-%d')
    
    print(f"\n获取日期范围: {start_date_str} 至 {end_date_str} (最近 {days} 天)")
    print(f"开始获取 {len(fund_codes)} 只基金的历史净值数据...\n")
    
    all_results = []
    total = len(fund_codes)
    
    for idx, fund_code in enumerate(fund_codes, 1):
        print(f"[{idx}/{total}] 正在获取基金 {fund_code} 的历史数据...")
        
        data = fetch_all_pages(fund_code, start_date_str, end_date_str)
        
        if data:
            all_results.extend(data)
            print(f"  ✓ 成功获取 {len(data)} 条记录\n")
        else:
            print(f"  ✗ 获取失败\n")
        
        # 避免请求过快
        if idx < total:
            time.sleep(1)
    
    print(f"完成！共获取 {len(all_results)} 条历史净值记录\n")
    return all_results
