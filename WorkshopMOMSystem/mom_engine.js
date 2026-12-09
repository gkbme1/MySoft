/**
 * 软件名称：车间生产排程与线边物料协同软件 V1.0
 * 模块名称：多层级BOM展开、齐套性校验与有限能力排程算法引擎 (mom_engine.js)
 * 版权声明：Copyright (c) 2026 李贵书 版权所有
 * 功能描述：实现产品BOM多层级递归树形展开、净需求量(含工艺损耗率)核算、
 *           工单线边库齐套性检查与自动生成AGV/看板拉动补料单、以及基于标准节拍的
 *           工作中心有限能力顺排(Forward Scheduling)算法。
 */

class MomSynergyEngine {
  constructor(db) {
    this.db = db;
  }

  /**
   * 递归展开指定产品的多层级 BOM 树结构
   */
  async expandBomTree(rootCode, rootQty = 1, level = 1, visited = new Set()) {
    if (visited.has(rootCode)) {
      throw new Error(`检测到BOM循环引用: ${rootCode}`);
    }
    const nextVisited = new Set(visited);
    nextVisited.add(rootCode);

    const children = await this.db.all(
      `SELECT b.*, m.mat_name, m.mat_spec, m.mat_type, m.unit
       FROM mdm_bom b
       JOIN mdm_materials m ON b.child_code = m.mat_code
       WHERE b.parent_code = ?
       ORDER BY b.bom_id ASC;`,
      [rootCode]
    );

    const nodes = [];
    for (const c of children) {
      const grossQty = Number((rootQty * c.qty_per_unit * (1 + c.scrap_rate)).toFixed(3));
      const subTree = await this.expandBomTree(c.child_code, grossQty, level + 1, nextVisited);
      nodes.push({
        level,
        parent_code: rootCode,
        mat_code: c.child_code,
        mat_name: c.mat_name,
        mat_spec: c.mat_spec,
        mat_type: c.mat_type,
        unit: c.unit,
        qty_per_unit: c.qty_per_unit,
        scrap_rate_pct: Number((c.scrap_rate * 100).toFixed(2)),
        required_qty: grossQty,
        process_step: c.process_step,
        children: subTree
      });
    }
    return nodes;
  }

  /**
   * 汇总工单直接投料清单并与对应工作中心线边库做齐套性校验
   */
  async checkWorkOrderKitting(woNo) {
    const wo = await this.db.get(
      `SELECT w.*, m.mat_name AS product_name, wc.wc_name
       FROM prod_work_orders w
       JOIN mdm_materials m ON w.product_code = m.mat_code
       JOIN work_centers wc ON w.wc_code = wc.wc_code
       WHERE w.wo_no = ?;`,
      [woNo]
    );
    if (!wo) throw new Error(`未找到生产工单: ${woNo}`);

    const remainQty = Math.max(0, wo.plan_qty - wo.completed_qty);
    const bomRows = await this.db.all(
      `SELECT b.*, m.mat_name, m.mat_spec, m.unit
       FROM mdm_bom b
       JOIN mdm_materials m ON b.child_code = m.mat_code
       WHERE b.parent_code = ?;`,
      [wo.product_code]
    );

    const checklist = [];
    let isAllReady = true;

    for (const item of bomRows) {
      const needQty = Math.ceil(remainQty * item.qty_per_unit * (1 + item.scrap_rate));
      const invRow = await this.db.get(
        `SELECT COALESCE(SUM(on_hand_qty - reserved_qty), 0) AS avail_qty,
                MAX(bin_location) AS bin_loc
         FROM lineside_inventory
         WHERE wc_code = ? AND mat_code = ?;`,
        [wo.wc_code, item.child_code]
      );

      const availQty = invRow ? Number(invRow.avail_qty) : 0;
      const shortageQty = Math.max(0, needQty - availQty);
      if (shortageQty > 0) isAllReady = false;

      checklist.push({
        mat_code: item.child_code,
        mat_name: item.mat_name,
        mat_spec: item.mat_spec,
        unit: item.unit,
        process_step: item.process_step,
        bin_location: invRow && invRow.bin_loc ? invRow.bin_loc : "待分配储位",
        required_qty: needQty,
        available_qty: availQty,
        shortage_qty: shortageQty,
        kitting_flag: shortageQty === 0 ? "齐套满足" : "线边缺料"
      });
    }

    const newStatus = isAllReady ? "齐套就绪" : "部分缺料";
    await this.db.run("UPDATE prod_work_orders SET kitting_status = ? WHERE wo_no = ?;", [newStatus, woNo]);

    return {
      work_order: wo,
      remain_qty: remainQty,
      kitting_status: newStatus,
      checklist
    };
  }

  /**
   * 有限能力顺排算法：依据工作中心标准节拍与优先级重排待排程/已排程工单时间轴
   */
  async runFiniteCapacityScheduling(baseStartStr = "2026-11-30 08:00") {
    const workCenters = await this.db.all("SELECT * FROM work_centers;");
    const updatedOrders = [];

    for (const wc of workCenters) {
      const orders = await this.db.all(
        `SELECT * FROM prod_work_orders
         WHERE wc_code = ? AND wo_status != '已完工'
         ORDER BY priority_level ASC, wo_no ASC;`,
        [wc.wc_code]
      );

      let cursorDate = new Date(baseStartStr.replace(" ", "T") + ":00");
      if (isNaN(cursorDate.getTime())) {
        cursorDate = new Date("2026-11-30T08:00:00");
      }

      for (const wo of orders) {
        const remain = Math.max(10, wo.plan_qty - wo.completed_qty);
        const durationMin = Math.ceil((remain * wc.std_cycle_sec) / 60) + 20; // 含20分钟换型准备
        const startFmt = this._formatDateTime(cursorDate);
        const endDate = new Date(cursorDate.getTime() + durationMin * 60 * 1000);
        const endFmt = this._formatDateTime(endDate);
        const nextStatus = wo.wo_status === "待排程" ? "已排程" : wo.wo_status;

        await this.db.run(
          `UPDATE prod_work_orders
           SET plan_start_time = ?, plan_end_time = ?, wo_status = ?
           WHERE wo_no = ?;`,
          [startFmt, endFmt, nextStatus, wo.wo_no]
        );

        updatedOrders.push({
          wo_no: wo.wo_no,
          wc_code: wc.wc_code,
          plan_start_time: startFmt,
          plan_end_time: endFmt,
          duration_min: durationMin
        });

        // 下一工单顺延30分钟间隔
        cursorDate = new Date(endDate.getTime() + 30 * 60 * 1000);
      }
    }

    return updatedOrders;
  }

  _formatDateTime(d) {
    const pad = (n) => String(n).padStart(2, "0");
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
  }
}

module.exports = MomSynergyEngine;