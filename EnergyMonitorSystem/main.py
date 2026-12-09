# -*- coding: utf-8 -*-
"""
软件名称：工厂综合能源监测与能效分析系统 V1.0
模块名称：Web服务主控与RESTful API接口层 (main.py)
版权声明：Copyright (c) 2026 李贵书 版权所有
功能描述：提供用户认证、能源驾驶舱总览、多介质实时监测、表计台账增删改查、
          尖峰平谷电费核算、车间单耗对标、告警工单闭环及CSV数据报表导出接口。
"""

import os
import csv
import io
from datetime import datetime
from typing import Optional
from fastapi import FastAPI, HTTPException, Query
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field
import uvicorn

from models import DatabaseManager
from energy_engine import EnergyAnalyticsEngine

APP_TITLE = "工厂综合能源监测与能效分析系统"
APP_VERSION = "V1.0"
APP_AUTHOR = "李贵书"

app = FastAPI(title=APP_TITLE, version=APP_VERSION)
db_manager = DatabaseManager()
analytics_engine = EnergyAnalyticsEngine(db_manager)

STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
os.makedirs(STATIC_DIR, exist_ok=True)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


# ==================== 请求数据模型定义 ====================

class LoginRequest(BaseModel):
    username: str = Field(..., min_length=2, max_length=32)
    password: str = Field(..., min_length=4, max_length=64)


class MeterCreateRequest(BaseModel):
    meter_id: str = Field(..., min_length=3, max_length=24)
    meter_name: str = Field(..., min_length=2, max_length=64)
    medium_code: str
    workshop_id: str
    install_location: str
    protocol_type: str = "Modbus-TCP"
    ct_ratio: int = Field(default=1, ge=1, le=2000)
    rated_power: float = Field(..., gt=0)


class MeterStatusUpdate(BaseModel):
    online_status: int = Field(..., ge=0, le=2)


class AlarmAckRequest(BaseModel):
    ack_status: int = Field(..., ge=1, le=2)
    handler_remark: str = Field(..., min_length=2, max_length=200)


class ProjectCreateRequest(BaseModel):
    project_id: str
    project_name: str
    workshop_id: str
    medium_code: str
    invest_amount: float = Field(..., gt=0)
    est_annual_save_tce: float = Field(..., gt=0)
    est_annual_save_rmb: float = Field(..., gt=0)
    start_date: str
    project_status: str = "实施调试"


# ==================== 页面与系统元数据接口 ====================

@app.get("/")
async def serve_index():
    """返回系统主前端页面"""
    index_path = os.path.join(STATIC_DIR, "index.html")
    if not os.path.exists(index_path):
        return {"message": f"{APP_TITLE} {APP_VERSION} 后端服务已启动，请确保 static/index.html 已放置。"}
    return FileResponse(index_path)


@app.get("/api/system/about")
async def get_system_about():
    """获取软件著作权登记一致的软件名称、版本号及运行环境元数据"""
    return {
        "software_name": APP_TITLE,
        "version": APP_VERSION,
        "full_title": f"{APP_TITLE} {APP_VERSION}",
        "developer": APP_AUTHOR,
        "architecture": "Python FastAPI + SQLite + HTML5/ECharts",
        "standard_ref": "GB/T 2589-2020 综合能耗计算通则 / GB/T 23331 能源管理体系",
        "server_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }


@app.post("/api/auth/login")
async def user_login(payload: LoginRequest):
    """操作员身份校验接口"""
    with db_manager.get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT user_id, username, real_name, department, role_name FROM sys_users WHERE username = ? AND password_hash = ? AND status = 1;",
            (payload.username, payload.password)
        )
        user = cursor.fetchone()
        if not user:
            raise HTTPException(status_code=401, detail="账号或密码错误，请核对后重试")

        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cursor.execute("UPDATE sys_users SET last_login = ? WHERE user_id = ?;", (now_str, user["user_id"]))
        conn.commit()
        return {
            "status": "success",
            "user": dict(user),
            "login_time": now_str,
        }


# ==================== 核心能源分析与监控 API ====================

@app.get("/api/dashboard/kpi")
async def api_dashboard_kpi(days: int = Query(default=1, ge=1, le=30)):
    """获取能源驾驶舱核心 KPI 汇总"""
    return analytics_engine.calculate_kpi_overview(days=days)


@app.get("/api/dashboard/trend")
async def api_dashboard_trend(
    hours: int = Query(default=24, ge=6, le=168),
    medium_code: str = Query(default="ALL")
):
    """获取多介质或综合折标煤逐小时负荷曲线"""
    return analytics_engine.get_hourly_trend(hours=hours, medium_code=medium_code)


@app.get("/api/analysis/tou")
async def api_tou_analysis(days: int = Query(default=7, ge=1, le=30)):
    """获取尖峰平谷分时电费与用电占比分析"""
    return analytics_engine.analyze_tou_electricity(days=days)


@app.get("/api/analysis/workshops")
async def api_workshop_efficiency(days: int = Query(default=7, ge=1, le=30)):
    """获取各生产车间单耗指标对标分析"""
    return {"items": analytics_engine.analyze_workshop_efficiency(days=days)}


@app.post("/api/realtime/poll")
async def api_trigger_poll():
    """手动或定时触发全厂表计实时数据采集仿真"""
    return analytics_engine.simulate_realtime_tick()


# ==================== 智能表计台账与实时监测数据 ====================

@app.get("/api/meters")
async def api_list_meters(medium_code: Optional[str] = None, workshop_id: Optional[str] = None):
    """查询智能计量表计台账及最新一条实时采集读数"""
    with db_manager.get_connection() as conn:
        cursor = conn.cursor()
        sql = """
            SELECT m.*, med.medium_name, med.unit, ws.workshop_name,
                   (SELECT instant_power FROM energy_readings r WHERE r.meter_id = m.meter_id ORDER BY r.reading_id DESC LIMIT 1) AS latest_power,
                   (SELECT cumulative_value FROM energy_readings r WHERE r.meter_id = m.meter_id ORDER BY r.reading_id DESC LIMIT 1) AS latest_cumulative,
                   (SELECT power_factor FROM energy_readings r WHERE r.meter_id = m.meter_id ORDER BY r.reading_id DESC LIMIT 1) AS latest_pf,
                   (SELECT pressure_mpa FROM energy_readings r WHERE r.meter_id = m.meter_id ORDER BY r.reading_id DESC LIMIT 1) AS latest_pressure
            FROM energy_meters m
            JOIN energy_mediums med ON m.medium_code = med.medium_code
            JOIN factory_workshops ws ON m.workshop_id = ws.workshop_id
            WHERE 1=1
        """
        params = []
        if medium_code and medium_code != "ALL":
            sql += " AND m.medium_code = ?"
            params.append(medium_code)
        if workshop_id and workshop_id != "ALL":
            sql += " AND m.workshop_id = ?"
            params.append(workshop_id)
        sql += " ORDER BY m.meter_id ASC;"

        cursor.execute(sql, params)
        rows = [dict(r) for r in cursor.fetchall()]
        return {"total": len(rows), "items": rows}


@app.post("/api/meters")
async def api_create_meter(payload: MeterCreateRequest):
    """新增计量表计节点"""
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with db_manager.get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT 1 FROM energy_meters WHERE meter_id = ?;", (payload.meter_id,))
        if cursor.fetchone():
            raise HTTPException(status_code=400, detail=f"表计编号 {payload.meter_id} 已存在")

        cursor.execute("""
            INSERT INTO energy_meters (
                meter_id, meter_name, medium_code, workshop_id, install_location,
                protocol_type, ct_ratio, rated_power, online_status, last_comm_time
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?);
        """, (
            payload.meter_id, payload.meter_name, payload.medium_code, payload.workshop_id,
            payload.install_location, payload.protocol_type, payload.ct_ratio,
            payload.rated_power, now_str
        ))

        # 写入初始基线读数
        cursor.execute("""
            INSERT INTO energy_readings (
                meter_id, record_time, instant_power, delta_consumption,
                cumulative_value, power_factor, pressure_mpa, temperature_c
            ) VALUES (?, ?, ?, ?, 1000.0, 0.96, 0.72, 26.5);
        """, (payload.meter_id, now_str, round(payload.rated_power * 0.6, 2), round(payload.rated_power * 0.15, 2)))
        conn.commit()
    return {"status": "success", "meter_id": payload.meter_id}


@app.patch("/api/meters/{meter_id}/status")
async def api_update_meter_status(meter_id: str, payload: MeterStatusUpdate):
    """切换表计运行/离线/检修状态"""
    with db_manager.get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("UPDATE energy_meters SET online_status = ? WHERE meter_id = ?;", (payload.online_status, meter_id))
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="未找到指定表计")
        conn.commit()
    return {"status": "success", "meter_id": meter_id, "online_status": payload.online_status}


# ==================== 告警中心与节能技改项目管理 ====================

@app.get("/api/alarms")
async def api_list_alarms(ack_status: Optional[int] = None):
    """查询能耗异常与越限告警列表"""
    with db_manager.get_connection() as conn:
        cursor = conn.cursor()
        sql = """
            SELECT a.*, m.meter_name, m.medium_code, ws.workshop_name
            FROM energy_alarms a
            JOIN energy_meters m ON a.meter_id = m.meter_id
            JOIN factory_workshops ws ON a.workshop_id = ws.workshop_id
        """
        params = []
        if ack_status is not None and ack_status >= 0:
            sql += " WHERE a.ack_status = ?"
            params.append(ack_status)
        sql += " ORDER BY a.trigger_time DESC;"
        cursor.execute(sql, params)
        return {"items": [dict(r) for r in cursor.fetchall()]}


@app.post("/api/alarms/{alarm_id}/ack")
async def api_ack_alarm(alarm_id: str, payload: AlarmAckRequest):
    """确认或闭环处置告警工单"""
    with db_manager.get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE energy_alarms SET ack_status = ?, handler_remark = ? WHERE alarm_id = ?;",
            (payload.ack_status, payload.handler_remark, alarm_id)
        )
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="告警单号不存在")
        conn.commit()
    return {"status": "success", "alarm_id": alarm_id}


@app.get("/api/projects")
async def api_list_projects():
    """查询节能技改项目库与投资回收期评估"""
    with db_manager.get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT p.*, ws.workshop_name, med.medium_name
            FROM saving_projects p
            JOIN factory_workshops ws ON p.workshop_id = ws.workshop_id
            JOIN energy_mediums med ON p.medium_code = med.medium_code
            ORDER BY p.start_date DESC;
        """)
        rows = []
        for r in cursor.fetchall():
            item = dict(r)
            item["payback_years"] = round(item["invest_amount"] / item["est_annual_save_rmb"], 2) if item["est_annual_save_rmb"] > 0 else 0.0
            rows.append(item)
        return {"items": rows}


@app.post("/api/projects")
async def api_create_project(payload: ProjectCreateRequest):
    """新增节能改造评估项目"""
    with db_manager.get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO saving_projects VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
        """, (
            payload.project_id, payload.project_name, payload.workshop_id,
            payload.medium_code, payload.invest_amount, payload.est_annual_save_tce,
            payload.est_annual_save_rmb, payload.start_date, payload.project_status
        ))
        conn.commit()
    return {"status": "success", "project_id": payload.project_id}


@app.get("/api/export/report")
async def api_export_csv():
    """导出车间能效对标与多介质能耗核算 CSV 报表"""
    efficiency_list = analytics_engine.analyze_workshop_efficiency(days=7)
    output = io.StringIO()
    output.write("\ufeff")  # 写入 UTF-8 BOM 方便 Excel 直接打开不乱码
    writer = csv.writer(output)
    writer.writerow(["车间编号", "车间名称", "工艺类型", "责任人", "近7日综合能耗(tce)", "合格产量", "实际单耗(kgce/单位)", "目标单耗(kgce/单位)", "偏差率(%)", "考核结论"])
    for item in efficiency_list:
        writer.writerow([
            item["workshop_id"], item["workshop_name"], item["process_type"], item["manager_name"],
            item["total_tce_tons"], item["qualified_output"], item["actual_unit_energy"],
            item["target_unit_energy"], item["deviation_percent"], item["status"]
        ])
    output.seek(0)
    filename = f"energy_efficiency_report_{datetime.now().strftime('%Y%m%d')}.csv"
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )


if __name__ == "__main__":
    print(f"============================================================")
    print(f"  启动 {APP_TITLE} {APP_VERSION}")
    print(f"  本地访问地址: http://127.0.0.1:8001")
    print(f"  默认登录账号: admin / admin123")
    print(f"============================================================")
    uvicorn.run(app, host="127.0.0.1", port=8001)