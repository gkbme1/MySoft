/**
 * 软件名称：车间生产排程与线边物料协同软件 V1.0
 * 模块名称：制造执行数据库持久层与基础主数据初始化模块 (mom_db.js)
 * 版权声明：Copyright (c) 2026 李贵书 版权所有
 * 功能描述：封装SQLite异步操作接口，初始化物料主数据、多层级产品BOM结构、
 *           产线工作中心产能台账、生产工单队列、线边库库存批次及物料拉动需求单。
 */

const path = require("path");
const { DatabaseSync } = require("node:sqlite");

const DB_FILE = path.join(__dirname, "workshop_mom_v1.db");

class MomDatabase {
  constructor(dbPath = DB_FILE) {
    this.db = new DatabaseSync(dbPath);
  }

  async run(sql, params = []) {
    const stmt = this.db.prepare(sql);
    const info = stmt.run(...params);
    return { lastID: Number(info.lastInsertRowid), changes: info.changes };
  }

  async get(sql, params = []) {
    const stmt = this.db.prepare(sql);
    return stmt.get(...params);
  }

  async all(sql, params = []) {
    const stmt = this.db.prepare(sql);
    return stmt.all(...params);
  }
async init() {
    // 1. 车间操作员表
    await this.run(`
      CREATE TABLE IF NOT EXISTS mom_users (
        user_id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE NOT NULL,
        password TEXT NOT NULL,
        real_name TEXT NOT NULL,
        role_name TEXT NOT NULL,
        shift_group TEXT NOT NULL
      );
    `);

    // 2. 物料主数据表 (成品/半成品/原材料/标准件)
    await this.run(`
      CREATE TABLE IF NOT EXISTS mdm_materials (
        mat_code TEXT PRIMARY KEY,
        mat_name TEXT NOT NULL,
        mat_spec TEXT NOT NULL,
        mat_type TEXT NOT NULL,          -- 成品(FG) / 半成品(SFG) / 原材料(RAW) / 紧固件(STD)
        unit TEXT NOT NULL,
        safety_stock REAL NOT NULL,      -- 线边库安全库存阈值
        lead_time_min INTEGER DEFAULT 30 -- 仓库配送响应时间(分钟)
      );
    `);

    // 3. 多层级产品物料清单 (BOM) 表
    await this.run(`
      CREATE TABLE IF NOT EXISTS mdm_bom (
        bom_id INTEGER PRIMARY KEY AUTOINCREMENT,
        parent_code TEXT NOT NULL,
        child_code TEXT NOT NULL,
        qty_per_unit REAL NOT NULL,
        scrap_rate REAL DEFAULT 0.0,     -- 工艺损耗率 (如 0.02 表示 2%)
        process_step TEXT NOT NULL,      -- 投料所属工序
        FOREIGN KEY (parent_code) REFERENCES mdm_materials(mat_code),
        FOREIGN KEY (child_code) REFERENCES mdm_materials(mat_code)
      );
    `);

    // 4. 产线与工作中心表
    await this.run(`
      CREATE TABLE IF NOT EXISTS work_centers (
        wc_code TEXT PRIMARY KEY,
        wc_name TEXT NOT NULL,
        workshop_area TEXT NOT NULL,
        std_cycle_sec INTEGER NOT NULL,  -- 标准节拍(秒/件)
        daily_hours REAL DEFAULT 16.0,   -- 日可用工时(小时)
        status TEXT DEFAULT '运行中'
      );
    `);

    // 5. 生产工单与排程计划表
    await this.run(`
      CREATE TABLE IF NOT EXISTS prod_work_orders (
        wo_no TEXT PRIMARY KEY,
        product_code TEXT NOT NULL,
        wc_code TEXT NOT NULL,
        plan_qty INTEGER NOT NULL,
        completed_qty INTEGER DEFAULT 0,
        priority_level INTEGER DEFAULT 2, -- 1:加急, 2:正常, 3:常规
        plan_start_time TEXT NOT NULL,
        plan_end_time TEXT NOT NULL,
        kitting_status TEXT DEFAULT '未校验', -- 齐套就绪 / 部分缺料 / 未校验
        wo_status TEXT DEFAULT '已排程',      -- 待排程 / 已排程 / 生产中 / 已完工
        FOREIGN KEY (product_code) REFERENCES mdm_materials(mat_code),
        FOREIGN KEY (wc_code) REFERENCES work_centers(wc_code)
      );
    `);

    // 6. 线边库实时库存台账表
    await this.run(`
      CREATE TABLE IF NOT EXISTS lineside_inventory (
        inv_id INTEGER PRIMARY KEY AUTOINCREMENT,
        bin_location TEXT NOT NULL,       -- 线边货架储位号 (如 L01-A01)
        wc_code TEXT NOT NULL,
        mat_code TEXT NOT NULL,
        lot_no TEXT NOT NULL,
        on_hand_qty REAL NOT NULL,
        reserved_qty REAL DEFAULT 0.0,
        last_update_time TEXT NOT NULL,
        FOREIGN KEY (mat_code) REFERENCES mdm_materials(mat_code)
      );
    `);

    // 7. 线边物流拉动补料需求单 (Kanban Pull)
    await this.run(`
      CREATE TABLE IF NOT EXISTS material_pull_orders (
        pull_id TEXT PRIMARY KEY,
        wo_no TEXT NOT NULL,
        wc_code TEXT NOT NULL,
        mat_code TEXT NOT NULL,
        request_qty REAL NOT NULL,
        target_bin TEXT NOT NULL,
        pull_status TEXT DEFAULT '待配送', -- 待配送 / 配送中 / 已上架
        create_time TEXT NOT NULL,
        finish_time TEXT DEFAULT ''
      );
    `);

    // 8. 车间工序报工与投料防错流水表
    await this.run(`
      CREATE TABLE IF NOT EXISTS shopfloor_execution_logs (
        log_id INTEGER PRIMARY KEY AUTOINCREMENT,
        wo_no TEXT NOT NULL,
        action_type TEXT NOT NULL,        -- 工序报工 / 扫码投料校验
        mat_or_step TEXT NOT NULL,
        qty REAL NOT NULL,
        verify_result TEXT NOT NULL,      -- 校验通过 / 防错拦截
        operator_name TEXT NOT NULL,
        log_time TEXT NOT NULL
      );
    `);

    await this._seedInitialData();
  }

  async _seedInitialData() {
    const row = await this.get("SELECT COUNT(*) AS cnt FROM mdm_materials;");
    if (row && row.cnt > 0) return;

    // 1. 初始化用户
    await this.run(
      "INSERT INTO mom_users (username, password, real_name, role_name, shift_group) VALUES (?, ?, ?, ?, ?);",
      ["mom_planner", "123456", "林工（PMC计划主管）", "生产计划与物料控制", "白班A组"]
    );
    await this.run(
      "INSERT INTO mom_users (username, password, real_name, role_name, shift_group) VALUES (?, ?, ?, ?, ?);",
      ["line_leader", "123456", "陈班长（总装一线）", "现场执行班组长", "白班A组"]
    );

    // 2. 初始化物料主数据 (包含两级 BOM 结构)
    const materials = [
      ["FG-3001", "智能伺服电动执行器", "DN50 / 24VDC / IP67", "成品(FG)", "台", 20, 15],
      ["FG-3002", "工业比例调节阀总成", "PN16 / 316L不锈钢", "成品(FG)", "套", 15, 15],
      ["SFG-201", "精密行星减速箱组件", "速比 1:50 / 硬化齿轮", "半成品(SFG)", "套", 40, 20],
      ["SFG-202", "无刷伺服驱动控制板", "双路CANopen总线版", "半成品(SFG)", "片", 50, 20],
      ["RAW-101", "铝合金压铸壳体毛坯", "ADC12 / 阳极氧化", "原材料(RAW)", "件", 120, 30],
      ["RAW-102", "合金钢太阳轮轴坯", "20CrMnTi / 精车件", "原材料(RAW)", "根", 150, 30],
      ["RAW-103", "氟橡胶O型密封圈套件", "耐温200℃ / 12件套", "原材料(RAW)", "包", 200, 15],
      ["STD-009", "内六角高强度螺钉组", "M6×20 / 12.9级", "紧固件(STD)", "套", 300, 10]
    ];
    for (const m of materials) {
      await this.run("INSERT INTO mdm_materials VALUES (?, ?, ?, ?, ?, ?, ?);", m);
    }

    // 3. 初始化多层级 BOM 结构 (FG-3001 -> SFG-201 -> RAW-102)
    const boms = [
      ["FG-3001", "SFG-201", 1.0, 0.01, "OP10-机械部装"],
      ["FG-3001", "SFG-202", 1.0, 0.005, "OP20-电控装配"],
      ["FG-3001", "RAW-101", 1.0, 0.02, "OP10-机械部装"],
      ["FG-3001", "RAW-103", 1.0, 0.03, "OP30-密封测试"],
      ["FG-3001", "STD-009", 2.0, 0.01, "OP10-机械部装"],
      ["SFG-201", "RAW-102", 1.0, 0.015, "OP05-齿轮箱预装"],
      ["SFG-201", "STD-009", 1.0, 0.01, "OP05-齿轮箱预装"],
      ["FG-3002", "RAW-101", 1.0, 0.02, "OP10-阀体总装"],
      ["FG-3002", "RAW-103", 2.0, 0.02, "OP20-气密耐压试验"],
      ["FG-3002", "STD-009", 3.0, 0.01, "OP10-阀体总装"]
    ];
    for (const b of boms) {
      await this.run(
        "INSERT INTO mdm_bom (parent_code, child_code, qty_per_unit, scrap_rate, process_step) VALUES (?, ?, ?, ?, ?);",
        b
      );
    }

    // 4. 初始化工作中心
    const workCenters = [
      ["WC-ASM-01", "总装一产线（伺服执行器）", "A栋一层东区", 180, 16.0, "运行中"],
      ["WC-ASM-02", "总装二产线（比例调节阀）", "A栋一层西区", 240, 16.0, "运行中"],
      ["WC-SUB-01", "精密部装单元（减速箱）", "A栋二层北区", 150, 16.0, "运行中"]
    ];
    for (const wc of workCenters) {
      await this.run("INSERT INTO work_centers VALUES (?, ?, ?, ?, ?, ?);", wc);
    }

    // 5. 初始化生产工单队列
    const orders = [
      ["WO-202611-01", "FG-3001", "WC-ASM-01", 120, 75, 1, "2026-11-30 08:00", "2026-11-30 14:00", "齐套就绪", "生产中"],
      ["WO-202611-02", "FG-3001", "WC-ASM-01", 150, 0, 2, "2026-11-30 14:30", "2026-11-30 22:00", "部分缺料", "已排程"],
      ["WO-202611-03", "FG-3002", "WC-ASM-02", 90, 30, 1, "2026-11-30 08:30", "2026-11-30 14:30", "齐套就绪", "生产中"],
      ["WO-202611-04", "SFG-201", "WC-SUB-01", 200, 110, 2, "2026-11-30 09:00", "2026-11-30 17:20", "齐套就绪", "生产中"],
      ["WO-202611-05", "FG-3002", "WC-ASM-02", 110, 0, 3, "2026-12-01 08:00", "2026-12-01 15:20", "未校验", "待排程"]
    ];
    for (const wo of orders) {
      await this.run("INSERT INTO prod_work_orders VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?);", wo);
    }

    // 6. 初始化线边库库存批次
    const nowStr = "2026-11-30 07:45:00";
    const invs = [
      ["L01-A01", "WC-ASM-01", "SFG-201", "LOT-261128-01", 140, 45, nowStr],
      ["L01-A02", "WC-ASM-01", "SFG-202", "LOT-261128-09", 95, 45, nowStr],
      ["L01-B01", "WC-ASM-01", "RAW-101", "LOT-261125-04", 110, 45, nowStr],
      ["L01-B02", "WC-ASM-01", "RAW-103", "LOT-261120-12", 260, 45, nowStr],
      ["L01-C01", "WC-ASM-01", "STD-009", "LOT-261118-03", 520, 90, nowStr],
      ["L02-A01", "WC-ASM-02", "RAW-101", "LOT-261125-05", 180, 60, nowStr],
      ["L02-A02", "WC-ASM-02", "RAW-103", "LOT-261120-14", 310, 120, nowStr],
      ["L02-B01", "WC-ASM-02", "STD-009", "LOT-261118-03", 480, 180, nowStr],
      ["LSUB-01", "WC-SUB-01", "RAW-102", "LOT-261126-07", 240, 90, nowStr]
    ];
    for (const inv of invs) {
      await this.run(
        "INSERT INTO lineside_inventory (bin_location, wc_code, mat_code, lot_no, on_hand_qty, reserved_qty, last_update_time) VALUES (?, ?, ?, ?, ?, ?, ?);",
        inv
      );
    }

    // 7. 初始化线边看板补料需求单
    await this.run(
      "INSERT INTO material_pull_orders VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);",
      ["PULL-20261130-01", "WO-202611-02", "WC-ASM-01", "SFG-202", 100, "L01-A02", "待配送", "2026-11-30 09:15:00", ""]
    );
    await this.run(
      "INSERT INTO material_pull_orders VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);",
      ["PULL-20261130-02", "WO-202611-02", "WC-ASM-01", "RAW-101", 95, "L01-B01", "配送中", "2026-11-30 09:20:00", ""]
    );

    // 8. 初始化报工与防错日志
    await this.run(
      "INSERT INTO shopfloor_execution_logs (wo_no, action_type, mat_or_step, qty, verify_result, operator_name, log_time) VALUES (?, ?, ?, ?, ?, ?, ?);",
      ["WO-202611-01", "扫码投料校验", "SFG-201 (LOT-261128-01)", 45, "校验通过", "陈班长", "2026-11-30 08:12:00"]
    );
    await this.run(
      "INSERT INTO shopfloor_execution_logs (wo_no, action_type, mat_or_step, qty, verify_result, operator_name, log_time) VALUES (?, ?, ?, ?, ?, ?, ?);",
      ["WO-202611-01", "扫码投料校验", "RAW-102 (非本工单BOM物料)", 10, "防错拦截", "陈班长", "2026-11-30 08:15:00"]
    );
  }
}

module.exports = MomDatabase;