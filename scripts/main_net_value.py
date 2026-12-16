#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
天天基金净值查询主程序
负责读取配置、调用查询函数、保存结果
"""

import json
import pandas as pd
from datetime import datetime
from pathlib import Path
import sys

# 添加当前目录到sys.path以支持导入fund_net_value
sys.path.insert(0, str(Path(__file__).parent))
import fund_net_value


def load_fund_config(config_file: str = "fund.json") -> list:
    """
    从配置文件读取基金代码列表
    
    Args:
        config_file: 配置文件路径
        
    Returns:
        基金代码列表
    """
    try:
        with open(config_file, 'r', encoding='utf-8') as f:
            config = json.load(f)
            fund_codes = config.get('funds', [])
            print(f"✓ 成功加载 {len(fund_codes)} 只基金代码")
            return fund_codes
    except FileNotFoundError:
        print(f"✗ 错误：找不到配置文件 {config_file}")
        return []
    except json.JSONDecodeError:
        print(f"✗ 错误：配置文件 {config_file} 格式错误")
        return []


def display_results(results: list):
    """
    在控制台以表格形式展示结果
    
    Args:
        results: 基金数据列表
    """
    if not results:
        print("没有数据可展示")
        return
    
    # 准备数据
    display_data = []
    for fund in results:
        display_data.append({
            '基金代码': fund.get('fundcode', ''),
            '净值日期': fund.get('jzrq', ''),
            '单位净值': fund.get('dwjz', ''),
            '累计净值': fund.get('ljjz', ''),
            '日增长率': fund.get('rzl', ''),
            '申购状态': fund.get('sgzt', ''),
            '赎回状态': fund.get('shzt', '')
        })
    
    # 使用pandas创建表格
    df = pd.DataFrame(display_data)
    
    # 设置显示选项
    pd.set_option('display.max_columns', None)
    pd.set_option('display.width', None)
    pd.set_option('display.unicode.east_asian_width', True)
    
    print("=" * 120)
    print(f"{'基金净值数据':^116}")
    print("=" * 120)
    print(df.to_string(index=False))
    print("=" * 120)
    print(f"\n更新时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")


def save_to_csv(results: list, filename: str = None):
    """
    保存结果到CSV文件
    
    Args:
        results: 基金数据列表
        filename: 输出文件名，默认使用时间戳
    """
    if not results:
        print("没有数据可保存")
        return
    
    if filename is None:
        timestamp = datetime.today().strftime('%Y%m%d')
        output_dir = Path(__file__).parent.parent / "result"
        filename = str(output_dir / f"fund_net_value_{timestamp}.csv")
    
    # 准备数据
    data_to_save = []
    for fund in results:
        data_to_save.append({
            '基金代码': fund.get('fundcode', ''),
            '净值日期': fund.get('jzrq', ''),
            '单位净值': fund.get('dwjz', ''),
            '累计净值': fund.get('ljjz', ''),
            '日增长率': fund.get('rzl', ''),
            '申购状态': fund.get('sgzt', ''),
            '赎回状态': fund.get('shzt', '')
        })
    
    df = pd.DataFrame(data_to_save)
    df.to_csv(filename, index=False, encoding='utf-8-sig')
    print(f"✓ 数据已保存到: {filename}")


def main():
    """主函数"""
    print("\n" + "=" * 60)
    print(f"{'天天基金净值查询':^54}")
    print("=" * 60 + "\n")
    
    # 1. 读取配置文件
    config_path = Path(__file__).parent.parent / "data" / "fund.json"
    fund_codes = load_fund_config(str(config_path))
    if not fund_codes:
        return
    
    # 2. 调用净值查询函数
    results = fund_net_value.fetch_funds_net_value(fund_codes)
    
    # 3. 展示结果
    display_results(results)
    
    # 4. 保存结果
    save_to_csv(results)


if __name__ == "__main__":
    main()
