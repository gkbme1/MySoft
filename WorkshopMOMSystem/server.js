/**
 * 软件名称：车间生产排程与线边物料协同软件 V1.0
 * 模块名称：Express服务主控与制造协同API路由模块 (server.js)
 * 版权声明：Copyright (c) 2026 李贵书 版权所有
 * 功能描述：提供操作员登录、车间制造驾驶舱指标、多层级BOM递归树查询、
 *           工单新增与有限能力排程、线边库安全库存预警、看板拉动补料闭环
 *           现场扫码投料防错与工序报工、设备停机登记与OEE综合效率分析、
 *           物料主数据维护及BOM结构行维护接口。
 */

const path = require("path");
const express = require("express");
const MomDatabase = require("./mom_db");
const MomSynergyEngine = require("./mom_engine");
const { MomEquipmentService } = require("./mom_equipment");

const APP_NAME = "车间生产排程与线边物料协同软件";
const APP_VERSION = "V1.0";
const COPYRIGHT_HOLDER = "李贵书";
const PORT = 8003;

const app = express();
app.use(express.json());
app.use(express.static(path.join(__dirname, "public")));

const db = new MomDatabase();
const engine = new MomSynergyEngine(db);
const equipService = new MomEquipmentService(db, engine);

// ==================== 1. 系统元数据与认证接口 ====================

app.get("/api/system/about", (req, res) => {
  res.json({
    software_name: APP_NAME,
    version: APP_VERSION,
    full_title: `${APP_NAME} ${APP_VERSION}`,
    developer: COPYRIGHT_HOLDER,
    architecture: "Node.js Express + SQLite + Vue 3",
    standard_ref: "ISA-95 (IEC 62264) 制造运营管理(MOM)架构规范"
  });
});

app.post("/api/auth/login", async (req, res) => {
  try {
    const { username, password } = req.body;
    const user = await db.get(
      "SELECT user_id, username, real_name, role_name, shift_group FROM mom_users WHERE username = ? AND password = ?;",
      [username, password]
    );
    if (!user) {
      return res.status(401).json({ detail: "操作员账号或密码错误" });
    }
    res.json({ status: "success", user });
  } catch (err) {
    res.status(500).json({ detail: err.message });
  }
});

// ==================== 2. 车间总览与排程甘特图数据 ====================

app.get("/api/overview", async (req, res) => {
  try {
    const orders = await db.all(`
      SELECT w.*, m.mat_name AS product_name, wc.wc_name, wc.std_cycle_sec
      FROM prod_work_orders w
      JOIN mdm_materials m ON w.product_code = m.mat_code
      JOIN work_centers wc ON w.wc_code = wc.wc_code
      ORDER BY w.wc_code ASC, w.plan_start_time ASC;
    `);

    const lowStocks = await db.all(`
      SELECT i.*, m.mat_name, m.unit, m.safety_stock
      FROM lineside_inventory i
      JOIN mdm_materials m ON i.mat_code = m.mat_code
      WHERE (i.on_hand_qty - i.reserved_qty) < m.safety_stock;
    `);

    const pendingPulls = await db.get("SELECT COUNT(*) AS cnt FROM material_pull_orders WHERE pull_status != '已上架';");
    const workCenters = await db.all("SELECT * FROM work_centers;");
    const materials = await db.all("SELECT * FROM mdm_materials;");

    res.json({
      orders,
      low_stock_count: lowStocks.length,
      pending_pull_count: pendingPulls ? pendingPulls.cnt : 0,
      work_centers: workCenters,
      materials
    });
  } catch (err) {
    res.status(500).json({ detail: err.message });
  }
});

app.post("/api/work-orders", async (req, res) => {
  try {
    const { wo_no, product_code, wc_code, plan_qty, priority_level, plan_start_time, plan_end_time } = req.body;
    await db.run(
      `INSERT INTO prod_work_orders VALUES (?, ?, ?, ?, 0, ?, ?, ?, '未校验', '待排程');`,
      [wo_no, product_code, wc_code, Number(plan_qty), Number(priority_level), plan_start_time, plan_end_time]
    );
    res.json({ status: "success", wo_no });
  } catch (err) {
    res.status(400).json({ detail: err.message });
  }
});

app.post("/api/schedule/auto-run", async (req, res) => {
  try {
    const { base_start } = req.body;
    const result = await engine.runFiniteCapacityScheduling(base_start || "2026-11-30 08:00");
    res.json({ status: "success", scheduled_count: result.length, items: result });
  } catch (err) {
    res.status(500).json({ detail: err.message });
  }
});

// ==================== 3. 多层级 BOM 展开与齐套性校验 ====================

app.get("/api/bom/tree", async (req, res) => {
  try {
    const rootCode = req.query.product_code || "FG-3001";
    const qty = Number(req.query.qty || 1);
    const rootMat = await db.get("SELECT * FROM mdm_materials WHERE mat_code = ?;", [rootCode]);
    if (!rootMat) return res.status(404).json({ detail: "未找到物料编码" });

    const tree = await engine.expandBomTree(rootCode, qty, 1);
    res.json({ root: rootMat, batch_qty: qty, tree });
  } catch (err) {
    res.status(400).json({ detail: err.message });
  }
});

app.get("/api/work-orders/:woNo/kitting", async (req, res) => {
  try {
    const report = await engine.checkWorkOrderKitting(req.params.woNo);
    res.json(report);
  } catch (err) {
    res.status(400).json({ detail: err.message });
  }
});

// ==================== 4. 线边库库存与看板拉动协同 ====================

app.get("/api/lineside/inventory", async (req, res) => {
  try {
    const rows = await db.all(`
      SELECT i.*, m.mat_name, m.mat_spec, m.unit, m.safety_stock, wc.wc_name
      FROM lineside_inventory i
      JOIN mdm_materials m ON i.mat_code = m.mat_code
      JOIN work_centers wc ON i.wc_code = wc.wc_code
      ORDER BY i.wc_code ASC, i.bin_location ASC;
    `);
    res.json({ items: rows });
  } catch (err) {
    res.status(500).json({ detail: err.message });
  }
});

app.get("/api/lineside/pulls", async (req, res) => {
  try {
    const rows = await db.all(`
      SELECT p.*, m.mat_name, m.unit, wc.wc_name
      FROM material_pull_orders p
      JOIN mdm_materials m ON p.mat_code = m.mat_code
      JOIN work_centers wc ON p.wc_code = wc.wc_code
      ORDER BY p.create_time DESC;
    `);
    res.json({ items: rows });
  } catch (err) {
    res.status(500).json({ detail: err.message });
  }
});

app.post("/api/lineside/pulls", async (req, res) => {
  try {
    const { wo_no, wc_code, mat_code, request_qty, target_bin } = req.body;
    const pullId = `PULL-${Date.now().toString().slice(-8)}`;
    const nowStr = new Date().toISOString().slice(0, 19).replace("T", " ");
    await db.run(
      "INSERT INTO material_pull_orders VALUES (?, ?, ?, ?, ?, ?, '待配送', ?, '');",
      [pullId, wo_no, wc_code, mat_code, Number(request_qty), target_bin || "L01-A01", nowStr]
    );
    res.json({ status: "success", pull_id: pullId });
  } catch (err) {
    res.status(400).json({ detail: err.message });
  }
});

app.post("/api/lineside/pulls/:pullId/receive", async (req, res) => {
  try {
    const pull = await db.get("SELECT * FROM material_pull_orders WHERE pull_id = ?;", [req.params.pullId]);
    if (!pull) return res.status(404).json({ detail: "拉动单号不存在" });

    const nowStr = new Date().toISOString().slice(0, 19).replace("T", " ");
    await db.run(
      "UPDATE material_pull_orders SET pull_status = '已上架', finish_time = ? WHERE pull_id = ?;",
      [nowStr, pull.pull_id]
    );

    // 同步增加线边库对应储位可用库存
    const existingInv = await db.get(
      "SELECT * FROM lineside_inventory WHERE wc_code = ? AND mat_code = ?;",
      [pull.wc_code, pull.mat_code]
    );
    if (existingInv) {
      await db.run(
        "UPDATE lineside_inventory SET on_hand_qty = on_hand_qty + ?, last_update_time = ? WHERE inv_id = ?;",
        [pull.request_qty, nowStr, existingInv.inv_id]
      );
    } else {
      await db.run(
        "INSERT INTO lineside_inventory (bin_location, wc_code, mat_code, lot_no, on_hand_qty, reserved_qty, last_update_time) VALUES (?, ?, ?, ?, ?, 0, ?);",
        [pull.target_bin, pull.wc_code, pull.mat_code, `LOT-${Date.now().toString().slice(-6)}`, pull.request_qty, nowStr]
      );
    }

    res.json({ status: "success", pull_id: pull.pull_id });
  } catch (err) {
    res.status(400).json({ detail: err.message });
  }
});

// ==================== 5. 现场扫码投料防错与工序报工 ====================

app.get("/api/shopfloor/logs", async (req, res) => {
  try {
    const logs = await db.all("SELECT * FROM shopfloor_execution_logs ORDER BY log_id DESC LIMIT 30;");
    res.json({ items: logs });
  } catch (err) {
    res.status(500).json({ detail: err.message });
  }
});

app.post("/api/shopfloor/verify-feed", async (req, res) => {
  try {
    const { wo_no, mat_code, feed_qty, operator_name } = req.body;
    const wo = await db.get("SELECT * FROM prod_work_orders WHERE wo_no = ?;", [wo_no]);
    if (!wo) return res.status(404).json({ detail: "工单号不存在" });

    // 防错规则1：校验物料是否属于当前工单产品 BOM 子件
    const bomItem = await db.get(
      "SELECT * FROM mdm_bom WHERE parent_code = ? AND child_code = ?;",
      [wo.product_code, mat_code]
    );
    const nowStr = new Date().toISOString().slice(0, 19).replace("T", " ");

    if (!bomItem) {
      await db.run(
        "INSERT INTO shopfloor_execution_logs (wo_no, action_type, mat_or_step, qty, verify_result, operator_name, log_time) VALUES (?, '扫码投料校验', ?, ?, '防错拦截', ?, ?);",
        [wo_no, `${mat_code} (非BOM匹配物料)`, Number(feed_qty), operator_name || "陈班长", nowStr]
      );
      return res.status(400).json({
        verified: false,
        detail: `防错拦截：物料 [${mat_code}] 不在工单 [${wo_no}] 产品 [${wo.product_code}] 的BOM清单中！`
      });
    }

    // 防错规则2：扣减对应产线线边库库存
    const inv = await db.get(
      "SELECT * FROM lineside_inventory WHERE wc_code = ? AND mat_code = ? AND on_hand_qty >= ?;",
      [wo.wc_code, mat_code, Number(feed_qty)]
    );
    if (!inv) {
      return res.status(400).json({
        verified: false,
        detail: `线边库存不足：产线 [${wo.wc_code}] 储位中 [${mat_code}] 可用数量不足 ${feed_qty}`
      });
    }

    await db.run(
      "UPDATE lineside_inventory SET on_hand_qty = on_hand_qty - ?, last_update_time = ? WHERE inv_id = ?;",
      [Number(feed_qty), nowStr, inv.inv_id]
    );
    await db.run(
      "INSERT INTO shopfloor_execution_logs (wo_no, action_type, mat_or_step, qty, verify_result, operator_name, log_time) VALUES (?, '扫码投料校验', ?, ?, '校验通过', ?, ?);",
      [wo_no, `${mat_code} (${inv.lot_no})`, Number(feed_qty), operator_name || "陈班长", nowStr]
    );

    res.json({ verified: true, message: `防错校验通过：已从储位 [${inv.bin_location}] 扣减 ${feed_qty} 单位` });
  } catch (err) {
    res.status(500).json({ detail: err.message });
  }
});

app.post("/api/shopfloor/report-output", async (req, res) => {
  try {
    const { wo_no, report_qty, operator_name } = req.body;
    const wo = await db.get("SELECT * FROM prod_work_orders WHERE wo_no = ?;", [wo_no]);
    if (!wo) return res.status(404).json({ detail: "工单不存在" });

    const newCompleted = Math.min(wo.plan_qty, wo.completed_qty + Number(report_qty));
    const newStatus = newCompleted >= wo.plan_qty ? "已完工" : "生产中";
    const nowStr = new Date().toISOString().slice(0, 19).replace("T", " ");

    await db.run(
      "UPDATE prod_work_orders SET completed_qty = ?, wo_status = ? WHERE wo_no = ?;",
      [newCompleted, newStatus, wo_no]
    );
    await db.run(
      "INSERT INTO shopfloor_execution_logs (wo_no, action_type, mat_or_step, qty, verify_result, operator_name, log_time) VALUES (?, '工序完工报工', '终检合格入库', ?, '校验通过', ?, ?);",
      [wo_no, Number(report_qty), operator_name || "陈班长", nowStr]
    );

    res.json({ status: "success", completed_qty: newCompleted, wo_status: newStatus });
  } catch (err) {
    res.status(500).json({ detail: err.message });
  }
});

// ==================== 7. 设备停机管理与 OEE 综合效率 ====================

app.get("/api/equipment/downtime", async (req, res) => {
  try {
    const days = Math.min(30, Math.max(1, Number(req.query.days) || 7));
    res.json(await equipService.listDowntime(days));
  } catch (err) {
    res.status(500).json({ detail: err.message });
  }
});

app.post("/api/equipment/downtime", async (req, res) => {
  try {
    const { wc_code, reason_category, description, reporter } = req.body;
    if (!description || description.trim().length < 2) {
      return res.status(400).json({ detail: "请填写停机现象描述" });
    }
    const dtId = await equipService.reportDowntime({
      wc_code, reason_category, description: description.trim(), reporter: reporter || "现场操作员"
    });
    res.json({ status: "success", dt_id: dtId });
  } catch (err) {
    res.status(400).json({ detail: err.message });
  }
});

app.post("/api/equipment/downtime/:dtId/recover", async (req, res) => {
  try {
    res.json({ status: "success", ...(await equipService.recoverDowntime(req.params.dtId)) });
  } catch (err) {
    res.status(400).json({ detail: err.message });
  }
});

app.get("/api/equipment/oee", async (req, res) => {
  try {
    const days = Math.min(30, Math.max(1, Number(req.query.days) || 7));
    res.json(await equipService.calculateOee(days));
  } catch (err) {
    res.status(500).json({ detail: err.message });
  }
});

app.post("/api/equipment/shift-output", async (req, res) => {
  try {
    await equipService.recordShiftOutput(req.body);
    res.json({ status: "success" });
  } catch (err) {
    res.status(400).json({ detail: err.message });
  }
});

// ==================== 8. 物料主数据与 BOM 结构维护 ====================

app.get("/api/mdm/materials", async (req, res) => {
  try {
    res.json(await equipService.listMaterials());
  } catch (err) {
    res.status(500).json({ detail: err.message });
  }
});

app.post("/api/mdm/materials", async (req, res) => {
  try {
    await equipService.createMaterial(req.body);
    res.json({ status: "success", mat_code: req.body.mat_code });
  } catch (err) {
    res.status(400).json({ detail: err.message });
  }
});

app.patch("/api/mdm/materials/:matCode", async (req, res) => {
  try {
    const { safety_stock, lead_time_min } = req.body;
    if (!(Number(safety_stock) >= 0) || !(Number(lead_time_min) > 0)) {
      return res.status(400).json({ detail: "安全库存须 ≥ 0，配送响应时间须 > 0" });
    }
    await equipService.updateSafetyStock(req.params.matCode, safety_stock, lead_time_min);
    res.json({ status: "success" });
  } catch (err) {
    res.status(400).json({ detail: err.message });
  }
});

app.get("/api/mdm/bom-lines", async (req, res) => {
  try {
    res.json({ items: await equipService.listBomLines(req.query.parent_code || "") });
  } catch (err) {
    res.status(500).json({ detail: err.message });
  }
});

app.post("/api/mdm/bom-lines", async (req, res) => {
  try {
    const bomId = await equipService.addBomLine(req.body);
    res.json({ status: "success", bom_id: bomId });
  } catch (err) {
    res.status(400).json({ detail: err.message });
  }
});

app.delete("/api/mdm/bom-lines/:bomId", async (req, res) => {
  try {
    await equipService.deleteBomLine(req.params.bomId);
    res.json({ status: "success" });
  } catch (err) {
    res.status(400).json({ detail: err.message });
  }
});

// ==================== 启动初始化 ====================

db.init()
  .then(() => equipService.init())
  .then(() => {
    app.listen(PORT, "127.0.0.1", () => {
      console.log("============================================================");
      console.log(`  启动 ${APP_NAME} ${APP_VERSION}`);
      console.log(`  本地访问地址: http://127.0.0.1:${PORT}`);
      console.log(`  默认登录账号: mom_planner / 123456`);
      console.log("============================================================");
    });
  })
  .catch((err) => {
    console.error("数据库初始化失败:", err);
  });