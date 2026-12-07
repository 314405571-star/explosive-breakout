#中枢2.0.txt
import baostock as bs
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import time
import warnings
import os
from typing import List, Dict, Optional
import traceback
from tqdm import tqdm
import logging
import socket
from func_timeout import func_timeout, FunctionTimedOut

warnings.filterwarnings('ignore')

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('wb_selector.log', encoding='utf-8'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)


class WBSelector:
    """
    基于“十字星+放量+上涨趋势”的选股策略
    """

    def __init__(self,
                 volume_window=10,          # 成交量比较窗口（前N日）
                 trend_window=5,            # 均线斜率计算窗口（交易日）  ← 改为5
                 trend_rise=0.03,           # 均线最小涨幅（3%）       ← 改为0.03
                 fetch_days=200,
                 checkpoint_file='wb_checkpoint.csv',
                 stock_timeout=10,
                 use_cache=True):
        self.max_retries = 3
        self.request_delay = 0.3
        self.is_logged_in = False

        self.volume_window = volume_window
        self.trend_window = trend_window
        self.trend_rise = trend_rise
        self.fetch_days = fetch_days
        self.checkpoint_file = checkpoint_file
        self.stock_timeout = stock_timeout
        self.use_cache = use_cache
        self._name_cache = {}

    # -------------------- 登录/登出 --------------------
    def login(self) -> bool:
        for attempt in range(self.max_retries):
            try:
                time.sleep(self.request_delay)
                lg = bs.login()
                if lg.error_code == '0':
                    self.is_logged_in = True
                    logger.info("✅ 登录成功")
                    try:
                        today = datetime.now().strftime('%Y-%m-%d')
                        rs = bs.query_trade_dates(start_date=today, end_date=today)
                        if rs.error_code == '0':
                            logger.info("🔥 连接预热成功")
                        else:
                            logger.warning(f"连接预热返回错误: {rs.error_msg}")
                    except Exception as warm_e:
                        logger.warning(f"连接预热失败（不影响登录）: {warm_e}")
                    return True
                logger.warning(f"登录失败: {lg.error_msg}，重试 {attempt+1}/{self.max_retries}")
            except Exception as e:
                logger.error(f"登录异常: {e}")
            time.sleep(2 ** attempt)
        return False

    def logout(self):
        if self.is_logged_in:
            try:
                bs.logout()
                self.is_logged_in = False
                logger.info("✅ 已登出")
            except Exception:
                pass

    # -------------------- 数据获取 --------------------
    def get_daily_data(self, code: str, end_date: str, days: int = None) -> Optional[pd.DataFrame]:
        days = days or self.fetch_days
        start_date = (datetime.strptime(end_date, '%Y-%m-%d') - timedelta(days=days*2)).strftime('%Y-%m-%d')
        fields = "date,code,open,high,low,close,volume,amount,turn"

        max_reconnects = 2
        reconnect_count = 0

        for attempt in range(self.max_retries):
            try:
                delay = self.request_delay + (2 ** attempt) + np.random.uniform(0, 1)
                time.sleep(delay)

                rs = bs.query_history_k_data_plus(
                    code, fields,
                    start_date=start_date, end_date=end_date,
                    frequency="d", adjustflag="3"
                )

                if rs.error_code != '0':
                    error_msg = rs.error_msg.lower() if rs.error_msg else ''
                    if any(kw in error_msg for kw in ['login', 'session', 'expired', '未登录', '令牌']):
                        if reconnect_count < max_reconnects:
                            logger.warning(f"[{code}] 登录过期，尝试重新登录（{reconnect_count+1}/{max_reconnects}）")
                            self.logout()
                            if self.login():
                                reconnect_count += 1
                                continue
                            else:
                                logger.error("重新登录失败，放弃重试")
                                return None
                    if rs.error_code.startswith('10001'):
                        return None
                    logger.warning(f"[{code}] 数据获取错误: {rs.error_msg}，尝试 {attempt+1}/{self.max_retries}")
                    continue

                data_list = []
                while (rs.error_code == '0') & rs.next():
                    data_list.append(rs.get_row_data())
                if not data_list:
                    return None

                df = pd.DataFrame(data_list, columns=fields.split(','))
                numeric_cols = ['open', 'high', 'low', 'close', 'volume', 'amount', 'turn']
                for col in numeric_cols:
                    df[col] = pd.to_numeric(df[col], errors='coerce')
                df['date'] = pd.to_datetime(df['date'])
                df = df.dropna(subset=['date', 'close'])
                df = df.sort_values('date').reset_index(drop=True)
                if len(df) > days:
                    df = df.tail(days).reset_index(drop=True)
                return df

            except (socket.timeout, ConnectionResetError, OSError) as e:
                logger.warning(f"[{code}] 网络异常 ({type(e).__name__})，重试 {attempt+1}/{self.max_retries}: {e}")
                if reconnect_count < max_reconnects and attempt == self.max_retries - 1:
                    logger.info("网络持续异常，尝试重新登录...")
                    self.logout()
                    if self.login():
                        reconnect_count += 1
                        continue
                if attempt == self.max_retries - 1:
                    return None
            except Exception as e:
                logger.error(f"[{code}] 其他异常，不再重试: {e}")
                return None
        return None

    def get_stock_name(self, code: str) -> str:
        if code in self._name_cache:
            return self._name_cache[code]
        name = "未知"
        for attempt in range(self.max_retries):
            try:
                rs = bs.query_stock_basic(code=code)
                if rs.error_code == '0' and rs.next():
                    name = rs.get_row_data()[1]
                    break
            except Exception:
                if attempt < self.max_retries - 1:
                    time.sleep(0.5)
                    continue
        self._name_cache[code] = name
        return name

    # -------------------- 核心判断（新策略） --------------------
    def check_stock(self, df: pd.DataFrame, start_date: str, end_date: str,
                    name: str = '') -> Dict:
        """
        检查单只股票在 end_date 是否满足：
        1. 十字星（影线 > 2*实体）
        2. 成交量 > 前 volume_window 日最大值
        3. 20日均线在最近 trend_window 个交易日涨幅 > trend_rise
        """
        if df is None or len(df) < 60:
            return {'selected': False, 'reason': '数据不足', 'info': {}}

        end_date_dt = pd.Timestamp(end_date)
        if end_date_dt not in df['date'].values:
            return {'selected': False, 'reason': '分析日期不在数据中', 'info': {}}
        end_idx = df[df['date'] == end_date_dt].index[0]

        if end_idx < self.volume_window + self.trend_window:
            return {'selected': False, 'reason': '数据长度不足', 'info': {}}

        row = df.iloc[end_idx]
        open_price = row['open']
        high = row['high']
        low = row['low']
        close = row['close']
        volume = row['volume']

        # 条件1：十字星（长影线）
        entity = abs(close - open_price)
        upper_shadow = high - max(open_price, close)
        lower_shadow = min(open_price, close) - low
        if entity == 0:
            return {'selected': False, 'reason': '实体为0', 'info': {}}
        if not (upper_shadow > 2 * entity or lower_shadow > 2 * entity):
            return {'selected': False, 'reason': '影线不够长（需 > 2倍实体）', 'info': {}}

        # 条件2：成交量巨大
        prev_volumes = df['volume'].iloc[max(0, end_idx - self.volume_window):end_idx]
        if len(prev_volumes) < self.volume_window:
            return {'selected': False, 'reason': '前成交量数据不足', 'info': {}}
        max_prev_volume = prev_volumes.max()
        if volume <= max_prev_volume:
            return {'selected': False, 'reason': f'成交量未超过前{self.volume_window}日最大值', 'info': {}}

        # 条件3：上涨趋势（20日均线最近 trend_window 日涨幅 > trend_rise）
        sma20 = df['close'].rolling(20).mean()
        if end_idx < self.trend_window:
            return {'selected': False, 'reason': '趋势数据不足', 'info': {}}
        start_trend = end_idx - self.trend_window
        sma_start = sma20.iloc[start_trend]
        sma_end = sma20.iloc[end_idx]
        if pd.isna(sma_start) or pd.isna(sma_end) or sma_start == 0:
            return {'selected': False, 'reason': '均线数据无效', 'info': {}}
        trend_rise = (sma_end - sma_start) / sma_start
        if trend_rise < self.trend_rise:
            return {'selected': False, 'reason': f'均线涨幅 {trend_rise*100:.1f}% 小于阈值 {self.trend_rise*100:.1f}%', 'info': {}}

        info = {
            'open': open_price,
            'high': high,
            'low': low,
            'close': close,
            'volume': volume,
            'entity': entity,
            'upper_shadow': upper_shadow,
            'lower_shadow': lower_shadow,
            'max_prev_volume': max_prev_volume,
            'volume_ratio': volume / max_prev_volume if max_prev_volume > 0 else np.nan,
            'sma20_start': sma_start,
            'sma20_end': sma_end,
            'trend_rise': trend_rise,
        }
        return {'selected': True, 'reason': '', 'info': info}

    # -------------------- 单只股票完整处理 --------------------
    def _process_one_stock(self, code: str, start_date: str, end_date: str) -> Optional[Dict]:
        df = self.get_daily_data(code, end_date)
        if df is None:
            return None
        name = self.get_stock_name(code)
        res = self.check_stock(df, start_date, end_date, name)
        if not res['selected']:
            return None
        info = res['info']
        output = {
            '股票代码': code,
            '股票名称': name,
            '分析日期': end_date,
            '收盘价': round(info['close'], 2),
            '成交量': info['volume'],
            '实体长度': round(info['entity'], 2),
            '上影线': round(info['upper_shadow'], 2),
            '下影线': round(info['lower_shadow'], 2),
            '前10日最大成交量': info['max_prev_volume'],
            '成交量倍数': round(info['volume_ratio'], 2),
            f'20日均线{self.trend_window}日涨幅': f"{info['trend_rise']*100:.1f}%",
            '满足条件': '十字星;放量;上涨趋势'
        }
        return output

    def _fetch_and_check_single(self, code: str, start_date: str, end_date: str) -> Dict:
        df = self.get_daily_data(code, end_date)
        if df is None:
            return {'df': None, 'name': '', 'res': None}
        name = self.get_stock_name(code)
        res = self.check_stock(df, start_date, end_date, name)
        return {'df': df, 'name': name, 'res': res}

    def analyze_single_stock(self, code: str, end_date: str = None, start_date: str = None) -> Optional[Dict]:
        if end_date is None:
            end_date = datetime.now().strftime('%Y-%m-%d')
        if start_date is None:
            start_date = (datetime.strptime(end_date, '%Y-%m-%d')
                          - timedelta(days=90)).strftime('%Y-%m-%d')

        code = code.strip()
        if not code.startswith(('sh.', 'sz.', 'bj.')):
            if code.startswith('6'):
                code = 'sh.' + code
            elif code.startswith(('0', '3')):
                code = 'sz.' + code
            elif code.startswith(('8', '4')):
                code = 'bj.' + code
            else:
                code = 'sh.' + code

        if not self.login():
            logger.error("登录失败，无法进行单只分析")
            return None

        try:
            print("\n" + "=" * 80)
            print("单只股票 十字星+放量+上涨趋势 分析")
            print("=" * 80)
            print(f"股票代码: {code}")
            print(f"分析日期: {end_date}")

            try:
                result = func_timeout(
                    self.stock_timeout,
                    self._fetch_and_check_single,
                    args=(code, start_date, end_date)
                )
            except FunctionTimedOut:
                print(f"❌ 分析超时（超过 {self.stock_timeout} 秒），已跳过")
                return None
            except Exception as e:
                logger.error(f"单只分析异常: {traceback.format_exc()}")
                return None

            df = result.get('df')
            name = result.get('name', '未知')
            res = result.get('res')

            if df is None or res is None:
                print(f"❌ {code} 未获取到数据或分析失败")
                return None

            if not res['selected']:
                print(f"❌ 不满足条件，原因: {res['reason']}")
                return None

            info = res['info']
            print(f"股票名称: {name}")
            print("✅ 满足所有条件")
            print("-" * 80)
            print(f"收盘价: {info['close']:.2f}")
            print(f"成交量: {info['volume']}")
            print(f"实体长度: {info['entity']:.2f}")
            print(f"上影线: {info['upper_shadow']:.2f}")
            print(f"下影线: {info['lower_shadow']:.2f}")
            print(f"前10日最大成交量: {info['max_prev_volume']}")
            print(f"成交量倍数: {info['volume_ratio']:.2f}")
            print(f"20日均线最近{self.trend_window}日涨幅: {info['trend_rise']*100:.1f}%")
            print("=" * 80)

            output = {
                '股票代码': code,
                '股票名称': name,
                '分析日期': end_date,
                '收盘价': round(info['close'], 2),
                '成交量': info['volume'],
                '实体长度': round(info['entity'], 2),
                '上影线': round(info['upper_shadow'], 2),
                '下影线': round(info['lower_shadow'], 2),
                '前10日最大成交量': info['max_prev_volume'],
                '成交量倍数': round(info['volume_ratio'], 2),
                f'20日均线{self.trend_window}日涨幅': f"{info['trend_rise']*100:.1f}%",
                '满足条件': '十字星;放量;上涨趋势'
            }
            return output

        except Exception as e:
            logger.error(f"单只分析流程异常: {traceback.format_exc()}")
            return None
        finally:
            self.logout()

    # -------------------- 缓存管理 --------------------
    def _load_processed_codes(self) -> set:
        processed_file = 'wb_processed_codes.csv'
        if not os.path.exists(processed_file):
            return set()
        try:
            df = pd.read_csv(processed_file, dtype=str)
            if 'code' in df.columns:
                return set(df['code'].tolist())
        except Exception as e:
            logger.warning(f"读取已处理列表失败: {e}")
        return set()

    def _save_processed_code(self, code: str):
        processed_file = 'wb_processed_codes.csv'
        try:
            with open(processed_file, 'a', encoding='utf-8') as f:
                f.write(f"{code}\n")
        except Exception as e:
            logger.error(f"保存已处理代码 {code} 失败: {e}")

    # -------------------- 批量分析 --------------------
    def batch_analyze(self, stock_codes: List[str], start_date: str, end_date: str) -> List[Dict]:
        results = []
        if self.use_cache:
            processed_codes = self._load_processed_codes()
            if os.path.exists(self.checkpoint_file):
                try:
                    df_check = pd.read_csv(self.checkpoint_file, encoding='utf-8-sig')
                    if not df_check.empty and '股票代码' in df_check.columns:
                        processed_codes.update(df_check['股票代码'].tolist())
                        results = df_check.to_dict('records')
                        logger.info(f"📂 从旧检查点恢复结果: {len(results)} 只")
                except Exception as e:
                    logger.warning(f"检查点文件读取异常: {e}")
            if processed_codes:
                logger.info(f"📂 已处理代码数: {len(processed_codes)}")
        else:
            processed_codes = set()
            for f in ['wb_processed_codes.csv', self.checkpoint_file]:
                if os.path.exists(f):
                    os.remove(f)
            logger.info("🔄 不使用缓存，将重新开始分析")

        remaining_codes = [c for c in stock_codes if c not in processed_codes]
        logger.info(f"开始批量分析：共 {len(stock_codes)} 只，已处理 {len(processed_codes)} 只，剩余 {len(remaining_codes)} 只")

        with tqdm(total=len(remaining_codes), desc="分析进度", initial=0) as pbar:
            for idx, code in enumerate(remaining_codes, 1):
                try:
                    output = func_timeout(
                        self.stock_timeout,
                        self._process_one_stock,
                        args=(code, start_date, end_date)
                    )
                    if output is not None:
                        results.append(output)
                        logger.info(f"✅ {code} 满足条件")
                except FunctionTimedOut:
                    logger.warning(f"[{code}] 整体处理超时（{self.stock_timeout}秒），自动跳过")
                except Exception as e:
                    logger.error(f"[{code}] 处理失败: {e}")
                finally:
                    self._save_processed_code(code)
                    processed_codes.add(code)

                pbar.update(1)
                if idx % 20 == 0 or idx == len(remaining_codes):
                    try:
                        if results:
                            pd.DataFrame(results).to_csv(
                                self.checkpoint_file, index=False, encoding='utf-8-sig')
                            logger.info(f"💾 进度已保存: {len(results)} 只有效股票")
                    except Exception as e:
                        logger.error(f"保存检查点失败: {e}")

        if results:
            df_results = pd.DataFrame(results).drop_duplicates(subset=['股票代码'])
            df_results.to_csv(self.checkpoint_file, index=False, encoding='utf-8-sig')
            logger.info(f"✅ 最终检查点已更新，共 {len(df_results)} 只股票")
        else:
            logger.info("🎯 未筛选到满足条件的股票")

        return results

    # -------------------- 保存结果 --------------------
    def save_results(self, results: List[Dict], output_dir: str, timestamp: str):
        if not results:
            logger.info("无满足条件的股票，跳过保存")
            return
        df = pd.DataFrame(results).drop_duplicates(subset=['股票代码'])
        os.makedirs(output_dir, exist_ok=True)
        csv_path = os.path.join(output_dir, f'十字星放量选股_{timestamp}.csv')
        df.to_csv(csv_path, index=False, encoding='utf-8-sig')
        logger.info(f"✅ 最终结果已保存: {csv_path}")

        print("\n满足条件的股票列表（前10）:")
        display_cols = ['股票代码', '股票名称', '收盘价', '成交量', '实体长度',
                        '上影线', '下影线', '成交量倍数', f'20日均线{self.trend_window}日涨幅', '满足条件']
        available = [col for col in display_cols if col in df.columns]
        print(df[available].head(10).to_string(index=False))

    # -------------------- 主运行函数 --------------------
    def run(self, csv_path: str, end_date: str = None, start_date: str = None,
            code_column: str = 'code', output_dir: str = 'output'):
        if end_date is None:
            end_date = datetime.now().strftime('%Y-%m-%d')
        if start_date is None:
            start_date = (datetime.strptime(end_date, '%Y-%m-%d')
                          - timedelta(days=90)).strftime('%Y-%m-%d')

        print("=" * 80)
        print("十字星 + 放量 + 上涨趋势 选股策略")
        print("=" * 80)
        print(f"输入文件: {csv_path}")
        print(f"分析日期: {end_date}")
        print(f"检查点文件: {self.checkpoint_file}")
        print(f"单只股票整体超时: {self.stock_timeout}秒")
        print(f"使用缓存: {'是' if self.use_cache else '否（将重新开始）'}")
        print("选股条件:")
        print(f"  1. 当日K线为近似十字星（上影线或下影线 > 2倍实体）")
        print(f"  2. 当日成交量 > 前 {self.volume_window} 个交易日最大成交量")
        print(f"  3. 20日均线在最近 {self.trend_window} 个交易日内涨幅 > {self.trend_rise*100:.1f}%（上涨趋势）")
        print("=" * 80)

        if not self.login():
            logger.error("登录失败，程序退出")
            return

        try:
            df_codes = pd.read_csv(csv_path, encoding='utf-8')
            if code_column not in df_codes.columns:
                code_column = df_codes.columns[0]
                print(f"使用第一列作为股票代码列: {code_column}")
            codes_raw = df_codes[code_column].astype(str).tolist()
            stock_codes = []
            for c in codes_raw:
                c = c.strip()
                if not c.startswith(('sh.', 'sz.', 'bj.')):
                    if c.startswith('6'):
                        c = 'sh.' + c
                    elif c.startswith(('0', '3')):
                        c = 'sz.' + c
                    elif c.startswith(('8', '4')):
                        c = 'bj.' + c
                    else:
                        c = 'sh.' + c
                stock_codes.append(c)

            results = self.batch_analyze(stock_codes, start_date, end_date)

            if results:
                timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
                self.save_results(results, output_dir, timestamp)
            else:
                logger.info("没有股票满足选股条件")

        except Exception as e:
            logger.error(f"运行异常: {traceback.format_exc()}")
        finally:
            self.logout()


# -------------------- 辅助函数 --------------------
def create_sample_csv():
    sample = {
        'code': ['603466', '600000', '000001', '300750', '002594'],
        'name': ['风语筑', '浦发银行', '平安银行', '宁德时代', '比亚迪']
    }
    df = pd.DataFrame(sample)
    df.to_csv('stock_list.csv', index=False, encoding='utf-8-sig')
    print("✅ 示例CSV已创建: stock_list.csv")


def main():
    print("=" * 80)
    print("十字星 + 放量 + 上涨趋势 选股筛选系统")
    print("=" * 80)
    print("1. 运行批量分析")
    print("2. 创建示例CSV")
    print("3. 分析单只股票")
    print("4. 退出")
    choice = input("请选择 (1-4): ").strip()

    if choice == '1':
        csv_path = input("请输入CSV文件路径: ").strip()
        if not os.path.exists(csv_path):
            print("❌ 文件不存在")
            return
        end_date = input("请输入分析日期 (YYYY-MM-DD，回车使用今天): ").strip() or None
        start_date = input("请输入起始日期（仅作参考，回车自动忽略）: ").strip() or None
        code_column = input("请输入股票代码列名 (默认code): ").strip() or 'code'
        use_cache_input = input("是否使用已有缓存继续？ (y/n，默认y): ").strip().lower()
        use_cache = use_cache_input != 'n'

        selector = WBSelector(stock_timeout=10, use_cache=use_cache)
        selector.run(csv_path, end_date, start_date, code_column)

    elif choice == '2':
        create_sample_csv()

    elif choice == '3':
        code = input("请输入股票代码（如 603466 或 sh.603466）: ").strip()
        end_date = input("请输入分析日期 (YYYY-MM-DD，回车使用今天): ").strip() or None
        start_date = input("请输入起始日期（仅作参考，回车忽略）: ").strip() or None

        selector = WBSelector(stock_timeout=10)
        selector.analyze_single_stock(code, end_date, start_date)

    elif choice == '4':
        print("再见！")
    else:
        print("无效选择")


if __name__ == "__main__":
    main()