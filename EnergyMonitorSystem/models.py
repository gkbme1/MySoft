# -*- coding: utf-8 -*-
"""
软件名称：工厂综合能源监测与能效分析系统 V1.0
模块名称：数据库持久层与工厂能源基础台账初始化模块 (models.py)
版权声明：Copyright (c) 2026 李贵书 版权所有
功能描述：负责SQLite数据库连接管理、多介质表计台账建表、分时电价策略配置、
          生产车间与设备负荷模型初始化，以及历史能耗时序数据生成器。
"""

import sqlite3
import os
import random
import math
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional, Tuple

DB_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "factory_energy_v1.db")


class DatabaseManager:
    """工厂能源数据库统一访问管理器"""

    def __init__(self, db_path: str = DB_FILE):
        self.db_path = db_path
        self._init_schema()
        self._seed_initial_data()

    def get_connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    def _init_schema(self) -> None:
        """初始化系统核心数据表结构"""
        with self.get_connection() as conn:
            cursor = conn.cursor()

            # 1. 系统操作员表
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS sys_users (
                    user_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT UNIQUE NOT NULL,
                    password_hash TEXT NOT NULL,
                    real_name TEXT NOT NULL,
                    department TEXT NOT NULL,
                    role_name TEXT NOT NULL,
                    last_login TEXT,
                    status INTEGER DEFAULT 1
                );
            """)

            # 2. 能源介质与折标系数配置表
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS energy_mediums (
                    medium_code TEXT PRIMARY KEY,
                    medium_name TEXT NOT NULL,
                    unit TEXT NOT NULL,
                    coal_factor REAL NOT NULL,        -- 折标准煤系数 (kgce/单位)
                    carbon_factor REAL NOT NULL,      -- 碳排放因子 (kgCO2/单位)
                    unit_price REAL NOT NULL,         -- 基准综合单价 (元/单位)
                    warning_threshold REAL NOT NULL,  -- 单小时瞬时超限阈值
                    description TEXT
                );
            """)

            # 3. 车间与重点耗能单元表
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS factory_workshops (
                    workshop_id TEXT PRIMARY KEY,
                    workshop_name TEXT NOT NULL,
                    process_type TEXT NOT NULL,
                    area_sqm REAL NOT NULL,
                    design_capacity REAL NOT NULL,    -- 日设计产能 (吨/件)
                    target_unit_energy REAL NOT NULL, -- 目标单耗 (kgce/单位产量)
                    manager_name TEXT NOT NULL
                );
            """)

            # 4. 智能计量表计台账表
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS energy_meters (
                    meter_id TEXT PRIMARY KEY,
                    meter_name TEXT NOT NULL,
                    medium_code TEXT NOT NULL,
                    workshop_id TEXT NOT NULL,
                    install_location TEXT NOT NULL,
                    protocol_type TEXT NOT NULL,      -- Modbus-TCP / OPC-UA / DL/T645
                    ct_ratio INTEGER DEFAULT 1,
                    rated_power REAL NOT NULL,
                    online_status INTEGER DEFAULT 1,  -- 1:在线, 0:离线, 2:检修
                    last_comm_time TEXT,
                    FOREIGN KEY (medium_code) REFERENCES energy_mediums(medium_code),
                    FOREIGN KEY (workshop_id) REFERENCES factory_workshops(workshop_id)
                );
            """)

            # 5. 分时电价（尖峰平谷）策略表
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS tou_tariff_rules (
                    rule_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    period_name TEXT NOT NULL,        -- 尖峰 / 高峰 / 平段 / 低谷
                    start_hour INTEGER NOT NULL,
                    end_hour INTEGER NOT NULL,
                    price_per_kwh REAL NOT NULL,
                    color_tag TEXT NOT NULL
                );
            """)

            # 6. 能源实时与历史采集记录表
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS energy_readings (
                    reading_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    meter_id TEXT NOT NULL,
                    record_time TEXT NOT NULL,
                    instant_power REAL NOT NULL,      -- 瞬时负荷/流量
                    delta_consumption REAL NOT NULL,  -- 本周期消耗增量
                    cumulative_value REAL NOT NULL,   -- 表计累计示数
                    power_factor REAL DEFAULT 0.95,   -- 功率因数（电表适用）
                    pressure_mpa REAL DEFAULT 0.0,    -- 管网压力（气/汽适用）
                    temperature_c REAL DEFAULT 25.0,  -- 介质温度
                    FOREIGN KEY (meter_id) REFERENCES energy_meters(meter_id)
                );
            """)

            # 7. 车间日产量与能效基准记录表
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS workshop_production (
                    prod_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    workshop_id TEXT NOT NULL,
                    prod_date TEXT NOT NULL,
                    shift_name TEXT NOT NULL,
                    actual_output REAL NOT NULL,
                    qualified_output REAL NOT NULL,
                    FOREIGN KEY (workshop_id) REFERENCES factory_workshops(workshop_id)
                );
            """)

            # 8. 能耗越限与异常告警工单表
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS energy_alarms (
                    alarm_id TEXT PRIMARY KEY,
                    meter_id TEXT NOT NULL,
                    workshop_id TEXT NOT NULL,
                    alarm_type TEXT NOT NULL,         -- 负荷越限 / 功率因数偏低 / 管网压降异常 / 通讯中断
                    severity TEXT NOT NULL,           -- 严重 / 警告 / 提示
                    trigger_value REAL NOT NULL,
                    limit_value REAL NOT NULL,
                    trigger_time TEXT NOT NULL,
                    ack_status INTEGER DEFAULT 0,     -- 0:未处理, 1:已确认, 2:已闭环
                    handler_remark TEXT DEFAULT ''
                );
            """)

            # 9. 节能技改项目与效益评估表
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS saving_projects (
                    project_id TEXT PRIMARY KEY,
                    project_name TEXT NOT NULL,
                    workshop_id TEXT NOT NULL,
                    medium_code TEXT NOT NULL,
                    invest_amount REAL NOT NULL,      -- 投资金额 (万元)
                    est_annual_save_tce REAL NOT NULL,-- 预计年节能量 (tce)
                    est_annual_save_rmb REAL NOT NULL,-- 预计年节约费用 (万元)
                    start_date TEXT NOT NULL,
                    project_status TEXT NOT NULL
                );
            """)

            cursor.execute("CREATE INDEX IF NOT EXISTS idx_readings_time ON energy_readings(record_time);")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_readings_meter ON energy_readings(meter_id);")
            conn.commit()

    def _seed_initial_data(self) -> None:
        """若数据库为空，写入贴近真实工业现场的初始基础台账与7天历史曲线"""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*) FROM energy_mediums;")
            if cursor.fetchone()[0] > 0:
                return

            # 初始化用户
            users = [
                ("admin", "admin123", "张工（能源主管）", "动力能源部", "系统管理员", datetime.now().strftime("%Y-%m-%d %H:%M:%S"), 1),
                ("operator", "123456", "李明（集控值班员）", "能源集控中心", "运行操作员", datetime.now().strftime("%Y-%m-%d %H:%M:%S"), 1),
            ]
            cursor.executemany("""
                INSERT INTO sys_users (username, password_hash, real_name, department, role_name, last_login, status)
                VALUES (?, ?, ?, ?, ?, ?, ?);
            """, users)

            # 初始化能源介质及国家标准折标煤系数 (GB/T 2589)
            mediums = [
                ("ELEC", "工业电力", "kWh", 0.1229, 0.5703, 0.78, 1200.0, "10kV高压进线及车间低压配电回路"),
                ("WATER", "工业软化水", "m³", 0.0857, 0.1680, 4.65, 85.0, "循环冷却水补水及工艺纯水制备管网"),
                ("GAS", "管道天然气", "Nm³", 1.2143, 2.1622, 3.45, 450.0, "热处理退火炉及燃气锅炉主供气管线"),
                ("STEAM", "饱和蒸汽(0.8MPa)", "t", 91.430, 178.50, 215.0, 12.0, "厂区集中供热管网及烘干固化产线用汽"),
                ("AIR", "压缩空气", "Nm³", 0.0400, 0.0780, 0.16, 3800.0, "空压站集中供气母管及气动执行机构"),
            ]
            cursor.executemany("""
                INSERT INTO energy_mediums VALUES (?, ?, ?, ?, ?, ?, ?, ?);
            """, mediums)

            # 初始化车间单元
            workshops = [
                ("WS-01", "一车间（冲压与机加工）", "离散冷加工", 6800.0, 120.0, 18.5, "王建国"),
                ("WS-02", "二车间（热处理与表面涂装）", "连续热工工艺", 5200.0, 85.0, 46.2, "陈志强"),
                ("WS-03", "三车间（精密装配与测试）", "恒温洁净装配", 4500.0, 150.0, 11.8, "刘晓燕"),
                ("WS-04", "公辅动力站（空压/制冷/锅炉）", "能源转换与供应", 2400.0, 500.0, 6.4, "赵海峰"),
            ]
            cursor.executemany("""
                INSERT INTO factory_workshops VALUES (?, ?, ?, ?, ?, ?, ?);
            """, workshops)

            # 初始化分时电价规则 (24小时完整覆盖)
            tou_rules = [
                ("低谷时段", 0, 7, 0.3420, "#10b981"),
                ("平段时段", 7, 9, 0.6850, "#3b82f6"),
                ("高峰时段", 9, 12, 1.0840, "#f59e0b"),
                ("平段时段", 12, 14, 0.6850, "#3b82f6"),
                ("尖峰时段", 14, 17, 1.3260, "#ef4444"),
                ("高峰时段", 17, 21, 1.0840, "#f59e0b"),
                ("平段时段", 21, 23, 0.6850, "#3b82f6"),
                ("低谷时段", 23, 24, 0.3420, "#10b981"),
            ]
            cursor.executemany("""
                INSERT INTO tou_tariff_rules (period_name, start_hour, end_hour, price_per_kwh, color_tag)
                VALUES (?, ?, ?, ?, ?);
            """, tou_rules)

            # 初始化智能表计台账
            now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            meters = [
                ("MTR-E01", "1#总变进线多功能电表", "ELEC", "WS-01", "一车间配电室AA1柜", "Modbus-TCP", 120, 850.0, 1, now_str),
                ("MTR-E02", "2#热处理炉群动力电表", "ELEC", "WS-02", "二车间低压配电柜B04", "Modbus-TCP", 160, 1100.0, 1, now_str),
                ("MTR-E03", "3#恒温空调及装配线电表", "ELEC", "WS-03", "三车间强电井C02", "DL/T645", 80, 420.0, 1, now_str),
                ("MTR-E04", "空压机站离心机主电表", "ELEC", "WS-04", "动力站高压配电室D01", "OPC-UA", 200, 960.0, 1, now_str),
                ("MTR-G01", "连续渗碳退火炉燃气流量计", "GAS", "WS-02", "二车间燃气调压撬出口", "Modbus-TCP", 1, 320.0, 1, now_str),
                ("MTR-G02", "蒸汽锅炉房天然气总表", "GAS", "WS-04", "动力站锅炉房主管道", "Modbus-TCP", 1, 410.0, 1, now_str),
                ("MTR-S01", "涂装烘干线饱和蒸汽流量计", "STEAM", "WS-02", "二车间分汽缸2#支路", "OPC-UA", 1, 8.5, 1, now_str),
                ("MTR-W01", "全厂工业循环水总电磁流量计", "WATER", "WS-04", "水泵房出水总管DN200", "Modbus-TCP", 1, 65.0, 1, now_str),
                ("MTR-A01", "一车间冲压气动母管流量计", "AIR", "WS-01", "一车间主廊道气源入口", "Modbus-TCP", 1, 2400.0, 1, now_str),
                ("MTR-A02", "三车间精密装配气源流量计", "AIR", "WS-03", "三车间净化区入口", "Modbus-TCP", 1, 1150.0, 2, now_str),
            ]
            cursor.executemany("""
                INSERT INTO energy_meters VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """, meters)

            # 生成过去7天（168小时）的仿真逐时能耗曲线与日产量数据
            base_time = datetime.now().replace(minute=0, second=0, microsecond=0) - timedelta(hours=167)
            random.seed(2026)

            reading_rows = []
            for m in meters:
                meter_id, _, med_code, _, _, _, _, rated_power, _, _ = m
                cumulative = random.uniform(15000.0, 85000.0)
                for h_idx in range(168):
                    ts = base_time + timedelta(hours=h_idx)
                    hour = ts.hour
                    # 模拟日间生产高峰与夜间低谷曲线
                    if 8 <= hour <= 11 or 14 <= hour <= 17:
                        load_factor = random.uniform(0.72, 0.96)
                    elif 18 <= hour <= 22:
                        load_factor = random.uniform(0.55, 0.78)
                    else:
                        load_factor = random.uniform(0.22, 0.42)

                    # 加入轻微周期波动
                    wave = 1.0 + 0.08 * math.sin(h_idx / 6.0)
                    delta = round(rated_power * load_factor * wave, 2)
                    instant = round(delta * random.uniform(0.95, 1.05), 2)
                    cumulative = round(cumulative + delta, 2)

                    pf = round(random.uniform(0.91, 0.98), 3) if med_code == "ELEC" else 1.0
                    press = round(random.uniform(0.68, 0.82), 2) if med_code in ("STEAM", "AIR", "GAS") else 0.35
                    temp = round(random.uniform(165.0, 178.0), 1) if med_code == "STEAM" else round(random.uniform(21.0, 32.0), 1)

                    reading_rows.append((
                        meter_id, ts.strftime("%Y-%m-%d %H:%M:%S"),
                        instant, delta, cumulative, pf, press, temp
                    ))

            cursor.executemany("""
                INSERT INTO energy_readings (
                    meter_id, record_time, instant_power, delta_consumption,
                    cumulative_value, power_factor, pressure_mpa, temperature_c
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?);
            """, reading_rows)

            # 生成过去7天车间产量数据
            prod_rows = []
            for d_idx in range(7):
                day_str = (datetime.now() - timedelta(days=6 - d_idx)).strftime("%Y-%m-%d")
                for ws in workshops:
                    ws_id, _, _, _, cap, _, _ = ws
                    actual = round(cap * random.uniform(0.84, 1.06), 1)
                    qual = round(actual * random.uniform(0.975, 0.996), 1)
                    prod_rows.append((ws_id, day_str, "白班+夜班汇总", actual, qual))

            cursor.executemany("""
                INSERT INTO workshop_production (workshop_id, prod_date, shift_name, actual_output, qualified_output)
                VALUES (?, ?, ?, ?, ?);
            """, prod_rows)

            # 初始化典型告警工单
            alarms = [
                ("ALM-202611-001", "MTR-E02", "WS-02", "负荷越限", "严重", 1168.4, 1100.0,
                 (datetime.now() - timedelta(hours=3)).strftime("%Y-%m-%d %H:%M:%S"), 0, ""),
                ("ALM-202611-002", "MTR-E01", "WS-01", "功率因数偏低", "警告", 0.872, 0.900,
                 (datetime.now() - timedelta(hours=9)).strftime("%Y-%m-%d %H:%M:%S"), 1, "已投切电容补偿柜，恢复至0.94"),
                ("ALM-202611-003", "MTR-A02", "WS-03", "通讯中断", "提示", 0.0, 1.0,
                 (datetime.now() - timedelta(hours=18)).strftime("%Y-%m-%d %H:%M:%S"), 2, "网关串口松动已重新紧固并校验"),
            ]
            cursor.executemany("""
                INSERT INTO energy_alarms VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """, alarms)

            # 初始化节能技改项目
            projects = [
                ("PRJ-2026-01", "空压站离心机余热回收改造", "WS-04", "ELEC", 48.5, 142.6, 26.8, "2026-03-15", "运行验收中"),
                ("PRJ-2026-02", "二车间渗碳炉蓄热式燃烧器升级", "WS-02", "GAS", 76.0, 215.4, 41.2, "2026-05-10", "稳定运行"),
                ("PRJ-2026-03", "全厂循环水泵变频智能群控系统", "WS-04", "ELEC", 32.0, 89.5, 17.4, "2026-08-01", "实施调试"),
            ]
            cursor.executemany("""
                INSERT INTO saving_projects VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
            """, projects)

            conn.commit()