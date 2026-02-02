#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
天天基金估值爬虫
用于获取自选基金的每日实时估值数据
"""

import requests
import json
import re
import time
from datetime import datetime
from typing import List, Dict, Optional
import pandas as pd


class FundValuationSpider:
    """天天基金估值爬虫类"""
    
    # API接口地址
    API_URL = "http://fundgz.1234567.com.cn/js/{fundcode}.js"
    
    def __init__(self, config_file: str = "config.json"):
        """
        初始化爬虫
        
        Args:
            config_file: 配置文件路径
        """
        self.config_file = config_file
        self.fund_codes = []
        self.results = []
        
    def load_config(self) -> List[str]:
        """
        从配置文件读取基金代码列表
        
        Returns:
            基金代码列表
        """
        try:
            with open(self.config_file, 'r', encoding='utf-8') as f:
                config = json.load(f)
                self.fund_codes = config.get('funds', [])
                print(f"✓ 成功加载 {len(self.fund_codes)} 只基金代码")
                return self.fund_codes
        except FileNotFoundError:
            print(f"✗ 错误：找不到配置文件 {self.config_file}")
            return []
        except json.JSONDecodeError:
            print(f"✗ 错误：配置文件 {self.config_file} 格式错误")
            return []
    
    def fetch_fund_data(self, fund_code: str) -> Optional[Dict]:
        """
        获取单只基金的估值数据
        
        Args:
            fund_code: 基金代码
            
        Returns:
            基金数据字典，失败返回None
        """
        try:
            url = self.API_URL.format(fundcode=fund_code)
            # 添加时间戳避免缓存
            params = {'rt': int(time.time() * 1000)}
            
            response = requests.get(url, params=params, timeout=10)
            response.raise_for_status()
            
            # 使用正则表达式提取JSON数据
            # 格式: jsonpgz({...})
            match = re.search(r'jsonpgz\((.*?)\)', response.text)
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
    
    def fetch_all_funds(self) -> List[Dict]:
        """
        获取所有自选基金的估值数据
        
        Returns:
            基金数据列表
        """
        self.results = []
        total = len(self.fund_codes)
        
        print(f"\n开始获取 {total} 只基金的估值数据...\n")
        
        for idx, fund_code in enumerate(self.fund_codes, 1):
            print(f"[{idx}/{total}] 正在获取基金 {fund_code}...", end=' ')
            
            data = self.fetch_fund_data(fund_code)
            if data:
                self.results.append(data)
                print(f"✓ 成功 - {data.get('name', '未知')}")
            
            # 添加延时，避免请求过快
            if idx < total:
                time.sleep(0.5)
        
        print(f"\n完成！成功获取 {len(self.results)}/{total} 只基金数据\n")
        return self.results
    
    def display_results(self):
        """在控制台以表格形式展示结果"""
        if not self.results:
            print("没有数据可展示")
            return
        
        # 准备数据
        display_data = []
        for fund in self.results:
            display_data.append({
                '基金代码': fund.get('fundcode', ''),
                '基金名称': fund.get('name', ''),
                '单位净值': fund.get('dwjz', ''),
                '净值日期': fund.get('jzrq', ''),
                '实时估值': fund.get('gsz', ''),
                '涨跌幅(%)': fund.get('gszzl', ''),
                '估值时间': fund.get('gztime', '')
            })
        
        # 使用pandas创建表格
        df = pd.DataFrame(display_data)
        
        # 设置显示选项
        pd.set_option('display.max_columns', None)
        pd.set_option('display.width', None)
        pd.set_option('display.unicode.east_asian_width', True)
        
        print("=" * 120)
        print(f"{'基金估值数据':^116}")
        print("=" * 120)
        print(df.to_string(index=False))
        print("=" * 120)
        print(f"\n更新时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        
    def save_to_csv(self, filename: str = None):
        """
        保存结果到CSV文件
        
        Args:
            filename: 输出文件名，默认使用时间戳
        """
        if not self.results:
            print("没有数据可保存")
            return
        
        if filename is None:
            # datetime.today
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            filename = f"fund_valuation_{timestamp}.csv"
        
        # 准备数据
        data_to_save = []
        for fund in self.results:
            data_to_save.append({
                '基金代码': fund.get('fundcode', ''),
                '基金名称': fund.get('name', ''),
                '单位净值': fund.get('dwjz', ''),
                '净值日期': fund.get('jzrq', ''),
                '实时估值': fund.get('gsz', ''),
                '涨跌幅(%)': fund.get('gszzl', ''),
                '估值时间': fund.get('gztime', '')
            })
        
        df = pd.DataFrame(data_to_save)
        df.to_csv(filename, index=False, encoding='utf-8-sig')
        print(f"✓ 数据已保存到: {filename}")
    
    def save_to_json(self, filename: str = None):
        """
        保存结果到JSON文件
        
        Args:
            filename: 输出文件名，默认使用时间戳
        """
        if not self.results:
            print("没有数据可保存")
            return
        
        if filename is None:
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            filename = f"fund_valuation_{timestamp}.json"
        
        with open(filename, 'w', encoding='utf-8') as f:
            json.dump(self.results, f, ensure_ascii=False, indent=2)
        
        print(f"✓ 数据已保存到: {filename}")
    
    def run(self, save_csv: bool = False, save_json: bool = False):
        """
        运行爬虫主流程
        
        Args:
            save_csv: 是否保存为CSV
            save_json: 是否保存为JSON
        """
        print("\n" + "=" * 60)
        print(f"{'天天基金估值爬虫':^54}")
        print("=" * 60 + "\n")
        
        # 1. 加载配置
        if not self.load_config():
            return
        
        # 2. 获取数据
        self.fetch_all_funds()
        
        # 3. 展示结果
        self.display_results()
        
        # 4. 保存数据
        if save_csv:
            self.save_to_csv()
        
        if save_json:
            self.save_to_json()


def main():
    """主函数"""
    # 创建爬虫实例
    spider = FundValuationSpider()
    
    # 运行爬虫
    # 设置 save_csv=True 或 save_json=True 可以保存数据到文件
    spider.run(save_csv=True, save_json=False)


if __name__ == "__main__":
    main()
