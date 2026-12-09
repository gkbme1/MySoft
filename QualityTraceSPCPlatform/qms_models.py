# -*- coding: utf-8 -*-
"""
软件名称：生产全流程质量追溯与SPC分析平台 V1.0
模块名称：质量数据库持久层与全流程追溯数据初始化模块 (qms_models.py)
版权声明：Copyright (c) 2026 李贵书 版权所有
功能描述：负责SQLite质量数据库建表、IQC/IPQC/OQC检验标准定义、生产批次正反向
          物料谱系建立、不合格品评审处置台账及SPC过程能力分析历史样本生成。
"""

import os
import sqlite3
import random
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "quality_spc_v1.db")


class QualityDatabase:
    """生产质量与SPC分析平台数据库管理器"""

    def __init__(self, db_file: str = DB_PATH):
        self.db_file = db_file
        self._create_tables()
        self._seed_demo_data()

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_file)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    def _create_tables(self) -> None:
        with self.connect() as conn:
            cur = conn.cursor()

            # 1. 质检员与系统用户表
            cur.execute("""
                CREATE TABLE IF NOT EXISTS qms_users (
                    user_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT UNIQUE NOT NULL,
                    password TEXT NOT NULL,
                    full_name TEXT NOT NULL,
                    role_title TEXT NOT NULL,
                    cert_no TEXT NOT NULL
                );
            """)

            # 2. 检验标准与关键质量特性 (CTQ) 定义表
            cur.execute("""
                CREATE TABLE IF NOT EXISTS inspection_standards (
                    std_id TEXT PRIMARY KEY,
                    part_code TEXT NOT NULL,
                    part_name TEXT NOT NULL,
                    inspect_stage TEXT NOT NULL,       -- IQC来料 / IPQC过程 / OQC出货
                    ctq_item TEXT NOT NULL,            -- 关键质量特性名称
                    nominal_val REAL NOT NULL,         -- 规格中心值 (Target)
                    usl REAL NOT NULL,                 -- 规格上限 (USL)
                    lsl REAL NOT NULL,                 -- 规格下限 (LSL)
                    unit TEXT NOT NULL,
                    subgroup_size INTEGER DEFAULT 5,   -- SPC子组样本容量 (n=5)
                    gauge_tool TEXT NOT NULL           -- 测量仪器
                );
            """)

            # 3. 生产批次与全流程正反向追溯主表
            cur.execute("""
                CREATE TABLE IF NOT EXISTS production_batches (
                    batch_no TEXT PRIMARY KEY,
                    work_order_no TEXT NOT NULL,
                    part_code TEXT NOT NULL,
                    part_name TEXT NOT NULL,
                    raw_material_lot TEXT NOT NULL,    -- 原材料炉批号
                    supplier_name TEXT NOT NULL,
                    line_code TEXT NOT NULL,
                    operator_name TEXT NOT NULL,
                    batch_qty INTEGER NOT NULL,
                    defect_qty INTEGER DEFAULT 0,
                    quality_status TEXT NOT NULL,      -- 合格放行 / 隔离评审 / 让步接收 / 报废返工
                    create_time TEXT NOT NULL
                );
            """)

            # 4. 质量检验实绩记录表 (IQC/IPQC/OQC)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS inspection_records (
                    record_id TEXT PRIMARY KEY,
                    batch_no TEXT NOT NULL,
                    std_id TEXT NOT NULL,
                    inspect_stage TEXT NOT NULL,
                    sample_count INTEGER NOT NULL,
                    pass_count INTEGER NOT NULL,
                    fail_count INTEGER NOT NULL,
                    measured_avg REAL NOT NULL,
                    result_flag TEXT NOT NULL,         -- PASS / FAIL
                    inspector_name TEXT NOT NULL,
                    inspect_time TEXT NOT NULL,
                    remark TEXT DEFAULT '',
                    FOREIGN KEY (batch_no) REFERENCES production_batches(batch_no),
                    FOREIGN KEY (std_id) REFERENCES inspection_standards(std_id)
                );
            """)

            # 5. SPC 过程控制子组采样明细表
            cur.execute("""
                CREATE TABLE IF NOT EXISTS spc_subgroups (
                    subgroup_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    std_id TEXT NOT NULL,
                    batch_no TEXT NOT NULL,
                    subgroup_index INTEGER NOT NULL,
                    sample_time TEXT NOT NULL,
                    x1 REAL NOT NULL,
                    x2 REAL NOT NULL,
                    x3 REAL NOT NULL,
                    x4 REAL NOT NULL,
                    x5 REAL NOT NULL,
                    x_bar REAL NOT NULL,
                    r_range REAL NOT NULL,
                    FOREIGN KEY (std_id) REFERENCES inspection_standards(std_id)
                );
            """)

            # 6. 不合格品评审与纠正预防措施 (NC/CAPA) 表
            cur.execute("""
                CREATE TABLE IF NOT EXISTS nonconformance_orders (
                    nc_id TEXT PRIMARY KEY,
                    batch_no TEXT NOT NULL,
                    part_name TEXT NOT NULL,
                    defect_mode TEXT NOT NULL,
                    defect_qty INTEGER NOT NULL,
                    root_cause TEXT NOT NULL,
                    disposition TEXT NOT NULL,         -- 待评审 / 返工重检 / 特采让步 / 退货报废
                    capa_action TEXT DEFAULT '',
                    status TEXT NOT NULL,              -- 处理中 / 已关闭
                    report_time TEXT NOT NULL,
                    FOREIGN KEY (batch_no) REFERENCES production_batches(batch_no)
                );
            """)
            conn.commit()

    def _seed_demo_data(self) -> None:
        with self.connect() as conn:
            cur = conn.cursor()
            cur.execute("SELECT COUNT(*) FROM inspection_standards;")
            if cur.fetchone()[0] > 0:
                return

            # 1. 初始化质检人员
            users = [
                ("qms_admin", "123456", "周工（质量经理）", "质量保证部主管", "QMS-CERT-202601"),
                ("inspector01", "123456", "赵敏（高级SQE/IPQC）", "过程质量工程师", "QMS-CERT-202608"),
            ]
            cur.executemany(
                "INSERT INTO qms_users (username, password, full_name, role_title, cert_no) VALUES (?, ?, ?, ?, ?);",
                users
            )

            # 2. 初始化检验标准库
            standards = [
                ("STD-001", "PT-8801", "精密驱动主轴", "IPQC过程", "主轴外径精磨尺寸", 25.000, 25.025, 24.975, "mm", 5, "数显千分尺(0.001mm)"),
                ("STD-002", "PT-8801", "精密驱动主轴", "IPQC过程", "渗碳淬火表面硬度", 60.00, 63.00, 57.00, "HRC", 5, "洛氏硬度计HR-150A"),
                ("STD-003", "PT-9020", "高压阀体毛坯铸件", "IQC来料", "阀体法兰端面平面度", 0.020, 0.040, 0.000, "mm", 5, "三坐标测量机CMM"),
                ("STD-004", "PT-9105", "电控执行器总成", "OQC出货", "满载绝缘耐压泄漏电流", 1.20, 2.00, 0.20, "mA", 5, "程控耐压测试仪"),
            ]
            cur.executemany("INSERT INTO inspection_standards VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);", standards)

            # 3. 初始化生产批次谱系（支持正向/反向追溯）
            base_dt = datetime.now() - timedelta(days=5)
            batches = [
                ("BAT-20261124-01", "WO-2026-401", "PT-8801", "精密驱动主轴", "RAW-40Cr-A92", "宝武特钢集团", "精加工一线", "陈师傅", 500, 2, "合格放行", (base_dt + timedelta(hours=2)).strftime("%Y-%m-%d %H:%M:%S")),
                ("BAT-20261125-02", "WO-2026-402", "PT-8801", "精密驱动主轴", "RAW-40Cr-A92", "宝武特钢集团", "精加工一线", "陈师傅", 600, 18, "隔离评审", (base_dt + timedelta(days=1, hours=3)).strftime("%Y-%m-%d %H:%M:%S")),
                ("BAT-20261126-03", "WO-2026-405", "PT-9020", "高压阀体毛坯铸件", "CAST-QT500-11", "华东精密铸造厂", "来料检验区", "赵敏", 300, 0, "合格放行", (base_dt + timedelta(days=2, hours=1)).strftime("%Y-%m-%d %H:%M:%S")),
                ("BAT-20261127-04", "WO-2026-409", "PT-9105", "电控执行器总成", "PCB-2026W47", "深南电路股份", "总装二线", "孙工", 400, 3, "合格放行", (base_dt + timedelta(days=3, hours=4)).strftime("%Y-%m-%d %H:%M:%S")),
                ("BAT-20261128-05", "WO-2026-412", "PT-8801", "精密驱动主轴", "RAW-40Cr-B05", "兴澄特钢", "精加工二线", "刘师傅", 550, 1, "合格放行", (base_dt + timedelta(days=4, hours=2)).strftime("%Y-%m-%d %H:%M:%S")),
            ]
            cur.executemany("INSERT INTO production_batches VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);", batches)

            # 4. 初始化检验实绩记录
            records = [
                ("INS-2026-1001", "BAT-20261124-01", "STD-001", "IPQC过程", 25, 25, 0, 25.002, "PASS", "赵敏", (base_dt + timedelta(hours=4)).strftime("%Y-%m-%d %H:%M:%S"), "首件及巡检尺寸稳定"),
                ("INS-2026-1002", "BAT-20261125-02", "STD-001", "IPQC过程", 30, 24, 6, 25.021, "FAIL", "赵敏", (base_dt + timedelta(days=1, hours=5)).strftime("%Y-%m-%d %H:%M:%S"), "外径偏上限，砂轮磨损补偿不足"),
                ("INS-2026-1003", "BAT-20261126-03", "STD-003", "IQC来料", 20, 20, 0, 0.018, "PASS", "赵敏", (base_dt + timedelta(days=2, hours=2)).strftime("%Y-%m-%d %H:%M:%S"), "平面度符合图纸技术要求"),
                ("INS-2026-1004", "BAT-20261127-04", "STD-004", "OQC出货", 25, 25, 0, 1.18, "PASS", "周工", (base_dt + timedelta(days=3, hours=6)).strftime("%Y-%m-%d %H:%M:%S"), "出货抽检全部通过耐压测试"),
                ("INS-2026-1005", "BAT-20261128-05", "STD-002", "IPQC过程", 25, 25, 0, 60.25, "PASS", "赵敏", (base_dt + timedelta(days=4, hours=5)).strftime("%Y-%m-%d %H:%M:%S"), "热处理硬度均匀"),
            ]
            cur.executemany("INSERT INTO inspection_records VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);", records)

            # 5. 为 STD-001 和 STD-002 生成 25 组真实 SPC 子组样本（包含第21~22组轻微偏移以体现SPC预警能力）
            random.seed(202611)
            spc_rows = []
            for idx in range(1, 26):
                ts = (base_dt + timedelta(hours=idx * 4)).strftime("%Y-%m-%d %H:%M:%S")
                batch_ref = "BAT-20261125-02" if 18 <= idx <= 22 else "BAT-20261124-01"
                # 模拟第19~21组均值向 USL(25.025) 漂移
                drift = 0.014 if idx in (19, 20, 21) else 0.001
                samples = [round(random.gauss(25.000 + drift, 0.0045), 4) for _ in range(5)]
                x_bar = round(sum(samples) / 5.0, 4)
                r_val = round(max(samples) - min(samples), 4)
                spc_rows.append(("STD-001", batch_ref, idx, ts, *samples, x_bar, r_val))

            for idx in range(1, 26):
                ts = (base_dt + timedelta(hours=idx * 4)).strftime("%Y-%m-%d %H:%M:%S")
                samples = [round(random.gauss(60.1, 0.55), 2) for _ in range(5)]
                x_bar = round(sum(samples) / 5.0, 2)
                r_val = round(max(samples) - min(samples), 2)
                spc_rows.append(("STD-002", "BAT-20261128-05", idx, ts, *samples, x_bar, r_val))

            cur.executemany("""
                INSERT INTO spc_subgroups (
                    std_id, batch_no, subgroup_index, sample_time,
                    x1, x2, x3, x4, x5, x_bar, r_range
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """, spc_rows)

            # 6. 初始化不合格品评审单
            ncs = [
                ("NC-2026-019", "BAT-20261125-02", "精密驱动主轴", "精磨外径超上差 (+0.028mm)", 18,
                 "外圆磨床金刚笔修整周期过长导致砂轮微钝", "返工重检",
                 "缩短砂轮自动修整频次（每50件修整一次），增加在线气动量仪首末件互检", "处理中",
                 (base_dt + timedelta(days=1, hours=6)).strftime("%Y-%m-%d %H:%M:%S")),
                ("NC-2026-018", "BAT-20261124-01", "精密驱动主轴", "端面轻微毛刺", 2,
                 "去毛刺工位尼龙刷磨损", "返工重检",
                 "已更换高密度碳化硅刷轮并全检放行", "已关闭",
                 (base_dt + timedelta(hours=6)).strftime("%Y-%m-%d %H:%M:%S")),
            ]
            cur.executemany("INSERT INTO nonconformance_orders VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?);", ncs)

            conn.commit()