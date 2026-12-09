# -*- coding: utf-8 -*-
"""
软件名称：工厂综合能源监测与能效分析系统 V1.0
模块名称：能效核算与分时电费分析算法引擎 (energy_engine.py)
版权声明：Copyright (c) 2026 李贵书 版权所有
功能描述：实现多介质能耗折标准煤(TCE)换算、二氧化碳排放核算、24小时尖峰平谷电费统计、
          车间单位产值能耗(单耗)对标分析、实时采集仿真步进及越限自动诊断。
"""

import random
import math
from datetime import datetime, timedelta
from typing import Dict, List, Any, Optional, Tuple
from models import DatabaseManager


class EnergyAnalyticsEngine:
    """工厂综合能效分析与仿真计算引擎"""

    def __init__(self, db: DatabaseManager):
        self.db = db

    def get_tou_price_by_hour(self, hour: int, rules: List[Dict[str, Any]]) -> Tuple[str, float, str]:
        """根据小时匹配对应的分时电价规则"""
        for r in rules:
            if r["start_hour"] <= hour < r["end_hour"]:
                return r["period_name"], r["price_per_kwh"], r["color_tag"]
        return "平段时段", 0.6850, "#3b82f6"

    def calculate_kpi_overview(self, days: int = 1) -> Dict[str, Any]:
        """计算工厂核心能源驾驶舱 KPI 指标（总能耗折标煤、总费用、碳排放、告警统计）"""
        cutoff = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
        prev_cutoff = (datetime.now() - timedelta(days=days * 2)).strftime("%Y-%m-%d %H:%M:%S")

        with self.db.get_connection() as conn:
            cursor = conn.cursor()

            # 加载介质参数
            cursor.execute("SELECT * FROM energy_mediums;")
            mediums = {row["medium_code"]: dict(row) for row in cursor.fetchall()}

            # 加载分时电价
            cursor.execute("SELECT * FROM tou_tariff_rules ORDER BY start_hour;")
            tou_rules = [dict(row) for row in cursor.fetchall()]

            # 查询当前周期能耗明细
            cursor.execute("""
                SELECT r.record_time, r.delta_consumption, m.medium_code, m.workshop_id
                FROM energy_readings r
                JOIN energy_meters m ON r.meter_id = m.meter_id
                WHERE r.record_time >= ?;
            """, (cutoff,))
            curr_rows = cursor.fetchall()

            # 查询上一周期能耗明细（用于计算环比变化率）
            cursor.execute("""
                SELECT r.delta_consumption, m.medium_code
                FROM energy_readings r
                JOIN energy_meters m ON r.meter_id = m.meter_id
                WHERE r.record_time >= ? AND r.record_time < ?;
            """, (prev_cutoff, cutoff))
            prev_rows = cursor.fetchall()

            total_tce_kg = 0.0
            total_carbon_kg = 0.0
            total_cost_rmb = 0.0
            medium_breakdown: Dict[str, Dict[str, Any]] = {}

            for code, info in mediums.items():
                medium_breakdown[code] = {
                    "medium_code": code,
                    "medium_name": info["medium_name"],
                    "unit": info["unit"],
                    "consumption": 0.0,
                    "tce_tons": 0.0,
                    "carbon_tons": 0.0,
                    "cost_rmb": 0.0,
                }

            for row in curr_rows:
                code = row["medium_code"]
                val = float(row["delta_consumption"])
                med = mediums[code]

                tce_kg = val * med["coal_factor"]
                carb_kg = val * med["carbon_factor"]

                # 电力按尖峰平谷精确核算电费，其余介质按综合单价核算
                if code == "ELEC":
                    dt = datetime.strptime(row["record_time"], "%Y-%m-%d %H:%M:%S")
                    _, unit_p, _ = self.get_tou_price_by_hour(dt.hour, tou_rules)
                    cost = val * unit_p
                else:
                    cost = val * med["unit_price"]

                total_tce_kg += tce_kg
                total_carbon_kg += carb_kg
                total_cost_rmb += cost

                medium_breakdown[code]["consumption"] += val
                medium_breakdown[code]["tce_tons"] += tce_kg / 1000.0
                medium_breakdown[code]["carbon_tons"] += carb_kg / 1000.0
                medium_breakdown[code]["cost_rmb"] += cost

            # 计算上一周期折标煤总量用于环比
            prev_tce_kg = sum(
                float(r["delta_consumption"]) * mediums[r["medium_code"]]["coal_factor"]
                for r in prev_rows
            )
            mom_rate = 0.0
            if prev_tce_kg > 0:
                mom_rate = round(((total_tce_kg - prev_tce_kg) / prev_tce_kg) * 100.0, 2)

            # 表计在线率与未处理告警数
            cursor.execute("SELECT COUNT(*) AS total, SUM(CASE WHEN online_status=1 THEN 1 ELSE 0 END) AS online FROM energy_meters;")
            m_stat = cursor.fetchone()
            cursor.execute("SELECT COUNT(*) FROM energy_alarms WHERE ack_status = 0;")
            unack_alarms = cursor.fetchone()[0]

            for item in medium_breakdown.values():
                item["consumption"] = round(item["consumption"], 2)
                item["tce_tons"] = round(item["tce_tons"], 3)
                item["carbon_tons"] = round(item["carbon_tons"], 3)
                item["cost_rmb"] = round(item["cost_rmb"], 2)

            return {
                "period_days": days,
                "total_tce_tons": round(total_tce_kg / 1000.0, 3),
                "total_carbon_tons": round(total_carbon_kg / 1000.0, 3),
                "total_cost_rmb": round(total_cost_rmb, 2),
                "tce_mom_percent": mom_rate,
                "meter_total": m_stat["total"],
                "meter_online": m_stat["online"],
                "unack_alarms": unack_alarms,
                "medium_breakdown": list(medium_breakdown.values()),
            }

    def get_hourly_trend(self, hours: int = 24, medium_code: str = "ALL") -> Dict[str, Any]:
        """获取指定时间窗口的逐小时能耗趋势序列"""
        cutoff = (datetime.now() - timedelta(hours=hours)).strftime("%Y-%m-%d %H:%M:%S")
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT medium_code, coal_factor FROM energy_mediums;")
            factors = {r["medium_code"]: r["coal_factor"] for r in cursor.fetchall()}

            if medium_code == "ALL":
                cursor.execute("""
                    SELECT strftime('%m-%d %H:00', r.record_time) AS time_slot,
                           m.medium_code,
                           SUM(r.delta_consumption) AS sum_val
                    FROM energy_readings r
                    JOIN energy_meters m ON r.meter_id = m.meter_id
                    WHERE r.record_time >= ?
                    GROUP BY time_slot, m.medium_code
                    ORDER BY time_slot ASC;
                """, (cutoff,))
                rows = cursor.fetchall()
                slot_map: Dict[str, float] = {}
                for r in rows:
                    slot = r["time_slot"]
                    tce_kg = float(r["sum_val"]) * factors.get(r["medium_code"], 0.0)
                    slot_map[slot] = round(slot_map.get(slot, 0.0) + tce_kg, 2)
                return {
                    "unit": "kgce (折标煤)",
                    "timestamps": list(slot_map.keys()),
                    "values": list(slot_map.values()),
                }
            else:
                cursor.execute("""
                    SELECT strftime('%m-%d %H:00', r.record_time) AS time_slot,
                           SUM(r.delta_consumption) AS sum_val
                    FROM energy_readings r
                    JOIN energy_meters m ON r.meter_id = m.meter_id
                    WHERE r.record_time >= ? AND m.medium_code = ?
                    GROUP BY time_slot
                    ORDER BY time_slot ASC;
                """, (cutoff, medium_code))
                rows = cursor.fetchall()
                cursor.execute("SELECT unit FROM energy_mediums WHERE medium_code = ?;", (medium_code,))
                u_row = cursor.fetchone()
                unit_str = u_row["unit"] if u_row else ""
                return {
                    "unit": unit_str,
                    "timestamps": [r["time_slot"] for r in rows],
                    "values": [round(float(r["sum_val"]), 2) for r in rows],
                }

    def analyze_tou_electricity(self, days: int = 7) -> Dict[str, Any]:
        """分析尖峰平谷分时用电量与电费结构（用于削峰填谷决策）"""
        cutoff = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM tou_tariff_rules ORDER BY start_hour;")
            tou_rules = [dict(row) for row in cursor.fetchall()]

            cursor.execute("""
                SELECT r.record_time, r.delta_consumption
                FROM energy_readings r
                JOIN energy_meters m ON r.meter_id = m.meter_id
                WHERE m.medium_code = 'ELEC' AND r.record_time >= ?;
            """, (cutoff,))
            rows = cursor.fetchall()

            summary = {
                "尖峰时段": {"kwh": 0.0, "cost": 0.0, "color": "#ef4444"},
                "高峰时段": {"kwh": 0.0, "cost": 0.0, "color": "#f59e0b"},
                "平段时段": {"kwh": 0.0, "cost": 0.0, "color": "#3b82f6"},
                "低谷时段": {"kwh": 0.0, "cost": 0.0, "color": "#10b981"},
            }

            for r in rows:
                dt = datetime.strptime(r["record_time"], "%Y-%m-%d %H:%M:%S")
                p_name, price, _ = self.get_tou_price_by_hour(dt.hour, tou_rules)
                kwh = float(r["delta_consumption"])
                summary[p_name]["kwh"] += kwh
                summary[p_name]["cost"] += kwh * price

            total_kwh = sum(v["kwh"] for v in summary.values())
            result_list = []
            for k, v in summary.items():
                ratio = round((v["kwh"] / total_kwh * 100.0), 1) if total_kwh > 0 else 0.0
                result_list.append({
                    "period_name": k,
                    "kwh": round(v["kwh"], 1),
                    "cost_rmb": round(v["cost"], 2),
                    "ratio_percent": ratio,
                    "color": v["color"],
                })

            return {
                "days": days,
                "total_kwh": round(total_kwh, 1),
                "total_elec_cost": round(sum(v["cost"] for v in summary.values()), 2),
                "periods": result_list,
                "tariff_schedule": tou_rules,
            }

    def analyze_workshop_efficiency(self, days: int = 7) -> List[Dict[str, Any]]:
        """计算各车间综合折标煤能耗、单位产品单耗及目标对标偏差率"""
        cutoff_ts = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
        cutoff_date = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")

        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM factory_workshops;")
            workshops = [dict(r) for r in cursor.fetchall()]

            cursor.execute("SELECT medium_code, coal_factor FROM energy_mediums;")
            factors = {r["medium_code"]: r["coal_factor"] for r in cursor.fetchall()}

            results = []
            for ws in workshops:
                ws_id = ws["workshop_id"]
                cursor.execute("""
                    SELECT m.medium_code, SUM(r.delta_consumption) AS sum_val
                    FROM energy_readings r
                    JOIN energy_meters m ON r.meter_id = m.meter_id
                    WHERE m.workshop_id = ? AND r.record_time >= ?
                    GROUP BY m.medium_code;
                """, (ws_id, cutoff_ts))
                tce_kg = sum(float(r["sum_val"]) * factors.get(r["medium_code"], 0.0) for r in cursor.fetchall())

                cursor.execute("""
                    SELECT SUM(qualified_output) AS total_out
                    FROM workshop_production
                    WHERE workshop_id = ? AND prod_date >= ?;
                """, (ws_id, cutoff_date))
                out_row = cursor.fetchone()
                total_output = float(out_row["total_out"]) if out_row and out_row["total_out"] else 1.0

                actual_unit_energy = round(tce_kg / total_output, 2)
                target_unit_energy = float(ws["target_unit_energy"])
                deviation = round(((actual_unit_energy - target_unit_energy) / target_unit_energy) * 100.0, 2)

                results.append({
                    "workshop_id": ws_id,
                    "workshop_name": ws["workshop_name"],
                    "process_type": ws["process_type"],
                    "manager_name": ws["manager_name"],
                    "total_tce_tons": round(tce_kg / 1000.0, 3),
                    "qualified_output": round(total_output, 1),
                    "actual_unit_energy": actual_unit_energy,
                    "target_unit_energy": target_unit_energy,
                    "deviation_percent": deviation,
                    "status": "超标预警" if deviation > 3.0 else ("达标优秀" if deviation <= 0 else "基本达标"),
                })
            return results

    def simulate_realtime_tick(self) -> Dict[str, Any]:
        """触发一次全厂表计实时抄表仿真采集，并执行自动越限诊断"""
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        new_alarms = []

        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM energy_meters WHERE online_status = 1;")
            meters = [dict(r) for r in cursor.fetchall()]

            for m in meters:
                m_id = m["meter_id"]
                rated = float(m["rated_power"])
                # 偶发模拟瞬时高峰冲击（约15%概率触发越限）
                spike = 1.12 if random.random() < 0.12 else random.uniform(0.65, 0.94)
                instant = round(rated * spike, 2)
                delta = round(instant * 0.25, 2)  # 模拟15分钟抄表周期增量

                cursor.execute("""
                    SELECT cumulative_value FROM energy_readings
                    WHERE meter_id = ? ORDER BY reading_id DESC LIMIT 1;
                """, (m_id,))
                last_row = cursor.fetchone()
                prev_cum = float(last_row["cumulative_value"]) if last_row else 10000.0
                new_cum = round(prev_cum + delta, 2)

                pf = round(random.uniform(0.88, 0.98), 3) if m["medium_code"] == "ELEC" else 1.0
                press = round(random.uniform(0.65, 0.85), 2) if m["medium_code"] in ("STEAM", "AIR", "GAS") else 0.36
                temp = round(random.uniform(168.0, 182.0), 1) if m["medium_code"] == "STEAM" else round(random.uniform(22.0, 31.0), 1)

                cursor.execute("""
                    INSERT INTO energy_readings (
                        meter_id, record_time, instant_power, delta_consumption,
                        cumulative_value, power_factor, pressure_mpa, temperature_c
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?);
                """, (m_id, now_str, instant, delta, new_cum, pf, press, temp))

                cursor.execute("UPDATE energy_meters SET last_comm_time = ? WHERE meter_id = ?;", (now_str, m_id))

                # 越限诊断逻辑
                if instant > rated:
                    alm_id = f"ALM-{datetime.now().strftime('%H%M%S')}-{random.randint(10, 99)}"
                    cursor.execute("""
                        INSERT INTO energy_alarms VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, '');
                    """, (alm_id, m_id, m["workshop_id"], "瞬时负荷越限", "严重", instant, rated, now_str))
                    new_alarms.append(alm_id)
                elif m["medium_code"] == "ELEC" and pf < 0.90:
                    alm_id = f"ALM-{datetime.now().strftime('%H%M%S')}-{random.randint(10, 99)}"
                    cursor.execute("""
                        INSERT INTO energy_alarms VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, '');
                    """, (alm_id, m_id, m["workshop_id"], "功率因数偏低", "警告", pf, 0.90, now_str))
                    new_alarms.append(alm_id)

            conn.commit()
        return {
            "timestamp": now_str,
            "polled_meters": len(meters),
            "triggered_alarms": len(new_alarms),
            "alarm_ids": new_alarms,
        }