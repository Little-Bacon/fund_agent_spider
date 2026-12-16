#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
天天基金历史净值查询主程序
批量获取多只基金的历史净值数据并保存到CSV
"""

import json
import pandas as pd
from datetime import datetime
from pathlib import Path
import sys

# 添加当前目录到sys.path以支持导入fund_history
sys.path.insert(0, str(Path(__file__).parent))
import fund_history


# ==================== 配置参数 ====================
# 获取最近N天的历史数据（可修改此参数）
HISTORY_DAYS = 7  # 测试时使用7天，生产环境可改为730（两年）
# =================================================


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


def display_summary(results: list):
    """
    显示数据摘要统计
    
    Args:
        results: 基金数据列表
    """
    if not results:
        print("没有数据可展示")
        return
    
    # 统计信息
    df = pd.DataFrame(results)
    
    print("=" * 80)
    print(f"{'数据摘要':^76}")
    print("=" * 80)
    print(f"总记录数: {len(results)}")
    print(f"基金数量: {df['fundcode'].nunique()}")
    print(f"日期范围: {df['jzrq'].min()} 至 {df['jzrq'].max()}")
    print("=" * 80)
    
    # 显示每只基金的记录数
    fund_counts = df.groupby('fundcode').size().reset_index(name='记录数')
    print("\n每只基金的记录数：")
    print(fund_counts.to_string(index=False))
    print()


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
        filename = str(output_dir / f"fund_history_{HISTORY_DAYS}days_{timestamp}.csv")
    
    # 转换为DataFrame并排序
    df = pd.DataFrame(results)
    # 按基金代码和日期排序（日期倒序，最新的在前）
    df = df.sort_values(['fundcode', 'jzrq'], ascending=[True, False])
    
    # 保存到CSV
    df.to_csv(filename, index=False, encoding='utf-8-sig')
    print(f"✓ 数据已保存到: {filename}")
    print(f"  文件大小: {Path(filename).stat().st_size / 1024:.2f} KB")


def main():
    """主函数"""
    print("\n" + "=" * 60)
    print(f"{'天天基金历史净值查询':^54}")
    print("=" * 60)
    print(f"配置: 获取最近 {HISTORY_DAYS} 天的数据")
    print("=" * 60 + "\n")
    
    # 1. 读取配置文件
    config_path = Path(__file__).parent.parent / "data" / "fund.json"
    fund_codes = load_fund_config(str(config_path))
    if not fund_codes:
        return
    
    # 2. 批量获取历史数据
    results = fund_history.fetch_funds_history(fund_codes, days=HISTORY_DAYS)
    
    # 3. 显示摘要
    display_summary(results)
    
    # 4. 保存结果
    save_to_csv(results)
    
    print("\n" + "=" * 60)
    print(f"{'任务完成':^56}")
    print("=" * 60 + "\n")


if __name__ == "__main__":
    main()
