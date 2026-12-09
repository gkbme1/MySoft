/**
 * 软件名称：车间生产排程与线边物料协同软件 V1.0
 * 模块名称：设备停机管理、OEE综合效率核算与物料主数据/BOM维护服务 (mom_equipment.js)
 * 版权声明：Copyright (c) 2026 李贵书 版权所有
 * 功能描述：实现产线工作中心停机事件登记与恢复闭环、按停机原因分类的损失时间统计、
 *           基于班次产出的设备综合效率(OEE = 时间开动率 × 性能开动率 × 合格品率)核算，
 *           以及物料主数据新增/安全库存调整、BOM结构行新增删除与循环引用校验。
 */

const DOWNTIME_REASONS = ["设备故障", "换型调整", "待料停线", "质量异常", "计划保养", "其他"];
const MAT_TYPES = ["成品(FG)", "半成品(SFG)", "原材料(RAW)", "紧固件(STD)"];

// OEE 世界级水平参考值与本厂考核目标
const OEE_WORLD_CLASS = 85.0;
const OEE_TARGET = 75.0;

function formatDateTime(d) {
  const p = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
}

function formatDate(d) {
  return formatDateTime(d).slice(0, 10);
}

function minutesBetween(startStr, endStr) {
  const s = new Date(startStr.replace(" ", "T"));
  const e = new Date(endStr.replace(" ", "T"));
  return Math.max(0, Math.round((e - s) / 60000));
}

class MomEquipmentService {
  constructor(db, engine) {
    this.db = db;
    this.engine = engine;
  }

  // ==================== 数据结构初始化 ====================

  async init() {
    // 9. 工作中心停机事件记录表
    await this.db.run(`
      CREATE TABLE IF NOT EXISTS equipment_downtime (
        dt_id TEXT PRIMARY KEY,
        wc_code TEXT NOT NULL,
        reason_category TEXT NOT NULL,    -- 设备故障 / 换型调整 / 待料停线 / 质量异常 / 计划保养 / 其他
        description TEXT NOT NULL,
        start_time TEXT NOT NULL,
        end_time TEXT DEFAULT '',
        duration_min INTEGER DEFAULT 0,
        reporter TEXT NOT NULL,
        dt_status TEXT DEFAULT '停机中',   -- 停机中 / 已恢复
        FOREIGN KEY (wc_code) REFERENCES work_centers(wc_code)
      );
    `);

    // 10. 工作中心班次产出记录表（OEE 核算数据源）
    await this.db.run(`
      CREATE TABLE IF NOT EXISTS wc_shift_outputs (
        output_id INTEGER PRIMARY KEY AUTOINCREMENT,
        wc_code TEXT NOT NULL,
        shift_date TEXT NOT NULL,
        shift_name TEXT NOT NULL,         -- 白班 / 夜班
        planned_min INTEGER NOT NULL,     -- 计划生产时间（分钟）
        good_qty INTEGER NOT NULL,        -- 合格品数量
        defect_qty INTEGER NOT NULL,      -- 不良品数量
        recorder TEXT NOT NULL,
        UNIQUE (wc_code, shift_date, shift_name),
        FOREIGN KEY (wc_code) REFERENCES work_centers(wc_code)
      );
    `);
    await this._seed();
  }

  async _seed() {
    const row = await this.db.get("SELECT COUNT(*) AS cnt FROM wc_shift_outputs;");
    if (row && row.cnt > 0) return;

    const wcs = await this.db.all("SELECT * FROM work_centers ORDER BY wc_code;");
    const today = new Date();
    today.setHours(0, 0, 0, 0);
    // 采用确定性伪随机序列，保证每次初始化的演示数据一致
    let seed = 20261130;
    const rand = () => {
      seed = (seed * 9301 + 49297) % 233280;
      return seed / 233280;
    };

    let dtSeq = 1;
    for (let d = 7; d >= 1; d--) {
      const day = new Date(today.getTime() - d * 86400000);
      const dayStr = formatDate(day);
      for (const wc of wcs) {
        for (const shift of ["白班", "夜班"]) {
          const planned = 480;
          // 生成当班停机事件（约 45% 概率）
          let downMin = 0;
          if (rand() < 0.45) {
            const reason = DOWNTIME_REASONS[Math.floor(rand() * 5)];
            downMin = 15 + Math.floor(rand() * 55);
            const startHour = shift === "白班" ? 9 + Math.floor(rand() * 6) : 21 + Math.floor(rand() * 2);
            const start = new Date(day.getTime() + startHour * 3600000 + Math.floor(rand() * 50) * 60000);
            const end = new Date(start.getTime() + downMin * 60000);
            await this.db.run(
              "INSERT INTO equipment_downtime VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);",
              [
                `DT-${dayStr.replace(/-/g, "")}-${String(dtSeq++).padStart(2, "0")}`,
                wc.wc_code, reason, this._describe(reason, wc.wc_name),
                formatDateTime(start), formatDateTime(end), downMin, "陈班长", "已恢复"
              ]
            );
          }
          const runMin = planned - downMin;
          const perf = 0.82 + rand() * 0.14;
          const total = Math.floor((runMin * 60 / wc.std_cycle_sec) * perf);
          const defect = Math.round(total * (0.004 + rand() * 0.02));
          await this.db.run(
            `INSERT INTO wc_shift_outputs (wc_code, shift_date, shift_name, planned_min, good_qty, defect_qty, recorder)
             VALUES (?, ?, ?, ?, ?, ?, ?);`,
            [wc.wc_code, dayStr, shift, planned, total - defect, defect, "陈班长"]
          );
        }
      }
    }

    // 当前仍在停机中的事件，用于演示停机恢复闭环
    const nowStart = new Date(Date.now() - 25 * 60000);
    await this.db.run(
      "INSERT INTO equipment_downtime VALUES (?, ?, ?, ?, ?, '', 0, ?, '停机中');",
      [`DT-${formatDate(new Date()).replace(/-/g, "")}-${String(dtSeq).padStart(2, "0")}`, "WC-ASM-02",
        "待料停线", "OP20 气密试验工位 RAW-103 密封圈缺料，等待仓库配送", formatDateTime(nowStart), "陈班长"]
    );
  }

  _describe(reason, wcName) {
    const map = {
      "设备故障": `${wcName} 拧紧轴伺服报警，维修更换编码器线缆`,
      "换型调整": `${wcName} 产品切换，更换工装夹具并首件确认`,
      "待料停线": `${wcName} 线边储位缺料，等待看板补料配送`,
      "质量异常": `${wcName} 巡检发现尺寸异常，停线排查`,
      "计划保养": `${wcName} 执行TPM周保养与点检`
    };
    return map[reason] || `${wcName} 其他原因停机`;
  }

  // ==================== 停机事件管理 ====================

  async listDowntime(days = 7) {
    const cutoff = formatDateTime(new Date(Date.now() - days * 86400000));
    const items = await this.db.all(
      `SELECT d.*, wc.wc_name FROM equipment_downtime d
       JOIN work_centers wc ON d.wc_code = wc.wc_code
       WHERE d.start_time >= ? OR d.dt_status = '停机中'
       ORDER BY d.start_time DESC;`,
      [cutoff]
    );
    // 停机中的事件按当前时间实时计算已持续时长
    const nowStr = formatDateTime(new Date());
    for (const it of items) {
      if (it.dt_status === "停机中") it.duration_min = minutesBetween(it.start_time, nowStr);
    }
    const byReason = {};
    for (const it of items) {
      byReason[it.reason_category] = (byReason[it.reason_category] || 0) + it.duration_min;
    }
    const reasonStats = Object.entries(byReason)
      .map(([reason, minutes]) => ({ reason, minutes }))
      .sort((a, b) => b.minutes - a.minutes);
    return {
      reasons: DOWNTIME_REASONS,
      total_minutes: items.reduce((s, i) => s + i.duration_min, 0),
      active_count: items.filter((i) => i.dt_status === "停机中").length,
      reason_stats: reasonStats,
      items
    };
  }

  async reportDowntime({ wc_code, reason_category, description, start_time, reporter }) {
    if (!DOWNTIME_REASONS.includes(reason_category)) {
      throw new Error(`停机原因必须为：${DOWNTIME_REASONS.join(" / ")}`);
    }
    const wc = await this.db.get("SELECT * FROM work_centers WHERE wc_code = ?;", [wc_code]);
    if (!wc) throw new Error("工作中心不存在");
    const active = await this.db.get(
      "SELECT dt_id FROM equipment_downtime WHERE wc_code = ? AND dt_status = '停机中';", [wc_code]
    );
    if (active) throw new Error(`该产线已存在未恢复的停机事件 ${active.dt_id}`);

    const start = start_time || formatDateTime(new Date());
    const cnt = await this.db.get("SELECT COUNT(*) AS cnt FROM equipment_downtime;");
    const dtId = `DT-${start.slice(0, 10).replace(/-/g, "")}-${String(cnt.cnt + 1).padStart(2, "0")}`;
    await this.db.run(
      "INSERT INTO equipment_downtime VALUES (?, ?, ?, ?, ?, '', 0, ?, '停机中');",
      [dtId, wc_code, reason_category, description, start, reporter]
    );
    await this.db.run("UPDATE work_centers SET status = '停机' WHERE wc_code = ?;", [wc_code]);
    return dtId;
  }

  async recoverDowntime(dtId) {
    const dt = await this.db.get("SELECT * FROM equipment_downtime WHERE dt_id = ?;", [dtId]);
    if (!dt) throw new Error("停机单号不存在");
    if (dt.dt_status === "已恢复") throw new Error("该停机事件已恢复，无需重复操作");
    const endStr = formatDateTime(new Date());
    const duration = minutesBetween(dt.start_time, endStr);
    await this.db.run(
      "UPDATE equipment_downtime SET end_time = ?, duration_min = ?, dt_status = '已恢复' WHERE dt_id = ?;",
      [endStr, duration, dtId]
    );
    await this.db.run("UPDATE work_centers SET status = '运行中' WHERE wc_code = ?;", [dt.wc_code]);
    return { dt_id: dtId, duration_min: duration };
  }

  // ==================== OEE 设备综合效率核算 ====================

  async calculateOee(days = 7) {
    const today = new Date();
    today.setHours(0, 0, 0, 0);
    const startDate = formatDate(new Date(today.getTime() - days * 86400000));
    const wcs = await this.db.all("SELECT * FROM work_centers ORDER BY wc_code;");
    const results = [];
    const daily = {};

    for (const wc of wcs) {
      const outs = await this.db.all(
        "SELECT * FROM wc_shift_outputs WHERE wc_code = ? AND shift_date >= ? ORDER BY shift_date;",
        [wc.wc_code, startDate]
      );
      const downs = await this.db.all(
        `SELECT substr(start_time, 1, 10) AS day_str, SUM(duration_min) AS minutes
         FROM equipment_downtime
         WHERE wc_code = ? AND start_time >= ? AND dt_status = '已恢复'
         GROUP BY day_str;`,
        [wc.wc_code, startDate]
      );
      const downMap = Object.fromEntries(downs.map((d) => [d.day_str, d.minutes]));

      let planned = 0, good = 0, defect = 0, downtime = 0;
      const dayAgg = {};
      for (const o of outs) {
        planned += o.planned_min;
        good += o.good_qty;
        defect += o.defect_qty;
        const agg = dayAgg[o.shift_date] || (dayAgg[o.shift_date] = { planned: 0, good: 0, defect: 0 });
        agg.planned += o.planned_min;
        agg.good += o.good_qty;
        agg.defect += o.defect_qty;
      }
      for (const day of Object.keys(dayAgg)) downtime += downMap[day] || 0;

      const metrics = this._oeeMetrics(planned, downtime, good, defect, wc.std_cycle_sec);
      results.push({
        wc_code: wc.wc_code,
        wc_name: wc.wc_name,
        wc_status: wc.status,
        std_cycle_sec: wc.std_cycle_sec,
        planned_min: planned,
        downtime_min: downtime,
        good_qty: good,
        defect_qty: defect,
        ...metrics,
        level: metrics.oee >= OEE_WORLD_CLASS ? "世界级" : (metrics.oee >= OEE_TARGET ? "达标" : "待改善")
      });

      for (const [day, agg] of Object.entries(dayAgg)) {
        const m = this._oeeMetrics(agg.planned, downMap[day] || 0, agg.good, agg.defect, wc.std_cycle_sec);
        (daily[day] || (daily[day] = {}))[wc.wc_code] = m.oee;
      }
    }

    const dates = Object.keys(daily).sort();
    return {
      days,
      target: OEE_TARGET,
      world_class: OEE_WORLD_CLASS,
      items: results,
      daily: {
        dates,
        series: wcs.map((wc) => ({
          wc_code: wc.wc_code,
          wc_name: wc.wc_name,
          values: dates.map((d) => daily[d][wc.wc_code] ?? 0)
        }))
      }
    };
  }

  _oeeMetrics(plannedMin, downtimeMin, goodQty, defectQty, cycleSec) {
    const runMin = Math.max(0, plannedMin - downtimeMin);
    const totalQty = goodQty + defectQty;
    const availability = plannedMin > 0 ? runMin / plannedMin : 0;
    const performance = runMin > 0 ? Math.min(1, (totalQty * cycleSec / 60) / runMin) : 0;
    const quality = totalQty > 0 ? goodQty / totalQty : 0;
    const pct = (v) => Number((v * 100).toFixed(1));
    return {
      run_min: runMin,
      availability: pct(availability),
      performance: pct(performance),
      quality: pct(quality),
      oee: pct(availability * performance * quality)
    };
  }

  async recordShiftOutput({ wc_code, shift_date, shift_name, planned_min, good_qty, defect_qty, recorder }) {
    if (!["白班", "夜班"].includes(shift_name)) throw new Error("班次必须为 白班 或 夜班");
    if (Number(planned_min) <= 0) throw new Error("计划生产时间必须大于 0");
    await this.db.run(
      `INSERT INTO wc_shift_outputs (wc_code, shift_date, shift_name, planned_min, good_qty, defect_qty, recorder)
       VALUES (?, ?, ?, ?, ?, ?, ?)
       ON CONFLICT(wc_code, shift_date, shift_name) DO UPDATE SET
         planned_min = excluded.planned_min, good_qty = excluded.good_qty,
         defect_qty = excluded.defect_qty, recorder = excluded.recorder;`,
      [wc_code, shift_date, shift_name, Number(planned_min), Number(good_qty), Number(defect_qty), recorder]
    );
  }

  // ==================== 物料主数据与 BOM 维护 ====================

  async listMaterials() {
    const items = await this.db.all(`
      SELECT m.*,
             (SELECT COUNT(*) FROM mdm_bom b WHERE b.parent_code = m.mat_code) AS child_cnt,
             (SELECT COUNT(*) FROM mdm_bom b WHERE b.child_code = m.mat_code) AS used_cnt,
             (SELECT COALESCE(SUM(i.on_hand_qty), 0) FROM lineside_inventory i WHERE i.mat_code = m.mat_code) AS lineside_qty
      FROM mdm_materials m ORDER BY m.mat_type, m.mat_code;
    `);
    return { mat_types: MAT_TYPES, items };
  }

  async createMaterial({ mat_code, mat_name, mat_spec, mat_type, unit, safety_stock, lead_time_min }) {
    if (!/^[A-Z]{2,4}-\d{3,4}$/.test(mat_code || "")) {
      throw new Error("物料编码格式应为 2~4 位大写字母 + '-' + 3~4 位数字，如 RAW-104");
    }
    if (!MAT_TYPES.includes(mat_type)) throw new Error("物料类型不合法");
    const exists = await this.db.get("SELECT 1 AS ok FROM mdm_materials WHERE mat_code = ?;", [mat_code]);
    if (exists) throw new Error(`物料编码 ${mat_code} 已存在`);
    await this.db.run("INSERT INTO mdm_materials VALUES (?, ?, ?, ?, ?, ?, ?);",
      [mat_code, mat_name, mat_spec, mat_type, unit, Number(safety_stock), Number(lead_time_min || 30)]);
  }

  async updateSafetyStock(matCode, safetyStock, leadTimeMin) {
    const r = await this.db.run(
      "UPDATE mdm_materials SET safety_stock = ?, lead_time_min = ? WHERE mat_code = ?;",
      [Number(safetyStock), Number(leadTimeMin), matCode]
    );
    if (r.changes === 0) throw new Error("物料编码不存在");
  }

  async listBomLines(parentCode) {
    return this.db.all(
      `SELECT b.*, p.mat_name AS parent_name, c.mat_name AS child_name, c.unit
       FROM mdm_bom b
       JOIN mdm_materials p ON b.parent_code = p.mat_code
       JOIN mdm_materials c ON b.child_code = c.mat_code
       WHERE (? = '' OR b.parent_code = ?)
       ORDER BY b.parent_code, b.bom_id;`,
      [parentCode || "", parentCode || ""]
    );
  }

  async addBomLine({ parent_code, child_code, qty_per_unit, scrap_rate, process_step }) {
    if (parent_code === child_code) throw new Error("父项与子项物料不能相同");
    const parent = await this.db.get("SELECT mat_type FROM mdm_materials WHERE mat_code = ?;", [parent_code]);
    const child = await this.db.get("SELECT mat_type FROM mdm_materials WHERE mat_code = ?;", [child_code]);
    if (!parent || !child) throw new Error("父项或子项物料编码不存在");
    if (!["成品(FG)", "半成品(SFG)"].includes(parent.mat_type)) throw new Error("只有成品或半成品可以作为 BOM 父项");
    const dup = await this.db.get(
      "SELECT bom_id FROM mdm_bom WHERE parent_code = ? AND child_code = ? AND process_step = ?;",
      [parent_code, child_code, process_step]
    );
    if (dup) throw new Error("同一工序下该子项已存在于 BOM 中");
    const scrap = Number(scrap_rate);
    if (scrap < 0 || scrap >= 0.5) throw new Error("工艺损耗率应在 0 ~ 0.5 之间");

    const res = await this.db.run(
      "INSERT INTO mdm_bom (parent_code, child_code, qty_per_unit, scrap_rate, process_step) VALUES (?, ?, ?, ?, ?);",
      [parent_code, child_code, Number(qty_per_unit), scrap, process_step]
    );
    // 新增后立即进行全树展开，若产生循环引用则回滚该行
    try {
      await this.engine.expandBomTree(parent_code, 1, 1);
    } catch (err) {
      await this.db.run("DELETE FROM mdm_bom WHERE bom_id = ?;", [res.lastID]);
      throw new Error(`BOM 校验失败已回滚：${err.message}`);
    }
    return res.lastID;
  }

  async deleteBomLine(bomId) {
    const r = await this.db.run("DELETE FROM mdm_bom WHERE bom_id = ?;", [Number(bomId)]);
    if (r.changes === 0) throw new Error("BOM 行不存在");
  }
}

module.exports = { MomEquipmentService, DOWNTIME_REASONS, MAT_TYPES };
