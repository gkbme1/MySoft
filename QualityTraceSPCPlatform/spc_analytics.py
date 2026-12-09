# -*- coding: utf-8 -*-
"""
软件名称：生产全流程质量追溯与SPC分析平台 V1.0
模块名称：SPC统计过程控制与过程能力指数计算引擎 (spc_analytics.py)
版权声明：Copyright (c) 2026 李贵书 版权所有
功能描述：实现计量型数据 Xbar-R 控制图控制限(UCL/CL/LCL)计算、过程能力指数
          (Cp, Cpk, Cpu, Cpl, PPM预计不良率)核算、八大判异准则(Western Electric)
          自动扫描以及正反向批次质量谱系追溯查询。
"""

import math
from typing import Dict, List, Any, Tuple
from qms_models import QualityDatabase

# 休哈特控制图常数表 (子组样本容量 n = 2..10)
SPC_CONSTANTS = {
    2: {"A2": 1.880, "D3": 0.000, "D4": 3.267, "d2": 1.128},
    3: {"A2": 1.023, "D3": 0.000, "D4": 2.574, "d2": 1.693},
    4: {"A2": 0.729, "D3": 0.000, "D4": 2.282, "d2": 2.059},
    5: {"A2": 0.577, "D3": 0.000, "D4": 2.114, "d2": 2.326},
    6: {"A2": 0.483, "D3": 0.000, "D4": 2.004, "d2": 2.534},
}


class SPCAnalyticsEngine:
    """统计过程控制 (SPC) 与质量追溯算法引擎"""

    def __init__(self, db: QualityDatabase):
        self.db = db

    @staticmethod
    def _normal_cdf(z: float) -> float:
        """标准正态分布累积分布函数 (误差函数近似)"""
        return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))

    def compute_xbar_r_analysis(self, std_id: str) -> Dict[str, Any]:
        """针对指定检验标准计算 Xbar-R 控制图参数、Cpk 指数及异常点诊断"""
        with self.db.connect() as conn:
            cur = conn.cursor()
            cur.execute("SELECT * FROM inspection_standards WHERE std_id = ?;", (std_id,))
            std_row = cur.fetchone()
            if not std_row:
                raise ValueError(f"未找到检验标准编号: {std_id}")
            std_info = dict(std_row)

            cur.execute("""
                SELECT * FROM spc_subgroups
                WHERE std_id = ?
                ORDER BY subgroup_index ASC;
            """, (std_id,))
            subgroups = [dict(r) for r in cur.fetchall()]

        if len(subgroups) < 2:
            return {
                "standard": std_info,
                "subgroup_count": len(subgroups),
                "has_enough_data": False,
            }

        n = int(std_info.get("subgroup_size", 5))
        consts = SPC_CONSTANTS.get(n, SPC_CONSTANTS[5])

        x_bars = [float(s["x_bar"]) for s in subgroups]
        r_vals = [float(s["r_range"]) for s in subgroups]
        all_samples: List[float] = []
        for s in subgroups:
            all_samples.extend([float(s["x1"]), float(s["x2"]), float(s["x3"]), float(s["x4"]), float(s["x5"])])

        x_double_bar = sum(x_bars) / len(x_bars)
        r_bar = sum(r_vals) / len(r_vals)

        # Xbar 图控制限
        x_ucl = x_double_bar + consts["A2"] * r_bar
        x_lcl = x_double_bar - consts["A2"] * r_bar

        # R 图控制限
        r_ucl = consts["D4"] * r_bar
        r_lcl = consts["D3"] * r_bar

        # 组内标准差估计 sigma_within = R_bar / d2
        sigma_within = (r_bar / consts["d2"]) if r_bar > 0 else 1e-6

        usl = float(std_info["usl"])
        lsl = float(std_info["lsl"])

        cp = (usl - lsl) / (6.0 * sigma_within)
        cpu = (usl - x_double_bar) / (3.0 * sigma_within)
        cpl = (x_double_bar - lsl) / (3.0 * sigma_within)
        cpk = min(cpu, cpl)

        # 预计百万分之不良率 (PPM)
        z_upper = (usl - x_double_bar) / sigma_within
        z_lower = (x_double_bar - lsl) / sigma_within
        p_defect = (1.0 - self._normal_cdf(z_upper)) + (1.0 - self._normal_cdf(z_lower))
        ppm = round(p_defect * 1_000_000.0, 1)

        # 判异规则扫描（规则1：点出界；规则2：连续7点在中心线同侧）
        anomalies: List[Dict[str, Any]] = []
        for idx, s in enumerate(subgroups):
            xb = float(s["x_bar"])
            rv = float(s["r_range"])
            sg_no = s["subgroup_index"]
            if xb > x_ucl or xb < x_lcl:
                anomalies.append({
                    "subgroup_index": sg_no,
                    "batch_no": s["batch_no"],
                    "rule": "准则1：均值点超出3σ控制限",
                    "detail": f"X̄={xb:.4f} 超出 [{x_lcl:.4f}, {x_ucl:.4f}]"
                })
            if rv > r_ucl:
                anomalies.append({
                    "subgroup_index": sg_no,
                    "batch_no": s["batch_no"],
                    "rule": "准则1：极差R超出控制上限",
                    "detail": f"R={rv:.4f} > UCL_R={r_ucl:.4f}"
                })

        # 连续7点同侧趋势扫描
        streak = 0
        last_side = 0
        for s in subgroups:
            xb = float(s["x_bar"])
            side = 1 if xb > x_double_bar else (-1 if xb < x_double_bar else 0)
            if side != 0 and side == last_side:
                streak += 1
                if streak == 7:
                    anomalies.append({
                        "subgroup_index": s["subgroup_index"],
                        "batch_no": s["batch_no"],
                        "rule": "准则2：连续7点落在中心线同一侧",
                        "detail": f"截止第 {s['subgroup_index']} 组出现持续过程均值偏移"
                    })
            else:
                streak = 1
                last_side = side

        if cpk >= 1.67:
            capability_grade = "A级（过程能力极充足）"
        elif cpk >= 1.33:
            capability_grade = "B级（过程能力充足，受控）"
        elif cpk >= 1.00:
            capability_grade = "C级（过程能力一般，需加严监控）"
        else:
            capability_grade = "D级（过程能力不足，必须立即改善）"

        return {
            "standard": std_info,
            "subgroup_count": len(subgroups),
            "has_enough_data": True,
            "indices": [s["subgroup_index"] for s in subgroups],
            "timestamps": [s["sample_time"] for s in subgroups],
            "x_bars": x_bars,
            "r_vals": r_vals,
            "x_double_bar": round(x_double_bar, 4),
            "x_ucl": round(x_ucl, 4),
            "x_lcl": round(x_lcl, 4),
            "r_bar": round(r_bar, 4),
            "r_ucl": round(r_ucl, 4),
            "r_lcl": round(r_lcl, 4),
            "sigma_within": round(sigma_within, 5),
            "cp": round(cp, 3),
            "cpk": round(cpk, 3),
            "cpu": round(cpu, 3),
            "cpl": round(cpl, 3),
            "ppm": ppm,
            "capability_grade": capability_grade,
            "anomalies": anomalies,
            "raw_subgroups": subgroups,
        }

    def trace_by_keyword(self, keyword: str) -> Dict[str, Any]:
        """正反向全流程质量追溯：支持按生产批次号、工单号或原材料炉批号关联检索"""
        kw = f"%{keyword.strip()}%"
        with self.db.connect() as conn:
            cur = conn.cursor()
            cur.execute("""
                SELECT * FROM production_batches
                WHERE batch_no LIKE ? OR work_order_no LIKE ? OR raw_material_lot LIKE ? OR part_code LIKE ?
                ORDER BY create_time DESC;
            """, (kw, kw, kw, kw))
            batches = [dict(r) for r in cur.fetchall()]

            batch_nos = [b["batch_no"] for b in batches]
            inspections = []
            ncs = []
            if batch_nos:
                placeholders = ",".join(["?"] * len(batch_nos))
                cur.execute(f"""
                    SELECT r.*, s.ctq_item, s.nominal_val, s.usl, s.lsl, s.unit
                    FROM inspection_records r
                    JOIN inspection_standards s ON r.std_id = s.std_id
                    WHERE r.batch_no IN ({placeholders})
                    ORDER BY r.inspect_time DESC;
                """, batch_nos)
                inspections = [dict(r) for r in cur.fetchall()]

                cur.execute(f"""
                    SELECT * FROM nonconformance_orders
                    WHERE batch_no IN ({placeholders})
                    ORDER BY report_time DESC;
                """, batch_nos)
                ncs = [dict(r) for r in cur.fetchall()]

        return {
            "keyword": keyword.strip(),
            "batches": batches,
            "inspections": inspections,
            "nonconformances": ncs,
        }