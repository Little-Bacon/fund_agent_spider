#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
基金日报生成器 - 完整分析模块
生成包含新闻、大盘、基金分析、操作建议的日报
"""

import json
import requests
from datetime import datetime, timedelta
from typing import List, Dict, Optional
import sys
import os

sys.path.insert(0, str(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from scripts.fund_valuation import fetch_funds_valuation


class DailyReportGenerator:
    def __init__(self, fund_codes_file="fund.json"):
        self.config_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "data", fund_codes_file
        )
        self.fund_codes = self._load_fund_codes()
        self.today = datetime.now().strftime("%Y-%m-%d")
        
    def _load_fund_codes(self) -> List[str]:
        """加载基金代码"""
        try:
            with open(self.config_path, 'r', encoding='utf-8') as f:
                config = json.load(f)
                return config.get('funds', [])
        except Exception as e:
            print(f"警告: 无法加载基金代码: {e}")
            return []
    
    def get_index_data(self) -> Dict:
        """获取主要指数数据"""
        indices = {}
        
        # A股指数
        for name, code, suffix in [
            ('上证指数', '000001', 'SS'),
            ('深证成指', '399001', 'SZ'),
            ('创业板指', '399006', 'SZ'),
            ('恒生科技', '512760', 'SS'),  # 恒生科技ETF
        ]:
            try:
                url = f"https://query1.finance.yahoo.com/v8/finance/chart/{code}.{suffix}?interval=1d&range=5d"
                resp = requests.get(url, timeout=10)
                data = resp.json()
                
                if 'chart' in data:
                    result = data['chart']['result'][0]
                    meta = result.get('meta', {})
                    timestamps = result.get('timestamp', [])
                    quote = result.get('indicators', {}).get('quote', [{}])[0]
                    close_prices = quote.get('close', [])
                    
                    if close_prices:
                        current = close_prices[-1]
                        previous = close_prices[0] if len(close_prices) > 1 else current
                        pct_change = ((current - previous) / previous * 100) if previous != 0 else 0
                        
                        indices[name] = {
                            'price': current,
                            'change': pct_change,
                            'trend': '↑' if pct_change > 0 else ('↓' if pct_change < 0 else '—')
                        }
            except Exception as e:
                print(f"获取指数 {name} 失败: {e}")
        
        # 美股指数
        for name, symbol in [
            ('标普500', 'SPX'),
            ('道琼斯', 'DJI'),
            ('纳斯达克', 'IXIC'),
        ]:
            try:
                url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?interval=1d&range=5d"
                resp = requests.get(url, timeout=10)
                data = resp.json()
                
                if 'chart' in data:
                    result = data['chart']['result'][0]
                    meta = result.get('meta', {})
                    timestamps = result.get('timestamp', [])
                    quote = result.get('indicators', {}).get('quote', [{}])[0]
                    close_prices = quote.get('close', [])
                    
                    if close_prices:
                        current = close_prices[-1]
                        previous = close_prices[0] if len(close_prices) > 1 else current
                        pct_change = ((current - previous) / previous * 100) if previous != 0 else 0
                        
                        indices[name] = {
                            'price': current,
                            'change': pct_change,
                            'trend': '↑' if pct_change > 0 else ('↓' if pct_change < 0 else '—')
                        }
            except Exception as e:
                print(f"获取美股指数 {name} 失败: {e}")
        
        return indices
    
    def get_fund_data(self) -> List[Dict]:
        """获取基金估值数据"""
        try:
            # 优先读取当天的result
            result_path = os.path.join(
                os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                "result",
                f"fund_valuation_{self.today}.json"
            )
            
            if os.path.exists(result_path):
                with open(result_path, 'r', encoding='utf-8') as f:
                    return json.load(f)
            else:
                print(f"当天数据不存在，将调用API获取...")
                return fetch_funds_valuation(self.fund_codes)
        except Exception as e:
            print(f"获取基金数据失败: {e}")
            return []
    
    def analyze_single_fund(self, fund: Dict) -> Dict:
        """分析单只基金"""
        name = fund.get('name', '')
        code = fund.get('fundcode', '')
        dwjz = float(fund.get('dwjz', 0))
        gsz = float(fund.get('gsz', 0))
        gszzl = float(fund.get('gszzl', 0))
        
        # 计算投资价值比
        premium = ((gsz - dwjz) / dwjz * 100) if dwjz > 0 else 0
        
        # 判断利好/利空
        signal = "中性"
        if gszzl > 1.5:
            signal = "强利好"
        elif gszzl > 0.5:
            signal = "利好"
        elif gszzl < -1.5:
            signal = "强利空"
        elif gszzl < -0.5:
            signal = "利空"
        
        # 操作建议
        advice = ""
        if signal in ["强利好", "利好"]:
            advice = "可考虑增持或持有"
        elif signal in ["强利空", "利空"]:
            advice = "建议减持或观望"
        else:
            advice = "继续持有"
        
        # 注意到高性价比
        if premium > 5:
            advice += " (注意高性价比)"
        
        return {
            'code': code,
            'name': name,
            'dwjz': dwjz,
            'gsz': gsz,
            'gszzl': gszzl,
            'premium': premium,
            'signal': signal,
            'advice': advice
        }
    
    def get_news(self) -> List[str]:
        """获取或缓存热点新闻"""
        news_cache = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "data", "today_news.json"
        )
        
        # 尝试从API获取
        try:
            # 东方财富热点
            url = "http://push2.eastmoney.com/api/qt/clist/get?pn=1&pz=10&fields=f14"
            resp = requests.get(url, timeout=5)
            data = resp.json()
            
            if data.get('data', {}).get('diff'):
                news = [item.get('f14', '') for item in data['data']['diff'].values()]
                news = [n for n in news if n][:5]
                
                # 缓存
                with open(news_cache, 'w', encoding='utf-8') as f:
                    json.dump(news, f, ensure_ascii=False)
                
                return news
        except:
            pass
        
        # 读取缓存
        if os.path.exists(news_cache):
            try:
                with open(news_cache, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except:
                pass
        
        return ["热点新闻暂无更新", "市场交投冷静", "持续关注价值分化"]
    
    def generate_report(self) -> str:
        """生成完整日报"""
        # 获取数据
        indices = self.get_index_data()
        funds = self.get_fund_data()
        news = self.get_news()
        
        # 分析基金
        fund_analyses = [self.analyze_single_fund(f) for f in funds]
        
        # 分类基金
        sector_funds = []  # 行业/资金
        other_funds = []   # 其他
        
        sector_keywords = ['半导体', '金融', '医疗', '消费', '科技', 
                          '能源', '农业', '建筑', '工业', '电子',
                          '机器', '军工', '汽车', '网络', '人工智能']
        
        for analysis in fund_analyses:
            is_sector = any(kw in analysis['name'] for kw in sector_keywords)
            if is_sector:
                sector_funds.append(analysis)
            else:
                other_funds.append(analysis)
        
        # 生成报告
        report = []
        report.append("# ▔"*30)
        report.append("# 基金估值日报")
        report.append(f"# {self.today}")
        report.append("# ▔"*30)
        report.append("")
        
        # 1. 新闻模块
        report.append("## 1. 重要新闻")
        report.append("")
        for i, item in enumerate(news[:5], 1):
            report.append(f"{i}. {item}")
        report.append("")
        
        # 2. 大盘情况
        report.append("## 2. 大盘分析")
        report.append("")
        report.append("| 市场 | 指数 | 收盘 | 涨跌(%) | 走势 |")
        report.append("|---|---|---|---|---|")
        
        for name, data in indices.items():
            trend = data['trend']
            change_str = f"{data['change']:+.2f}%" if data['change'] != 0 else "0.00%"
            report.append(f"| {name} | -- | {data['price']:.2f} | {change_str} | {trend} |")
        report.append("")
        
        # 大盘评价
        rises = sum(1 for d in indices.values() if d['change'] > 0)
        total = len(indices)
        if rises >= total * 0.6:
            big_picture = "大盘表现强势，多数指数收涨"
        elif rises >= total * 0.3:
            big_picture = "大盘分化，部分指数走强"
        else:
            big_picture = "大盘弱势，多数指数走弱"
        
        report.append(f"> 大盘评价: **{big_picture}**")
        report.append("")
        
        # 3. 基金分析（行业/区域资金）
        report.append("## 3. 行业基金分析")
        report.append("")
        
        if sector_funds:
            report.append("| 基金代码 | 基金名称 | 今日变幅 | 投资价值比 | 评级 | 建议 |")
            report.append("|---|---|---|---|---|---|")
            
            for fund in sorted(sector_funds, key=lambda x: x['gszzl'], reverse=True):
                change_str = f"{fund['gszzl']:+.2f}%"
                premium_str = f"{fund['premium']:+.1f}%"
                
                # 信号灯
                if fund['signal'] == "强利好":
                    signal_str = "\U0001f7e2 \u5f3a"
                elif fund['signal'] == "利好":
                    signal_str = "\U0001f7e1 \u4e2d"
                elif fund['signal'] == "强利空":
                    signal_str = "\U0001f534 \u5f31"
                elif fund['signal'] == "利空":
                    signal_str = "\U0001f7e0 \u5f31"
                else:
                    signal_str = "\u26aa \u4e2d"
                
                report.append(f"| {fund['code']} | {fund['name']} | {change_str} | {premium_str} | {signal_str} | {fund['advice']} |")
        else:
            report.append("暂无行业/区域资金")
        report.append("")
        
        # 4. 其他基金分析
        report.append("## 4. 其他基金分析")
        report.append("")
        
        if other_funds:
            report.append("| 基金代码 | 基金名称 | 今日变幅 | 投资价值比 | 评级 | 建议 |")
            report.append("|---|---|---|---|---|---|")
            
            for fund in sorted(other_funds, key=lambda x: x['gszzl'], reverse=True):
                change_str = f"{fund['gszzl']:+.2f}%"
                premium_str = f"{fund['premium']:+.1f}%"
                
                if fund['signal'] == "强利好":
                    signal_str = "\U0001f7e2 \u5f3a"
                elif fund['signal'] == "利好":
                    signal_str = "\U0001f7e1 \u4e2d"
                elif fund['signal'] == "强利空":
                    signal_str = "\U0001f534 \u5f31"
                elif fund['signal'] == "利空":
                    signal_str = "\U0001f7e0 \u5f31"
                else:
                    signal_str = "\u26aa \u4e2d"
                
                report.append(f"| {fund['code']} | {fund['name']} | {change_str} | {premium_str} | {signal_str} | {fund['advice']} |")
        else:
            report.append("暂无其他类型基金")
        report.append("")
        
        # 5. 操作建议
        report.append("## 5. 操作建议")
        report.append("")
        
        # 买入建议
        buy_candidates = [f for f in fund_analyses if f['signal'] in ["强利好", "利好"] and f['premium'] < 2]
        if buy_candidates:
            report.append("### ✅ 建议增持")
            for fund in sorted(buy_candidates, key=lambda x: x['gszzl'], reverse=True)[:3]:
                report.append(f"- **{fund['name']}** ({fund['code']}): 今日{fund['gszzl']:+.2f}%，投资价值比{fund['premium']:+.1f}%")
        report.append("")
        
        # 减持建议
        sell_candidates = [f for f in fund_analyses if f['signal'] in ["强利空", "利空"] and f['premium'] > -1]
        if sell_candidates:
            report.append("### ❌ 建议减持")
            for fund in sorted(sell_candidates, key=lambda x: x['gszzl'])[:3]:
                report.append(f"- **{fund['name']}** ({fund['code']}): 今日{fund['gszzl']:+.2f}%，投资价值比{fund['premium']:+.1f}%")
        report.append("")
        
        # 长线布局
        long_hold = [f for f in fund_analyses if f['premium'] < 0 and f['gszzl'] > -1]
        if long_hold:
            report.append("### ⭐ 长线布局")
            for fund in long_hold[:3]:
                report.append(f"- **{fund['name']}** ({fund['code']}): 低性价比{fund['premium']:+.1f}%)，可作长期布局")
        report.append("")
        
        # 总结
        report.append("## 📈 总结")
        report.append("")
        
        good_count = sum(1 for f in fund_analyses if f['signal'] in ["强利好", "利好"])
        bad_count = sum(1 for f in fund_analyses if f['signal'] in ["强利空", "利空"])
        neutral_count = len(fund_analyses) - good_count - bad_count
        
        report.append(f"今日分析基金数：{len(fund_analyses)}")
        report.append(f"强势基金：{good_count} | 弱势基金：{bad_count} | 中性基金：{neutral_count}")
        report.append("")
        
        if good_count > bad_count:
            report.append("> 提示：当前市场以机会为主，建议积极布局，掌握长线投资节奏")
        elif bad_count > good_count:
            report.append("> 提示：今日市场风险较高，建议控制仓位，守护本金安全")
        else:
            report.append("> 提示：市场分化，建议均衡配置，务实为上")
        
        report.append("")
        report.append("---")
        report.append("*\u6295资风险警示：基金投资存在风险，过去不代表未来。请根据自己的风险承受能力独立决策*")
        
        return "\n".join(report)
    
    def save_report(self, report: str, filename: str = None):
        """保存报告"""
        if filename is None:
            filename = f"daily_report_{self.today}.md"
        
        output_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "result", filename
        )
        
        with open(output_path, 'w', encoding='utf-8') as f:
            f.write(report)
        
        print(f"✓ 报告已保存到: {output_path}")
        return output_path


if __name__ == "__main__":
    generator = DailyReportGenerator()
    report = generator.generate_report()
    print(report)
    generator.save_report(report)
