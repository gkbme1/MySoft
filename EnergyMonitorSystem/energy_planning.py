# -*- coding: utf-8 -*-
"""
软件名称：工厂综合能源监测与能效分析系统 V1.0
模块名称：能耗预算计划、碳排放核算与系统运维管理服务模块 (energy_planning.py)
版权声明：Copyright (c) 2026 李贵书 版权所有
功能描述：实现车间分介质月度能耗预算编制与执行进度跟踪（含月末消耗预测与超支预警）、
          按范围一/范围二口径的二氧化碳排放核算与碳排放强度分析、逐日碳排放趋势统计，
          以及操作员账号维护（新增/启停/口令重置）与系统操作审计日志记录查询。
"""

import calendar
import random
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from models import DatabaseManager

# 碳排放核算口径划分：范围一为厂内化石燃料直接燃烧排放，范围二为外购电力/热力间接排放
CARBON_SCOPE_MAP = {
    "GAS": "范围一（直接排放）",
    "ELEC": "范围二（外购电力间接排放）",
    "STEAM": "范围二（外购热力间接排放）",
    "WATER": "范围三（供水上游间接排放）",
    "AIR": "范围二（压缩空气折算电力）",
}

# 预算执行状态判定阈值（执行率百分比）
BUDGET_WARNING_RATE = 90.0
BUDGET_OVERRUN_RATE = 100.0

ROLE_OPTIONS = ["系统管理员", "能源主管", "运行操作员", "只读审计员"]


class EnergyPlanningService:
    """能耗预算、碳排放核算及系统运维管理业务服务"""

    def __init__(self, db: DatabaseManager):
        self.db = db
        self._init_schema()
        self._seed_budget_plans()

    # ==================== 数据结构初始化 ====================

    def _init_schema(self) -> None:
        """创建预算计划与操作审计日志数据表"""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()

            # 10. 车间分介质月度能耗预算计划表
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS energy_budget_plans (
                    plan_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    plan_month TEXT NOT NULL,          -- 预算月份 YYYY-MM
                    workshop_id TEXT NOT NULL,
                    medium_code TEXT NOT NULL,
                    budget_qty REAL NOT NULL,          -- 预算消耗量（实物量）
                    budget_cost REAL NOT NULL,         -- 预算费用（元）
                    compiler TEXT NOT NULL,            -- 编制人
                    remark TEXT DEFAULT '',
                    created_at TEXT NOT NULL,
                    UNIQUE (plan_month, workshop_id, medium_code),
                    FOREIGN KEY (workshop_id) REFERENCES factory_workshops(workshop_id),
                    FOREIGN KEY (medium_code) REFERENCES energy_mediums(medium_code)
                );
            """)

            # 11. 系统操作审计日志表
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS sys_operation_logs (
                    log_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    op_time TEXT NOT NULL,
                    username TEXT NOT NULL,
                    module_name TEXT NOT NULL,         -- 功能模块
                    action_type TEXT NOT NULL,         -- 登录 / 新增 / 修改 / 闭环 / 导出 等
                    op_detail TEXT NOT NULL,
                    client_ip TEXT DEFAULT '127.0.0.1',
                    result_flag INTEGER DEFAULT 1      -- 1:成功, 0:失败
                );
            """)
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_oplog_time ON sys_operation_logs(op_time);")
            conn.commit()

    def _seed_budget_plans(self) -> None:
        """若本月尚无预算，则依据近7日实际日均消耗量自动生成本月基准预算"""
        plan_month = datetime.now().strftime("%Y-%m")
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*) FROM energy_budget_plans WHERE plan_month = ?;", (plan_month,))
            if cursor.fetchone()[0] > 0:
                return

            cutoff = (datetime.now() - timedelta(days=7)).strftime("%Y-%m-%d %H:%M:%S")
            cursor.execute("""
                SELECT m.workshop_id, m.medium_code, SUM(r.delta_consumption) AS qty, med.unit_price
                FROM energy_readings r
                JOIN energy_meters m ON r.meter_id = m.meter_id
                JOIN energy_mediums med ON m.medium_code = med.medium_code
                WHERE r.record_time >= ?
                GROUP BY m.workshop_id, m.medium_code;
            """, (cutoff,))
            rows = cursor.fetchall()
            days_in_month = calendar.monthrange(datetime.now().year, datetime.now().month)[1]
            rnd = random.Random(20261201)
            now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

            plans = []
            for r in rows:
                daily_avg = float(r["qty"] or 0.0) / 7.0
                budget_qty = round(daily_avg * days_in_month * rnd.uniform(0.98, 1.20), 1)
                budget_cost = round(budget_qty * float(r["unit_price"]), 2)
                plans.append((plan_month, r["workshop_id"], r["medium_code"], budget_qty, budget_cost,
                              "张工（能源主管）", "依据上月实绩与本月排产计划编制", now_str))

            cursor.executemany("""
                INSERT INTO energy_budget_plans (
                    plan_month, workshop_id, medium_code, budget_qty, budget_cost, compiler, remark, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?);
            """, plans)
            conn.commit()

    # ==================== 能耗预算计划与执行跟踪 ====================

    def list_budget_execution(self, plan_month: Optional[str] = None) -> Dict[str, Any]:
        """统计指定月份各车间分介质预算执行率，并按已运行天数线性外推月末预测消耗"""
        plan_month = plan_month or datetime.now().strftime("%Y-%m")
        year, month = int(plan_month[:4]), int(plan_month[5:7])
        days_in_month = calendar.monthrange(year, month)[1]
        month_start = f"{plan_month}-01 00:00:00"
        next_month = datetime(year + (month // 12), (month % 12) + 1, 1)
        month_end = next_month.strftime("%Y-%m-%d %H:%M:%S")

        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT b.*, ws.workshop_name, med.medium_name, med.unit, med.unit_price, med.coal_factor
                FROM energy_budget_plans b
                JOIN factory_workshops ws ON b.workshop_id = ws.workshop_id
                JOIN energy_mediums med ON b.medium_code = med.medium_code
                WHERE b.plan_month = ?
                ORDER BY b.workshop_id, b.medium_code;
            """, (plan_month,))
            plans = [dict(r) for r in cursor.fetchall()]

            cursor.execute("""
                SELECT m.workshop_id, m.medium_code, SUM(r.delta_consumption) AS qty,
                       MIN(r.record_time) AS first_time, MAX(r.record_time) AS last_time
                FROM energy_readings r
                JOIN energy_meters m ON r.meter_id = m.meter_id
                WHERE r.record_time >= ? AND r.record_time < ?
                GROUP BY m.workshop_id, m.medium_code;
            """, (month_start, month_end))
            actual_map = {(r["workshop_id"], r["medium_code"]): dict(r) for r in cursor.fetchall()}

        items = []
        total_budget_cost = 0.0
        total_actual_cost = 0.0
        total_forecast_cost = 0.0
        warn_count = 0
        for p in plans:
            act = actual_map.get((p["workshop_id"], p["medium_code"]))
            actual_qty = float(act["qty"]) if act else 0.0
            elapsed_days = self._elapsed_days(act, days_in_month)
            forecast_qty = actual_qty / elapsed_days * days_in_month if elapsed_days > 0 else 0.0
            exec_rate = actual_qty / p["budget_qty"] * 100.0 if p["budget_qty"] > 0 else 0.0
            forecast_rate = forecast_qty / p["budget_qty"] * 100.0 if p["budget_qty"] > 0 else 0.0
            status = self._judge_budget_status(forecast_rate)
            if status != "执行正常":
                warn_count += 1

            actual_cost = actual_qty * p["unit_price"]
            forecast_cost = forecast_qty * p["unit_price"]
            total_budget_cost += p["budget_cost"]
            total_actual_cost += actual_cost
            total_forecast_cost += forecast_cost

            items.append({
                "plan_id": p["plan_id"],
                "plan_month": p["plan_month"],
                "workshop_id": p["workshop_id"],
                "workshop_name": p["workshop_name"],
                "medium_code": p["medium_code"],
                "medium_name": p["medium_name"],
                "unit": p["unit"],
                "budget_qty": round(p["budget_qty"], 1),
                "budget_cost": round(p["budget_cost"], 2),
                "actual_qty": round(actual_qty, 1),
                "actual_cost": round(actual_cost, 2),
                "exec_rate": round(exec_rate, 1),
                "forecast_qty": round(forecast_qty, 1),
                "forecast_rate": round(forecast_rate, 1),
                "status": status,
                "compiler": p["compiler"],
                "remark": p["remark"],
            })

        return {
            "plan_month": plan_month,
            "days_in_month": days_in_month,
            "summary": {
                "plan_count": len(items),
                "total_budget_cost": round(total_budget_cost, 2),
                "total_actual_cost": round(total_actual_cost, 2),
                "total_forecast_cost": round(total_forecast_cost, 2),
                "overall_exec_rate": round(total_actual_cost / total_budget_cost * 100.0, 1) if total_budget_cost else 0.0,
                "warn_count": warn_count,
            },
            "items": items,
        }

    @staticmethod
    def _elapsed_days(actual_row: Optional[Dict[str, Any]], days_in_month: int) -> float:
        """依据本月首末采集时间计算已覆盖的运行天数（不少于1天，不超过当月天数）"""
        if not actual_row or not actual_row.get("first_time"):
            return 0.0
        first = datetime.strptime(actual_row["first_time"], "%Y-%m-%d %H:%M:%S")
        last = datetime.strptime(actual_row["last_time"], "%Y-%m-%d %H:%M:%S")
        span_days = (last - first).total_seconds() / 86400.0 + 1.0 / 24.0
        return max(1.0, min(float(days_in_month), span_days))

    @staticmethod
    def _judge_budget_status(forecast_rate: float) -> str:
        """依据月末预测执行率判定预算执行状态"""
        if forecast_rate > BUDGET_OVERRUN_RATE:
            return "预计超支"
        if forecast_rate >= BUDGET_WARNING_RATE:
            return "临界预警"
        return "执行正常"

    def save_budget_plan(self, payload: Dict[str, Any], operator: str) -> Dict[str, Any]:
        """新增或调整某车间某介质的月度预算（同月同车间同介质唯一，重复提交即视为调整）"""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT unit_price FROM energy_mediums WHERE medium_code = ?;", (payload["medium_code"],))
            med = cursor.fetchone()
            if not med:
                raise ValueError("能源介质编码不存在")
            cursor.execute("SELECT 1 FROM factory_workshops WHERE workshop_id = ?;", (payload["workshop_id"],))
            if not cursor.fetchone():
                raise ValueError("生产车间编号不存在")

            budget_cost = round(float(payload["budget_qty"]) * float(med["unit_price"]), 2)
            now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            cursor.execute("""
                INSERT INTO energy_budget_plans (
                    plan_month, workshop_id, medium_code, budget_qty, budget_cost, compiler, remark, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(plan_month, workshop_id, medium_code) DO UPDATE SET
                    budget_qty = excluded.budget_qty,
                    budget_cost = excluded.budget_cost,
                    compiler = excluded.compiler,
                    remark = excluded.remark,
                    created_at = excluded.created_at;
            """, (
                payload["plan_month"], payload["workshop_id"], payload["medium_code"],
                float(payload["budget_qty"]), budget_cost, operator, payload.get("remark", ""), now_str
            ))
            conn.commit()
        return {"status": "success", "budget_cost": budget_cost}

    # ==================== 碳排放核算与强度分析 ====================

    def calculate_carbon_report(self, days: int = 7) -> Dict[str, Any]:
        """按核算范围、能源介质、生产车间三个维度汇总二氧化碳排放量，并计算碳排放强度"""
        cutoff_ts = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
        cutoff_date = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")

        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM energy_mediums;")
            mediums = {r["medium_code"]: dict(r) for r in cursor.fetchall()}
            cursor.execute("SELECT * FROM factory_workshops ORDER BY workshop_id;")
            workshops = [dict(r) for r in cursor.fetchall()]

            cursor.execute("""
                SELECT m.workshop_id, m.medium_code, substr(r.record_time, 1, 10) AS day_str,
                       SUM(r.delta_consumption) AS qty
                FROM energy_readings r
                JOIN energy_meters m ON r.meter_id = m.meter_id
                WHERE r.record_time >= ?
                GROUP BY m.workshop_id, m.medium_code, day_str;
            """, (cutoff_ts,))
            rows = [dict(r) for r in cursor.fetchall()]

            cursor.execute("""
                SELECT workshop_id, SUM(qualified_output) AS out_qty
                FROM workshop_production
                WHERE prod_date >= ?
                GROUP BY workshop_id;
            """, (cutoff_date,))
            output_map = {r["workshop_id"]: float(r["out_qty"] or 0.0) for r in cursor.fetchall()}

        scope_totals: Dict[str, float] = {}
        medium_totals: Dict[str, Dict[str, Any]] = {}
        ws_totals: Dict[str, float] = {ws["workshop_id"]: 0.0 for ws in workshops}
        daily_totals: Dict[str, float] = {}

        for r in rows:
            med = mediums.get(r["medium_code"])
            if not med:
                continue
            carbon_t = float(r["qty"]) * med["carbon_factor"] / 1000.0
            scope = CARBON_SCOPE_MAP.get(r["medium_code"], "其他间接排放")
            scope_totals[scope] = scope_totals.get(scope, 0.0) + carbon_t
            mt = medium_totals.setdefault(r["medium_code"], {
                "medium_code": r["medium_code"],
                "medium_name": med["medium_name"],
                "unit": med["unit"],
                "carbon_factor": med["carbon_factor"],
                "scope": scope,
                "consumption": 0.0,
                "carbon_tons": 0.0,
            })
            mt["consumption"] += float(r["qty"])
            mt["carbon_tons"] += carbon_t
            ws_totals[r["workshop_id"]] = ws_totals.get(r["workshop_id"], 0.0) + carbon_t
            daily_totals[r["day_str"]] = daily_totals.get(r["day_str"], 0.0) + carbon_t

        total_carbon = sum(scope_totals.values())
        total_output = sum(output_map.values())
        workshop_items = []
        for ws in workshops:
            c = ws_totals.get(ws["workshop_id"], 0.0)
            out_qty = output_map.get(ws["workshop_id"], 0.0)
            workshop_items.append({
                "workshop_id": ws["workshop_id"],
                "workshop_name": ws["workshop_name"],
                "carbon_tons": round(c, 3),
                "share_percent": round(c / total_carbon * 100.0, 1) if total_carbon else 0.0,
                "qualified_output": round(out_qty, 1),
                "carbon_intensity": round(c * 1000.0 / out_qty, 3) if out_qty else 0.0,  # kgCO2/单位产量
            })

        medium_items = []
        for item in medium_totals.values():
            item["consumption"] = round(item["consumption"], 1)
            item["carbon_tons"] = round(item["carbon_tons"], 3)
            item["share_percent"] = round(item["carbon_tons"] / total_carbon * 100.0, 1) if total_carbon else 0.0
            medium_items.append(item)
        medium_items.sort(key=lambda x: x["carbon_tons"], reverse=True)

        day_keys = sorted(daily_totals.keys())
        return {
            "days": days,
            "total_carbon_tons": round(total_carbon, 3),
            "avg_daily_carbon_tons": round(total_carbon / max(1, len(day_keys)), 3),
            "carbon_intensity": round(total_carbon * 1000.0 / total_output, 3) if total_output else 0.0,
            "scopes": [{"scope": k, "carbon_tons": round(v, 3)} for k, v in sorted(scope_totals.items())],
            "mediums": medium_items,
            "workshops": workshop_items,
            "daily_trend": {
                "dates": day_keys,
                "values": [round(daily_totals[d], 3) for d in day_keys],
            },
        }

    # ==================== 操作员账号管理 ====================

    def list_users(self) -> List[Dict[str, Any]]:
        """查询全部操作员账号（不返回口令字段）"""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT user_id, username, real_name, department, role_name, last_login, status
                FROM sys_users ORDER BY user_id ASC;
            """)
            return [dict(r) for r in cursor.fetchall()]

    def create_user(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """新增操作员账号，校验账号唯一性与角色合法性"""
        if payload["role_name"] not in ROLE_OPTIONS:
            raise ValueError(f"角色必须为：{'/'.join(ROLE_OPTIONS)}")
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT 1 FROM sys_users WHERE username = ?;", (payload["username"],))
            if cursor.fetchone():
                raise ValueError(f"账号 {payload['username']} 已存在")
            cursor.execute("""
                INSERT INTO sys_users (username, password_hash, real_name, department, role_name, last_login, status)
                VALUES (?, ?, ?, ?, ?, NULL, 1);
            """, (payload["username"], payload["password"], payload["real_name"],
                  payload["department"], payload["role_name"]))
            conn.commit()
            return {"status": "success", "user_id": cursor.lastrowid}

    def set_user_status(self, user_id: int, status: int) -> None:
        """启用或停用操作员账号（内置管理员账号不允许停用）"""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT username FROM sys_users WHERE user_id = ?;", (user_id,))
            row = cursor.fetchone()
            if not row:
                raise LookupError("操作员账号不存在")
            if row["username"] == "admin" and status == 0:
                raise ValueError("内置系统管理员账号不允许停用")
            cursor.execute("UPDATE sys_users SET status = ? WHERE user_id = ?;", (status, user_id))
            conn.commit()

    def reset_password(self, user_id: int, new_password: str) -> None:
        """重置操作员登录口令"""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("UPDATE sys_users SET password_hash = ? WHERE user_id = ?;", (new_password, user_id))
            if cursor.rowcount == 0:
                raise LookupError("操作员账号不存在")
            conn.commit()

    # ==================== 操作审计日志 ====================

    def write_log(self, username: str, module_name: str, action_type: str, detail: str,
                  client_ip: str = "127.0.0.1", success: bool = True) -> None:
        """写入一条系统操作审计日志"""
        with self.db.get_connection() as conn:
            conn.execute("""
                INSERT INTO sys_operation_logs (op_time, username, module_name, action_type, op_detail, client_ip, result_flag)
                VALUES (?, ?, ?, ?, ?, ?, ?);
            """, (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), username or "anonymous",
                  module_name, action_type, detail[:300], client_ip, 1 if success else 0))
            conn.commit()

    def query_logs(self, module_name: Optional[str] = None, keyword: Optional[str] = None,
                   limit: int = 200) -> Dict[str, Any]:
        """按模块与关键字检索操作审计日志，按时间倒序返回"""
        sql = "SELECT * FROM sys_operation_logs WHERE 1=1"
        params: List[Any] = []
        if module_name and module_name != "ALL":
            sql += " AND module_name = ?"
            params.append(module_name)
        if keyword:
            sql += " AND (username LIKE ? OR op_detail LIKE ?)"
            params.extend([f"%{keyword}%", f"%{keyword}%"])
        sql += " ORDER BY log_id DESC LIMIT ?;"
        params.append(limit)
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(sql, params)
            items = [dict(r) for r in cursor.fetchall()]
            cursor.execute("SELECT module_name, COUNT(*) AS cnt FROM sys_operation_logs GROUP BY module_name;")
            stats = {r["module_name"]: r["cnt"] for r in cursor.fetchall()}
        return {"total": len(items), "module_stats": stats, "items": items}
