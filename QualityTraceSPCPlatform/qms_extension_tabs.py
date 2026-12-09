# -*- coding: utf-8 -*-
"""
软件名称：生产全流程质量追溯与SPC分析平台 V1.0
模块名称：供应商绩效、计量器具校准与缺陷柏拉图桌面页签组件 (qms_extension_tabs.py)
版权声明：Copyright (c) 2026 李贵书 版权所有
功能描述：基于PySide6与Matplotlib构建三个业务页签：供应商质量绩效评分看板（评分柱状图
          与分级明细）、计量器具校准管理（台账到期预警、校准登记与校准履历查询）、
          缺陷柏拉图分析（不良类别降序柱状图与累计占比折线、ABC分类及缺陷登记）。
"""

from datetime import datetime
from typing import Any, Dict, List

from PySide6.QtCore import Qt, QDate
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QComboBox,
    QTableWidget, QTableWidgetItem, QGroupBox, QHeaderView, QSplitter, QCheckBox,
    QDateEdit, QSpinBox, QMessageBox
)
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.figure import Figure

from qms_quality_service import QualityExtensionService, PARETO_VITAL_FEW_PERCENT

GRADE_COLORS = {"A": "#059669", "B": "#2563eb", "C": "#d97706", "D": "#dc2626"}


def fill_table(table: QTableWidget, rows: List[List[Any]], color_col: int = -1, color_func=None) -> None:
    """通用表格填充函数：按行写入单元格，并可按指定列的取值着色"""
    table.setRowCount(len(rows))
    for r_idx, row in enumerate(rows):
        for c_idx, val in enumerate(row):
            item = QTableWidgetItem(str(val))
            if c_idx == color_col and color_func:
                item.setForeground(QColor(color_func(val)))
            table.setItem(r_idx, c_idx, item)


def make_table(headers: List[str]) -> QTableWidget:
    """创建列宽自适应的只读表格"""
    table = QTableWidget(0, len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
    table.setEditTriggers(QTableWidget.NoEditTriggers)
    table.setSelectionBehavior(QTableWidget.SelectRows)
    return table


# ==================== 页签 6：供应商质量绩效评价 ====================

class SupplierEvaluationTab(QWidget):
    """供应商来料质量绩效评分与分级看板"""

    def __init__(self, service: QualityExtensionService, parent=None):
        super().__init__(parent)
        self.service = service
        self._build_ui()
        self.refresh()

    def _build_ui(self):
        layout = QVBoxLayout(self)

        top = QHBoxLayout()
        top.addWidget(QLabel("评分规则：批次合格率×50% + PPM不良水平×30% + NC异常次数×20%；"
                             "≥90分A级，≥80分B级，≥70分C级，其余D级"))
        top.addStretch()
        btn_refresh = QPushButton("重新计算供应商评分")
        btn_refresh.clicked.connect(self.refresh)
        top.addWidget(btn_refresh)
        layout.addLayout(top)

        splitter = QSplitter(Qt.Vertical)

        grp_chart = QGroupBox("供应商综合质量评分对比")
        c_lay = QVBoxLayout(grp_chart)
        self.fig = Figure(figsize=(8, 3.0), dpi=100)
        self.canvas = FigureCanvas(self.fig)
        c_lay.addWidget(self.canvas)
        splitter.addWidget(grp_chart)

        grp_table = QGroupBox("供应商质量绩效评价明细")
        t_lay = QVBoxLayout(grp_table)
        self.table = make_table([
            "供应商编码", "供应商名称", "供货品类", "二方审核结论", "来料批次数", "合格放行批次",
            "批次合格率", "累计供货/不良数", "PPM", "NC次数", "综合评分", "评价等级"
        ])
        t_lay.addWidget(self.table)
        splitter.addWidget(grp_table)
        splitter.setSizes([320, 360])
        layout.addWidget(splitter, 1)

    def refresh(self):
        items = self.service.evaluate_suppliers()
        rows = [[
            s["supplier_code"], s["supplier_name"], s["supply_category"], s["audit_level"],
            s["batch_cnt"], s["pass_batch_cnt"], f"{s['batch_pass_rate']}%",
            f"{s['total_qty']} / {s['total_defect']}", int(s["ppm"]), s["nc_cnt"],
            s["score"], s["grade"]
        ] for s in items]
        fill_table(self.table, rows, color_col=11, color_func=lambda v: GRADE_COLORS.get(str(v)[0], "#334155"))
        self._draw_chart(items)

    def _draw_chart(self, items: List[Dict[str, Any]]):
        self.fig.clear()
        ax = self.fig.add_subplot(111)
        names = [s["supplier_name"] for s in items]
        scores = [s["score"] for s in items]
        colors = [GRADE_COLORS.get(s["grade"][0], "#64748b") for s in items]
        bars = ax.barh(names, scores, color=colors, height=0.55)
        for bar, s in zip(bars, items):
            ax.text(bar.get_width() + 0.8, bar.get_y() + bar.get_height() / 2,
                    f"{s['score']} 分  {s['grade']}", va="center", fontsize=9)
        for threshold, label in ((90, "A级线"), (80, "B级线"), (70, "C级线")):
            ax.axvline(threshold, color="#94a3b8", linestyle="--", linewidth=0.9)
            ax.text(threshold, len(items) - 0.4, label, fontsize=8, color="#64748b", ha="center")
        ax.set_xlim(0, 118)
        ax.invert_yaxis()
        ax.set_xlabel("综合质量评分（满分100）", fontsize=9)
        ax.grid(True, axis="x", linestyle=":", alpha=0.5)
        self.fig.tight_layout()
        self.canvas.draw()


# ==================== 页签 7：计量器具校准管理 ====================

class GaugeCalibrationTab(QWidget):
    """计量器具（量检具）台账、校准到期预警与校准登记"""

    def __init__(self, service: QualityExtensionService, user_info: Dict[str, Any], parent=None):
        super().__init__(parent)
        self.service = service
        self.user_info = user_info
        self._build_ui()
        self.refresh()

    def _build_ui(self):
        layout = QVBoxLayout(self)

        grp_form = QGroupBox("登记计量器具校准结果（登记后自动顺延下次校准日期）")
        f_lay = QHBoxLayout(grp_form)
        self.combo_gauge = QComboBox()
        self.combo_gauge.setMinimumWidth(240)
        self.date_calib = QDateEdit(QDate.currentDate())
        self.date_calib.setCalendarPopup(True)
        self.date_calib.setDisplayFormat("yyyy-MM-dd")
        self.combo_result = QComboBox()
        self.combo_result.addItems(["合格", "降级使用", "不合格"])
        self.edit_cert = QLineEdit()
        self.edit_cert.setPlaceholderText("校准证书编号，如 JL-20261209-001")
        self.edit_remark = QLineEdit("周期校准，示值误差在允许范围内")
        btn_save = QPushButton("登记校准")
        btn_save.setObjectName("SuccessBtn")
        btn_save.clicked.connect(self._save_calibration)

        for label, widget in (("计量器具：", self.combo_gauge), ("校准日期：", self.date_calib),
                              ("校准结论：", self.combo_result), ("证书编号：", self.edit_cert),
                              ("备注：", self.edit_remark)):
            f_lay.addWidget(QLabel(label))
            f_lay.addWidget(widget)
        f_lay.addWidget(btn_save)
        layout.addWidget(grp_form)

        filter_row = QHBoxLayout()
        self.chk_warning = QCheckBox("仅显示即将到期 / 已超期的计量器具")
        self.chk_warning.stateChanged.connect(self.refresh)
        self.lbl_summary = QLabel("-")
        self.lbl_summary.setStyleSheet("font-weight: bold; color: #1e3a5f;")
        filter_row.addWidget(self.chk_warning)
        filter_row.addStretch()
        filter_row.addWidget(self.lbl_summary)
        layout.addLayout(filter_row)

        splitter = QSplitter(Qt.Vertical)
        grp_list = QGroupBox("计量器具台账与校准有效期监控")
        l_lay = QVBoxLayout(grp_list)
        self.table_gauges = make_table([
            "器具编号", "器具名称", "型号规格", "测量范围", "分辨力", "使用地点", "保管人",
            "校准周期(天)", "最近校准日期", "下次校准日期", "剩余天数", "有效状态"
        ])
        self.table_gauges.itemSelectionChanged.connect(self._load_history_for_selected)
        l_lay.addWidget(self.table_gauges)
        splitter.addWidget(grp_list)

        grp_hist = QGroupBox("校准履历记录（选中上方器具可筛选）")
        h_lay = QVBoxLayout(grp_hist)
        self.table_history = make_table(["履历号", "器具编号", "器具名称", "校准日期", "校准结论", "证书编号", "经办人", "备注"])
        h_lay.addWidget(self.table_history)
        splitter.addWidget(grp_hist)
        splitter.setSizes([380, 260])
        layout.addWidget(splitter, 1)

    def refresh(self):
        all_items = self.service.list_gauges()
        items = self.service.list_gauges(only_warning=self.chk_warning.isChecked())

        current = self.combo_gauge.currentData()
        self.combo_gauge.clear()
        for g in all_items:
            self.combo_gauge.addItem(f"{g['gauge_id']} | {g['gauge_name']}", g["gauge_id"])
        if current:
            idx = self.combo_gauge.findData(current)
            if idx >= 0:
                self.combo_gauge.setCurrentIndex(idx)

        rows = [[
            g["gauge_id"], g["gauge_name"], g["model_spec"], g["measure_range"], g["resolution"],
            g["use_location"], g["keeper_name"], g["calib_cycle_days"], g["last_calib_date"],
            g["next_due_date"], g["remain_days"], g["valid_status"]
        ] for g in items]
        fill_table(self.table_gauges, rows, color_col=11, color_func=self._status_color)

        overdue = sum(1 for g in all_items if g["valid_status"] == "已超期停用")
        due_soon = sum(1 for g in all_items if g["valid_status"] == "即将到期")
        self.lbl_summary.setText(f"器具总数 {len(all_items)} 台 | 即将到期 {due_soon} 台 | 已超期 {overdue} 台")
        self._fill_history(self.service.list_calibration_history())

    @staticmethod
    def _status_color(status: str) -> str:
        if status == "已超期停用":
            return "#dc2626"
        if status == "即将到期":
            return "#d97706"
        if status == "有效":
            return "#059669"
        return "#64748b"

    def _fill_history(self, rows: List[Dict[str, Any]]):
        data = [[h["calib_id"], h["gauge_id"], h["gauge_name"], h["calib_date"], h["calib_result"],
                 h["certificate_no"], h["operator_name"], h["remark"]] for h in rows]
        fill_table(self.table_history, data, color_col=4,
                   color_func=lambda v: "#059669" if v == "合格" else "#dc2626")

    def _load_history_for_selected(self):
        row = self.table_gauges.currentRow()
        if row < 0 or not self.table_gauges.item(row, 0):
            return
        gauge_id = self.table_gauges.item(row, 0).text()
        self._fill_history(self.service.list_calibration_history(gauge_id))

    def _save_calibration(self):
        gauge_id = self.combo_gauge.currentData()
        cert = self.edit_cert.text().strip()
        if not gauge_id:
            QMessageBox.warning(self, "提示", "请选择需要登记校准的计量器具。")
            return
        if not cert:
            QMessageBox.warning(self, "提示", "请填写校准证书编号。")
            return
        calib_date = self.date_calib.date().toString("yyyy-MM-dd")
        try:
            self.service.register_calibration(
                gauge_id, calib_date, self.combo_result.currentText(), cert,
                self.user_info["full_name"].split("（")[0], self.edit_remark.text().strip()
            )
        except (ValueError, LookupError) as exc:
            QMessageBox.warning(self, "登记失败", str(exc))
            return
        self.edit_cert.clear()
        self.refresh()
        QMessageBox.information(self, "校准登记成功",
                                f"计量器具 [{gauge_id}] 已登记 {calib_date} 校准结果，下次校准日期已自动顺延。")


# ==================== 页签 8：缺陷柏拉图分析 ====================

class DefectParetoTab(QWidget):
    """不良缺陷柏拉图（Pareto）分析与缺陷登记"""

    def __init__(self, service: QualityExtensionService, user_info: Dict[str, Any], batch_list: List[str], parent=None):
        super().__init__(parent)
        self.service = service
        self.user_info = user_info
        self.batch_list = batch_list
        self._build_ui()
        self.refresh()

    def _build_ui(self):
        layout = QVBoxLayout(self)

        top = QHBoxLayout()
        top.addWidget(QLabel("统计产线："))
        self.combo_line = QComboBox()
        self.combo_line.setMinimumWidth(160)
        self.combo_line.currentIndexChanged.connect(self._draw_only)
        top.addWidget(self.combo_line)
        top.addWidget(QLabel("统计周期："))
        self.combo_days = QComboBox()
        for d in (7, 30, 90):
            self.combo_days.addItem(f"近 {d} 天", d)
        self.combo_days.setCurrentIndex(1)
        self.combo_days.currentIndexChanged.connect(self._draw_only)
        top.addWidget(self.combo_days)
        top.addStretch()
        self.lbl_total = QLabel("-")
        self.lbl_total.setStyleSheet("font-weight: bold; color: #1e3a5f;")
        top.addWidget(self.lbl_total)
        layout.addLayout(top)

        grp_add = QGroupBox("登记不良缺陷记录")
        a_lay = QHBoxLayout(grp_add)
        self.combo_batch = QComboBox()
        self.combo_batch.addItems(self.batch_list)
        self.edit_line = QLineEdit("精加工一线")
        self.combo_category = QComboBox()
        self.combo_category.setEditable(True)
        self.combo_category.addItems(["外径尺寸超差", "表面磕碰划伤", "端面毛刺", "硬度不均",
                                      "铸件砂眼气孔", "绝缘耐压不良", "线束插接松动", "标签错贴漏贴"])
        self.spin_qty = QSpinBox()
        self.spin_qty.setRange(1, 9999)
        self.spin_qty.setValue(3)
        self.combo_stage = QComboBox()
        self.combo_stage.addItems(["IQC来料", "IPQC过程", "OQC出货", "客户退货"])
        self.combo_stage.setCurrentIndex(1)
        btn_add = QPushButton("登记缺陷")
        btn_add.setObjectName("SuccessBtn")
        btn_add.clicked.connect(self._add_defect)
        for label, widget in (("批次：", self.combo_batch), ("产线：", self.edit_line),
                              ("缺陷类别：", self.combo_category), ("数量：", self.spin_qty),
                              ("发现环节：", self.combo_stage)):
            a_lay.addWidget(QLabel(label))
            a_lay.addWidget(widget)
        a_lay.addWidget(btn_add)
        layout.addWidget(grp_add)

        splitter = QSplitter(Qt.Horizontal)
        grp_chart = QGroupBox("缺陷柏拉图（降序柱状图 + 累计百分比折线）")
        c_lay = QVBoxLayout(grp_chart)
        self.fig = Figure(figsize=(7.5, 4.6), dpi=100)
        self.canvas = FigureCanvas(self.fig)
        c_lay.addWidget(self.canvas)
        splitter.addWidget(grp_chart)

        grp_table = QGroupBox("缺陷类别统计与 ABC 分类")
        t_lay = QVBoxLayout(grp_table)
        self.table = make_table(["缺陷类别", "不良数量", "发生次数", "占比", "累计占比", "ABC分类"])
        self.table.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeToContents)
        t_lay.addWidget(self.table)
        splitter.addWidget(grp_table)
        splitter.setSizes([760, 540])
        layout.addWidget(splitter, 1)

    def refresh(self):
        data = self.service.pareto_analysis()
        self.combo_line.blockSignals(True)
        current = self.combo_line.currentText()
        self.combo_line.clear()
        self.combo_line.addItem("全部产线")
        self.combo_line.addItems(data["lines"])
        if current:
            idx = self.combo_line.findText(current)
            self.combo_line.setCurrentIndex(max(0, idx))
        self.combo_line.blockSignals(False)
        self._draw_only()

    def _draw_only(self):
        data = self.service.pareto_analysis(self.combo_line.currentText(), self.combo_days.currentData() or 30)
        items = data["items"]
        self.lbl_total.setText(f"统计不良总数：{data['total_qty']} 件 | 缺陷类别：{len(items)} 类")
        rows = [[it["defect_category"], it["qty"], it["occur_cnt"], f"{it['percent']}%",
                 f"{it['cum_percent']}%", it["abc_class"]] for it in items]
        fill_table(self.table, rows, color_col=5,
                   color_func=lambda v: "#dc2626" if v.startswith("A") else ("#d97706" if v.startswith("B") else "#64748b"))

        self.fig.clear()
        ax = self.fig.add_subplot(111)
        if not items:
            ax.text(0.5, 0.5, "所选条件下暂无缺陷记录", ha="center", va="center", fontsize=12)
            ax.axis("off")
            self.canvas.draw()
            return
        names = [it["defect_category"] for it in items]
        qtys = [it["qty"] for it in items]
        cums = [it["cum_percent"] for it in items]
        colors = ["#dc2626" if it["abc_class"].startswith("A") else "#60a5fa" for it in items]
        ax.bar(range(len(items)), qtys, color=colors, width=0.6)
        ax.set_xticks(range(len(items)))
        ax.set_xticklabels(names, rotation=25, ha="right", fontsize=8.5)
        ax.set_ylabel("不良数量（件）", fontsize=9)
        ax.set_ylim(0, data["total_qty"] * 1.05)
        ax2 = ax.twinx()
        ax2.plot(range(len(items)), cums, color="#f59e0b", marker="o", markersize=4, linewidth=1.6)
        for x, y in enumerate(cums):
            ax2.text(x, y + 2.5, f"{y}%", ha="center", fontsize=7.5, color="#b45309")
        ax2.axhline(PARETO_VITAL_FEW_PERCENT, color="#94a3b8", linestyle="--", linewidth=0.9)
        ax2.set_ylim(0, 110)
        ax2.set_ylabel("累计占比（%）", fontsize=9)
        ax.set_title("不良缺陷柏拉图分析（红色为A类关键少数缺陷）", fontsize=10, fontweight="bold")
        ax.grid(True, axis="y", linestyle=":", alpha=0.5)
        self.fig.tight_layout()
        self.canvas.draw()

    def _add_defect(self):
        category = self.combo_category.currentText().strip()
        line = self.edit_line.text().strip()
        if not category or not line:
            QMessageBox.warning(self, "提示", "请填写产线与缺陷类别。")
            return
        try:
            self.service.add_defect_record(self.combo_batch.currentText(), line, category,
                                           self.spin_qty.value(), self.combo_stage.currentText(),
                                           self.user_info["full_name"].split("（")[0])
        except ValueError as exc:
            QMessageBox.warning(self, "登记失败", str(exc))
            return
        self.refresh()
        QMessageBox.information(self, "登记成功", f"已登记缺陷【{category}】{self.spin_qty.value()} 件，柏拉图已实时刷新。")
