# -*- coding: utf-8 -*-
"""
软件名称：生产全流程质量追溯与SPC分析平台 V1.0
模块名称：供应商质量绩效、计量器具校准与缺陷柏拉图分析服务模块 (qms_quality_service.py)
版权声明：Copyright (c) 2026 李贵书 版权所有
功能描述：实现供应商来料批次合格率/PPM/NC次数多维度加权评分与A/B/C/D分级、
          计量器具（量检具）台账与校准周期管理（到期预警、校准登记、校准履历），
          以及基于不良缺陷记录的柏拉图（Pareto）累计占比统计与关键少数缺陷识别。
"""

from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from qms_models import QualityDatabase

# 供应商综合评分权重：批次合格率 50%，PPM 不良水平 30%，NC 异常次数 20%
SUPPLIER_WEIGHT_BATCH = 0.5
SUPPLIER_WEIGHT_PPM = 0.3
SUPPLIER_WEIGHT_NC = 0.2

# 计量器具校准到期提前预警天数
GAUGE_DUE_WARNING_DAYS = 15

# 柏拉图关键少数判定累计占比阈值（80/20 原则）
PARETO_VITAL_FEW_PERCENT = 80.0


class QualityExtensionService:
    """供应商质量、计量器具校准与缺陷柏拉图分析业务服务"""

    def __init__(self, db: QualityDatabase):
        self.db = db
        self._create_tables()
        self._seed_data()

    # ==================== 数据结构初始化 ====================

    def _create_tables(self) -> None:
        with self.db.connect() as conn:
            cur = conn.cursor()

            # 7. 合格供应商名录表
            cur.execute("""
                CREATE TABLE IF NOT EXISTS supplier_profiles (
                    supplier_name TEXT PRIMARY KEY,
                    supplier_code TEXT UNIQUE NOT NULL,
                    supply_category TEXT NOT NULL,     -- 供货品类
                    contact_person TEXT NOT NULL,
                    qualified_date TEXT NOT NULL,      -- 纳入合格供方名录日期
                    audit_level TEXT NOT NULL          -- 二方审核结论
                );
            """)

            # 8. 计量器具（量检具）台账表
            cur.execute("""
                CREATE TABLE IF NOT EXISTS gauge_instruments (
                    gauge_id TEXT PRIMARY KEY,
                    gauge_name TEXT NOT NULL,
                    model_spec TEXT NOT NULL,
                    measure_range TEXT NOT NULL,
                    resolution TEXT NOT NULL,
                    use_location TEXT NOT NULL,
                    keeper_name TEXT NOT NULL,
                    calib_cycle_days INTEGER NOT NULL, -- 校准周期（天）
                    last_calib_date TEXT NOT NULL,
                    calib_agency TEXT NOT NULL,
                    usage_status TEXT NOT NULL         -- 在用 / 封存 / 报废
                );
            """)

            # 9. 计量器具校准履历表
            cur.execute("""
                CREATE TABLE IF NOT EXISTS gauge_calibrations (
                    calib_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    gauge_id TEXT NOT NULL,
                    calib_date TEXT NOT NULL,
                    calib_result TEXT NOT NULL,        -- 合格 / 降级使用 / 不合格
                    certificate_no TEXT NOT NULL,
                    operator_name TEXT NOT NULL,
                    remark TEXT DEFAULT '',
                    FOREIGN KEY (gauge_id) REFERENCES gauge_instruments(gauge_id)
                );
            """)

            # 10. 不良缺陷登记明细表（柏拉图分析数据源）
            cur.execute("""
                CREATE TABLE IF NOT EXISTS defect_records (
                    defect_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    batch_no TEXT NOT NULL,
                    line_code TEXT NOT NULL,
                    defect_category TEXT NOT NULL,     -- 缺陷类别
                    defect_qty INTEGER NOT NULL,
                    found_stage TEXT NOT NULL,         -- 发现环节
                    record_time TEXT NOT NULL,
                    recorder TEXT NOT NULL
                );
            """)
            conn.commit()

    def _seed_data(self) -> None:
        with self.db.connect() as conn:
            cur = conn.cursor()
            cur.execute("SELECT COUNT(*) FROM supplier_profiles;")
            if cur.fetchone()[0] > 0:
                return

            suppliers = [
                ("宝武特钢集团", "SUP-1001", "合金结构钢棒材", "马经理", "2024-03-12", "A级（免检候选）"),
                ("兴澄特钢", "SUP-1002", "合金结构钢棒材", "黄经理", "2024-09-20", "A级"),
                ("华东精密铸造厂", "SUP-2001", "球墨铸铁毛坯件", "钱工", "2025-01-08", "B级（加严检验）"),
                ("深南电路股份", "SUP-3001", "控制板PCB组件", "林工", "2025-06-15", "A级"),
            ]
            cur.executemany("INSERT INTO supplier_profiles VALUES (?, ?, ?, ?, ?, ?);", suppliers)

            today = datetime.now()
            gauges = [
                ("GA-001", "数显外径千分尺", "Mitutoyo 293-240", "0-25mm", "0.001mm", "精加工一线", "陈师傅", 180,
                 (today - timedelta(days=60)).strftime("%Y-%m-%d"), "市计量测试研究院", "在用"),
                ("GA-002", "洛氏硬度计", "HR-150A", "20-70HRC", "0.5HRC", "热处理检测室", "赵敏", 365,
                 (today - timedelta(days=356)).strftime("%Y-%m-%d"), "省计量科学研究院", "在用"),
                ("GA-003", "三坐标测量机CMM", "Hexagon Global S", "700×1000×660mm", "0.0001mm", "计量中心", "周工", 365,
                 (today - timedelta(days=120)).strftime("%Y-%m-%d"), "设备原厂服务", "在用"),
                ("GA-004", "程控耐压测试仪", "CS9950ECI", "0-5kV / 0-20mA", "0.01mA", "总装二线", "孙工", 180,
                 (today - timedelta(days=195)).strftime("%Y-%m-%d"), "市计量测试研究院", "在用"),
                ("GA-005", "在线气动量仪", "Marposs E9066", "±0.05mm", "0.0005mm", "精加工二线", "刘师傅", 90,
                 (today - timedelta(days=30)).strftime("%Y-%m-%d"), "厂内计量室", "在用"),
                ("GA-006", "数显游标卡尺", "Mitutoyo 500-196", "0-150mm", "0.01mm", "来料检验区", "赵敏", 180,
                 (today - timedelta(days=400)).strftime("%Y-%m-%d"), "厂内计量室", "封存"),
            ]
            cur.executemany("INSERT INTO gauge_instruments VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);", gauges)

            calibs = [(g[0], g[8], "合格", f"JL-{g[8].replace('-', '')}-{g[0][-3:]}", "周工", "周期校准") for g in gauges]
            cur.executemany("""
                INSERT INTO gauge_calibrations (gauge_id, calib_date, calib_result, certificate_no, operator_name, remark)
                VALUES (?, ?, ?, ?, ?, ?);
            """, calibs)

            base = today - timedelta(days=6)
            defects = [
                ("BAT-20261125-02", "精加工一线", "外径尺寸超差", 18, "IPQC过程", 1),
                ("BAT-20261124-01", "精加工一线", "端面毛刺", 2, "IPQC过程", 0),
                ("BAT-20261127-04", "总装二线", "绝缘耐压不良", 3, "OQC出货", 3),
                ("BAT-20261128-05", "精加工二线", "外径尺寸超差", 1, "IPQC过程", 4),
                ("BAT-20261126-03", "来料检验区", "铸件砂眼气孔", 7, "IQC来料", 2),
                ("BAT-20261125-02", "精加工一线", "表面磕碰划伤", 5, "IPQC过程", 1),
                ("BAT-20261127-04", "总装二线", "线束插接松动", 4, "OQC出货", 3),
                ("BAT-20261128-05", "精加工二线", "表面磕碰划伤", 3, "IPQC过程", 4),
                ("BAT-20261126-03", "来料检验区", "铸件砂眼气孔", 4, "IQC来料", 2),
                ("BAT-20261124-01", "精加工一线", "硬度不均", 2, "IPQC过程", 0),
                ("BAT-20261127-04", "总装二线", "标签错贴漏贴", 1, "OQC出货", 3),
            ]
            rows = [(d[0], d[1], d[2], d[3], d[4], (base + timedelta(days=d[5], hours=9)).strftime("%Y-%m-%d %H:%M:%S"), "赵敏")
                    for d in defects]
            cur.executemany("""
                INSERT INTO defect_records (batch_no, line_code, defect_category, defect_qty, found_stage, record_time, recorder)
                VALUES (?, ?, ?, ?, ?, ?, ?);
            """, rows)
            conn.commit()

    # ==================== 供应商质量绩效评价 ====================

    def evaluate_suppliers(self) -> List[Dict[str, Any]]:
        """按供应商汇总批次合格率、PPM 与 NC 次数，计算加权综合评分并分级"""
        with self.db.connect() as conn:
            cur = conn.cursor()
            cur.execute("SELECT * FROM supplier_profiles ORDER BY supplier_code;")
            profiles = [dict(r) for r in cur.fetchall()]
            cur.execute("""
                SELECT b.supplier_name,
                       COUNT(*) AS batch_cnt,
                       SUM(CASE WHEN b.quality_status = '合格放行' THEN 1 ELSE 0 END) AS pass_batch_cnt,
                       SUM(b.batch_qty) AS total_qty,
                       SUM(b.defect_qty) AS total_defect
                FROM production_batches b
                GROUP BY b.supplier_name;
            """)
            batch_stats = {r["supplier_name"]: dict(r) for r in cur.fetchall()}
            cur.execute("""
                SELECT b.supplier_name, COUNT(n.nc_id) AS nc_cnt
                FROM nonconformance_orders n
                JOIN production_batches b ON n.batch_no = b.batch_no
                GROUP BY b.supplier_name;
            """)
            nc_stats = {r["supplier_name"]: r["nc_cnt"] for r in cur.fetchall()}

        results = []
        for p in profiles:
            st = batch_stats.get(p["supplier_name"], {})
            batch_cnt = int(st.get("batch_cnt") or 0)
            pass_cnt = int(st.get("pass_batch_cnt") or 0)
            total_qty = int(st.get("total_qty") or 0)
            total_defect = int(st.get("total_defect") or 0)
            nc_cnt = int(nc_stats.get(p["supplier_name"], 0))

            batch_rate = pass_cnt / batch_cnt * 100.0 if batch_cnt else 100.0
            ppm = total_defect / total_qty * 1_000_000 if total_qty else 0.0
            score = self.calc_supplier_score(batch_rate, ppm, nc_cnt)
            results.append({
                **p,
                "batch_cnt": batch_cnt,
                "pass_batch_cnt": pass_cnt,
                "batch_pass_rate": round(batch_rate, 1),
                "total_qty": total_qty,
                "total_defect": total_defect,
                "ppm": round(ppm, 0),
                "nc_cnt": nc_cnt,
                "score": score,
                "grade": self.grade_supplier(score),
            })
        results.sort(key=lambda x: x["score"], reverse=True)
        return results

    @staticmethod
    def calc_supplier_score(batch_rate: float, ppm: float, nc_cnt: int) -> float:
        """综合评分 = 批次合格率得分×50% + PPM得分×30% + NC得分×20%（满分100）"""
        batch_score = max(0.0, min(100.0, batch_rate))
        # PPM 得分：≤500PPM 满分，每增加 500PPM 扣 10 分
        ppm_score = max(0.0, 100.0 - max(0.0, ppm - 500.0) / 500.0 * 10.0)
        # NC 得分：每发生 1 次不合格评审扣 25 分
        nc_score = max(0.0, 100.0 - nc_cnt * 25.0)
        total = (batch_score * SUPPLIER_WEIGHT_BATCH + ppm_score * SUPPLIER_WEIGHT_PPM
                 + nc_score * SUPPLIER_WEIGHT_NC)
        return round(total, 1)

    @staticmethod
    def grade_supplier(score: float) -> str:
        """依据综合评分划分供应商等级"""
        if score >= 90:
            return "A级 优秀供方"
        if score >= 80:
            return "B级 合格供方"
        if score >= 70:
            return "C级 限期整改"
        return "D级 暂停供货"

    # ==================== 计量器具校准管理 ====================

    def list_gauges(self, only_warning: bool = False) -> List[Dict[str, Any]]:
        """查询计量器具台账，计算下次校准日期、剩余天数与有效状态"""
        with self.db.connect() as conn:
            cur = conn.cursor()
            cur.execute("SELECT * FROM gauge_instruments ORDER BY gauge_id;")
            rows = [dict(r) for r in cur.fetchall()]

        today = datetime.now().date()
        items = []
        for g in rows:
            last = datetime.strptime(g["last_calib_date"], "%Y-%m-%d").date()
            next_due = last + timedelta(days=int(g["calib_cycle_days"]))
            remain = (next_due - today).days
            g["next_due_date"] = next_due.strftime("%Y-%m-%d")
            g["remain_days"] = remain
            g["valid_status"] = self.judge_gauge_status(g["usage_status"], remain)
            if only_warning and g["valid_status"] not in ("即将到期", "已超期停用"):
                continue
            items.append(g)
        return items

    @staticmethod
    def judge_gauge_status(usage_status: str, remain_days: int) -> str:
        """判定计量器具有效状态"""
        if usage_status != "在用":
            return f"{usage_status}（不参与预警）"
        if remain_days < 0:
            return "已超期停用"
        if remain_days <= GAUGE_DUE_WARNING_DAYS:
            return "即将到期"
        return "有效"

    def register_calibration(self, gauge_id: str, calib_date: str, calib_result: str,
                             certificate_no: str, operator_name: str, remark: str = "") -> None:
        """登记一次校准结果：写入校准履历并刷新台账最近校准日期"""
        if calib_result not in ("合格", "降级使用", "不合格"):
            raise ValueError("校准结论必须为 合格 / 降级使用 / 不合格")
        datetime.strptime(calib_date, "%Y-%m-%d")
        with self.db.connect() as conn:
            cur = conn.cursor()
            cur.execute("SELECT 1 FROM gauge_instruments WHERE gauge_id = ?;", (gauge_id,))
            if not cur.fetchone():
                raise LookupError(f"计量器具 {gauge_id} 不存在")
            cur.execute("""
                INSERT INTO gauge_calibrations (gauge_id, calib_date, calib_result, certificate_no, operator_name, remark)
                VALUES (?, ?, ?, ?, ?, ?);
            """, (gauge_id, calib_date, calib_result, certificate_no, operator_name, remark))
            new_status = "报废" if calib_result == "不合格" else "在用"
            cur.execute("UPDATE gauge_instruments SET last_calib_date = ?, usage_status = ? WHERE gauge_id = ?;",
                        (calib_date, new_status, gauge_id))
            conn.commit()

    def list_calibration_history(self, gauge_id: Optional[str] = None) -> List[Dict[str, Any]]:
        """查询计量器具校准履历"""
        sql = """
            SELECT c.*, g.gauge_name FROM gauge_calibrations c
            JOIN gauge_instruments g ON c.gauge_id = g.gauge_id
        """
        params: List[Any] = []
        if gauge_id:
            sql += " WHERE c.gauge_id = ?"
            params.append(gauge_id)
        sql += " ORDER BY c.calib_date DESC, c.calib_id DESC;"
        with self.db.connect() as conn:
            cur = conn.cursor()
            cur.execute(sql, params)
            return [dict(r) for r in cur.fetchall()]

    # ==================== 缺陷柏拉图分析 ====================

    def pareto_analysis(self, line_code: Optional[str] = None, days: int = 30) -> Dict[str, Any]:
        """按缺陷类别统计不良数量，降序排列并计算累计占比，识别关键少数缺陷"""
        cutoff = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
        sql = """
            SELECT defect_category, SUM(defect_qty) AS qty, COUNT(*) AS occur_cnt
            FROM defect_records WHERE record_time >= ?
        """
        params: List[Any] = [cutoff]
        if line_code and line_code != "全部产线":
            sql += " AND line_code = ?"
            params.append(line_code)
        sql += " GROUP BY defect_category ORDER BY qty DESC;"

        with self.db.connect() as conn:
            cur = conn.cursor()
            cur.execute(sql, params)
            rows = [dict(r) for r in cur.fetchall()]
            cur.execute("SELECT DISTINCT line_code FROM defect_records ORDER BY line_code;")
            lines = [r["line_code"] for r in cur.fetchall()]

        total = sum(r["qty"] for r in rows)
        cumulative = 0
        items = []
        for r in rows:
            prev_cum_pct = cumulative / total * 100.0 if total else 0.0
            cumulative += r["qty"]
            cum_pct = cumulative / total * 100.0 if total else 0.0
            items.append({
                "defect_category": r["defect_category"],
                "qty": r["qty"],
                "occur_cnt": r["occur_cnt"],
                "percent": round(r["qty"] / total * 100.0, 1) if total else 0.0,
                "cum_percent": round(cum_pct, 1),
                # 累计占比进入 80% 之前（含跨越 80% 的那一项）的缺陷判定为关键少数
                "abc_class": "A类（关键少数）" if prev_cum_pct < PARETO_VITAL_FEW_PERCENT else
                             ("B类（次要）" if prev_cum_pct < 95.0 else "C类（一般）"),
            })
        return {"total_qty": total, "lines": lines, "items": items}

    def add_defect_record(self, batch_no: str, line_code: str, category: str, qty: int,
                          stage: str, recorder: str) -> None:
        """登记一条不良缺陷记录"""
        if qty <= 0:
            raise ValueError("不良数量必须大于 0")
        with self.db.connect() as conn:
            conn.execute("""
                INSERT INTO defect_records (batch_no, line_code, defect_category, defect_qty, found_stage, record_time, recorder)
                VALUES (?, ?, ?, ?, ?, ?, ?);
            """, (batch_no, line_code, category, qty, stage, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), recorder))
            conn.commit()
