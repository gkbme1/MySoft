# -*- coding: utf-8 -*-
"""
软件名称：生产全流程质量追溯与SPC分析平台 V1.0
模块名称：桌面端图形用户界面与业务交互主程序 (qms_main_app.py)
版权声明：Copyright (c) 2026 李贵书 版权所有
功能描述：基于PySide6构建桌面客户端，集成用户登录认证、SPC统计过程控制分析
          （Xbar-R双联控制图、Cpk指数计算与实时样本录入）、全流程正反向质量
          谱系追溯、IQC/IPQC/OQC检验执行登记、检验标准库管理、不合格品NC/CAPA闭环、
          供应商质量绩效评价、计量器具校准管理及缺陷柏拉图分析。
"""

import sys
import random
from datetime import datetime
from typing import Dict, Any, Optional

from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QLineEdit, QPushButton, QComboBox, QTableWidget, QTableWidgetItem,
    QTabWidget, QGroupBox, QFormLayout, QSpinBox, QDoubleSpinBox, QTextEdit,
    QMessageBox, QDialog, QHeaderView, QSplitter, QFrame, QStatusBar
)
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QColor

import matplotlib
matplotlib.use("QtAgg")
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.figure import Figure
import matplotlib.pyplot as plt

from qms_models import QualityDatabase
from spc_analytics import SPCAnalyticsEngine
from qms_quality_service import QualityExtensionService
from qms_extension_tabs import SupplierEvaluationTab, GaugeCalibrationTab, DefectParetoTab

# 配置 Matplotlib 中文字体支持，避免图表中文显示为方块
plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "Noto Sans CJK SC", "WenQuanYi Zen Hei", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

SOFTWARE_NAME = "生产全流程质量追溯与SPC分析平台"
SOFTWARE_VERSION = "V1.0"
COPYRIGHT_OWNER = "李贵书"

DESKTOP_QSS = """
QMainWindow, QDialog {
    background-color: #f3f5f8;
    font-family: "Microsoft YaHei", "SimSun", sans-serif;
    font-size: 13px;
    color: #1e293b;
}
QFrame#TopBanner {
    background-color: #1e3a5f;
    border-bottom: 2px solid #0f2744;
}
QLabel#BannerTitle {
    color: #ffffff;
    font-size: 17px;
    font-weight: bold;
}
QLabel#BannerSub {
    color: #cbd5e1;
    font-size: 11px;
}
QTabWidget::pane {
    border: 1px solid #cbd5e1;
    background-color: #ffffff;
    border-radius: 4px;
}
QTabBar::tab {
    background-color: #e2e8f0;
    color: #334155;
    padding: 9px 13px;
    margin-right: 3px;
    border-top-left-radius: 4px;
    border-top-right-radius: 4px;
    font-weight: bold;
}
QTabBar::tab:selected {
    background-color: #ffffff;
    color: #1d4ed8;
    border: 1px solid #cbd5e1;
    border-bottom-color: #ffffff;
}
QGroupBox {
    font-weight: bold;
    border: 1px solid #cbd5e1;
    border-radius: 5px;
    margin-top: 10px;
    padding-top: 12px;
    background-color: #fafbfc;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 12px;
    padding: 0 6px;
    color: #1e3a5f;
}
QPushButton {
    background-color: #2563eb;
    color: #ffffff;
    border: none;
    border-radius: 4px;
    padding: 6px 14px;
    font-weight: bold;
}
QPushButton:hover {
    background-color: #1d4ed8;
}
QPushButton#SecondaryBtn {
    background-color: #475569;
}
QPushButton#SecondaryBtn:hover {
    background-color: #334155;
}
QPushButton#SuccessBtn {
    background-color: #059669;
}
QPushButton#SuccessBtn:hover {
    background-color: #047857;
}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QTextEdit {
    border: 1px solid #cbd5e1;
    border-radius: 4px;
    padding: 5px 8px;
    background-color: #ffffff;
}
QTableWidget {
    border: 1px solid #cbd5e1;
    gridline-color: #e2e8f0;
    background-color: #ffffff;
    selection-background-color: #dbeafe;
    selection-color: #1e3a8a;
}
QHeaderView::section {
    background-color: #f1f5f9;
    color: #334155;
    font-weight: bold;
    padding: 6px;
    border: 1px solid #cbd5e1;
}
"""


# ==================== 1. 登录认证对话框 ====================

class LoginDialog(QDialog):
    """桌面端启动身份校验窗口"""

    def __init__(self, db: QualityDatabase, parent=None):
        super().__init__(parent)
        self.db = db
        self.user_info: Optional[Dict[str, Any]] = None
        self.setWindowTitle(f"系统登录 - {SOFTWARE_NAME} {SOFTWARE_VERSION}")
        self.setFixedSize(430, 290)
        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 22)
        layout.setSpacing(12)

        title_lbl = QLabel(f"{SOFTWARE_NAME}")
        title_lbl.setStyleSheet("font-size: 16px; font-weight: bold; color: #1e3a5f;")
        title_lbl.setAlignment(Qt.AlignCenter)

        ver_lbl = QLabel(f"版本：{SOFTWARE_VERSION} | 符合 ISO 9001 & IATF 16949 质量管理体系")
        ver_lbl.setStyleSheet("font-size: 11px; color: #64748b;")
        ver_lbl.setAlignment(Qt.AlignCenter)

        form = QFormLayout()
        form.setSpacing(10)
        self.edit_user = QLineEdit("qms_admin")
        self.edit_pwd = QLineEdit("123456")
        self.edit_pwd.setEchoMode(QLineEdit.Password)
        form.addRow("质检工号：", self.edit_user)
        form.addRow("登录口令：", self.edit_pwd)

        btn_row = QHBoxLayout()
        btn_login = QPushButton("登录质量工作台")
        btn_login.setMinimumHeight(34)
        btn_login.clicked.connect(self._handle_login)

        btn_exit = QPushButton("退出程序")
        btn_exit.setObjectName("SecondaryBtn")
        btn_exit.setMinimumHeight(34)
        btn_exit.clicked.connect(self.reject)

        btn_row.addWidget(btn_login)
        btn_row.addWidget(btn_exit)

        foot_lbl = QLabel("工业质量过程控制与追溯终端")
        foot_lbl.setStyleSheet("font-size: 11px; color: #94a3b8;")
        foot_lbl.setAlignment(Qt.AlignCenter)

        layout.addWidget(title_lbl)
        layout.addWidget(ver_lbl)
        layout.addSpacing(6)
        layout.addLayout(form)
        layout.addSpacing(6)
        layout.addLayout(btn_row)
        layout.addWidget(foot_lbl)

    def _handle_login(self):
        uname = self.edit_user.text().strip()
        pwd = self.edit_pwd.text().strip()
        with self.db.connect() as conn:
            cur = conn.cursor()
            cur.execute("SELECT * FROM qms_users WHERE username = ? AND password = ?;", (uname, pwd))
            row = cur.fetchone()
            if not row:
                QMessageBox.warning(self, "认证失败", "工号或登录口令不正确，请核对后重新输入。")
                return
            self.user_info = dict(row)
            self.accept()


# ==================== 2. SPC Xbar-R 双联控制图画布组件 ====================

class SPCControlChartCanvas(FigureCanvas):
    """嵌入式 Matplotlib 休哈特 Xbar-R 双联控制图绘制控件"""

    def __init__(self, parent=None):
        self.fig = Figure(figsize=(8.5, 5.2), dpi=100)
        self.fig.patch.set_facecolor("#ffffff")
        super().__init__(self.fig)
        self.setParent(parent)

    def render_charts(self, result: Dict[str, Any]):
        self.fig.clear()
        if not result.get("has_enough_data"):
            ax = self.fig.add_subplot(111)
            ax.text(0.5, 0.5, "当前检验标准子组样本不足（至少需要2组样本）", ha="center", va="center", fontsize=12)
            ax.axis("off")
            self.draw()
            return

        std = result["standard"]
        indices = result["indices"]
        x_bars = result["x_bars"]
        r_vals = result["r_vals"]

        ax1 = self.fig.add_subplot(211)
        ax2 = self.fig.add_subplot(212, sharex=ax1)

        # 1. 绘制 Xbar 均值控制图
        ax1.plot(indices, x_bars, marker="o", markersize=4.5, color="#1d4ed8", linewidth=1.4, label="子组均值 (X̄)")
        ax1.axhline(result["x_ucl"], color="#dc2626", linestyle="--", linewidth=1.2, label=f"UCL={result['x_ucl']:.4f}")
        ax1.axhline(result["x_double_bar"], color="#059669", linestyle="-", linewidth=1.2, label=f"CL={result['x_double_bar']:.4f}")
        ax1.axhline(result["x_lcl"], color="#dc2626", linestyle="--", linewidth=1.2, label=f"LCL={result['x_lcl']:.4f}")

        # 标出超出控制限的异常红点
        out_x = [idx for idx, val in zip(indices, x_bars) if val > result["x_ucl"] or val < result["x_lcl"]]
        out_y = [val for val in x_bars if val > result["x_ucl"] or val < result["x_lcl"]]
        if out_x:
            ax1.scatter(out_x, out_y, color="#ef4444", s=55, zorder=5, label="失控点")

        ax1.set_title(f"[{std['std_id']}] {std['part_name']} - {std['ctq_item']} (X̄-R 统计过程控制图)", fontsize=10.5, fontweight="bold")
        ax1.set_ylabel(f"样本均值 ({std['unit']})", fontsize=9)
        ax1.grid(True, linestyle=":", alpha=0.5)
        ax1.legend(loc="upper right", fontsize=8, ncol=4)

        # 2. 绘制 R 极差控制图
        ax2.plot(indices, r_vals, marker="s", markersize=4, color="#0284c7", linewidth=1.3, label="子组极差 (R)")
        ax2.axhline(result["r_ucl"], color="#dc2626", linestyle="--", linewidth=1.2, label=f"UCL_R={result['r_ucl']:.4f}")
        ax2.axhline(result["r_bar"], color="#059669", linestyle="-", linewidth=1.2, label=f"R̄={result['r_bar']:.4f}")
        ax2.axhline(result["r_lcl"], color="#64748b", linestyle=":", linewidth=1.0, label=f"LCL_R={result['r_lcl']:.4f}")

        ax2.set_xlabel("抽样检测子组序号 (Subgroup Index, n=5)", fontsize=9)
        ax2.set_ylabel(f"样本极差 ({std['unit']})", fontsize=9)
        ax2.grid(True, linestyle=":", alpha=0.5)
        ax2.legend(loc="upper right", fontsize=8, ncol=4)

        self.fig.tight_layout()
        self.draw()


# ==================== 3. 主工作台窗口 ====================

class QualityMainWindow(QMainWindow):
    """生产全流程质量追溯与SPC分析平台主窗口"""

    def __init__(self, db: QualityDatabase, engine: SPCAnalyticsEngine, user_info: Dict[str, Any]):
        super().__init__()
        self.db = db
        self.engine = engine
        self.user_info = user_info
        self.ext_service = QualityExtensionService(db)

        self.setWindowTitle(f"{SOFTWARE_NAME} {SOFTWARE_VERSION}")
        self.resize(1600, 900)
        self._init_ui()
        self._refresh_all()

    def _init_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        root_layout = QVBoxLayout(central)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # 顶部横幅栏
        banner = QFrame()
        banner.setObjectName("TopBanner")
        banner.setFixedHeight(58)
        b_layout = QHBoxLayout(banner)
        b_layout.setContentsMargins(18, 6, 18, 6)

        title_box = QVBoxLayout()
        lbl_t = QLabel(f"{SOFTWARE_NAME}  {SOFTWARE_VERSION}")
        lbl_t.setObjectName("BannerTitle")
        lbl_s = QLabel("IQC/IPQC/OQC全检协同 · Xbar-R实时过程能力(Cpk)监控 · 批次正反向质量谱系追溯")
        lbl_s.setObjectName("BannerSub")
        title_box.addWidget(lbl_t)
        title_box.addWidget(lbl_s)

        user_lbl = QLabel(f"当前登录：{self.user_info['full_name']} | 资质编号：{self.user_info['cert_no']}")
        user_lbl.setStyleSheet("color: #e2e8f0; font-size: 12px; margin-right: 12px;")

        btn_about = QPushButton("关于软件")
        btn_about.setObjectName("SecondaryBtn")
        btn_about.clicked.connect(self._show_about_dialog)

        b_layout.addLayout(title_box)
        b_layout.addStretch()
        b_layout.addWidget(user_lbl)
        b_layout.addWidget(btn_about)
        root_layout.addWidget(banner)

        # 主体多页签工作区
        content_wrap = QWidget()
        c_layout = QVBoxLayout(content_wrap)
        c_layout.setContentsMargins(12, 10, 12, 10)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_spc_tab(), "1. SPC过程能力与控制图分析")
        self.tabs.addTab(self._build_trace_tab(), "2. 全流程批次质量谱系追溯")
        self.tabs.addTab(self._build_inspection_tab(), "3. IQC/IPQC/OQC检验执行台账")
        self.tabs.addTab(self._build_nc_tab(), "4. 不合格品评审与CAPA闭环")
        self.tabs.addTab(self._build_standards_tab(), "5. 关键质量特性(CTQ)标准库")
        self.supplier_tab = SupplierEvaluationTab(self.ext_service)
        self.gauge_tab = GaugeCalibrationTab(self.ext_service, self.user_info)
        self.pareto_tab = DefectParetoTab(self.ext_service, self.user_info, self._list_batch_numbers())
        self.tabs.addTab(self.supplier_tab, "6. 供应商质量绩效")
        self.tabs.addTab(self.gauge_tab, "7. 计量器具校准")
        self.tabs.addTab(self.pareto_tab, "8. 缺陷柏拉图分析")

        c_layout.addWidget(self.tabs)
        root_layout.addWidget(content_wrap)

        # 底部状态栏
        status = QStatusBar()
        status.showMessage(f"软件全称：{SOFTWARE_NAME} {SOFTWARE_VERSION} | 本地质量数据库已连接")
        self.setStatusBar(status)

    # ---------- 页签 1：SPC 过程能力与控制图 ----------
    def _build_spc_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)

        # 顶部控制条
        ctrl_bar = QHBoxLayout()
        ctrl_bar.addWidget(QLabel("选择检验标准与CTQ特性："))
        self.combo_spc_std = QComboBox()
        self.combo_spc_std.setMinimumWidth(340)
        self.combo_spc_std.currentIndexChanged.connect(self._update_spc_view)

        btn_sim_sample = QPushButton("+ 录入新抽检子组 (5件采样)")
        btn_sim_sample.setObjectName("SuccessBtn")
        btn_sim_sample.clicked.connect(self._add_spc_subgroup_sample)

        ctrl_bar.addWidget(self.combo_spc_std)
        ctrl_bar.addSpacing(12)
        ctrl_bar.addWidget(btn_sim_sample)
        ctrl_bar.addStretch()
        layout.addLayout(ctrl_bar)

        # 中部分割区：左侧双联控制图，右侧 Cpk 指数与判异报警面板
        splitter = QSplitter(Qt.Horizontal)

        self.spc_canvas = SPCControlChartCanvas()
        splitter.addWidget(self.spc_canvas)

        right_panel = QWidget()
        r_layout = QVBoxLayout(right_panel)
        r_layout.setContentsMargins(6, 0, 0, 0)

        grp_kpi = QGroupBox("过程能力指数 (Process Capability) 实时评估")
        kpi_form = QFormLayout(grp_kpi)
        self.lbl_spec_range = QLabel("-")
        self.lbl_xbar_r = QLabel("-")
        self.lbl_cp_cpk = QLabel("-")
        self.lbl_cp_cpk.setStyleSheet("font-size: 15px; font-weight: bold; color: #1d4ed8;")
        self.lbl_ppm = QLabel("-")
        self.lbl_cap_grade = QLabel("-")
        self.lbl_cap_grade.setStyleSheet("font-weight: bold;")

        kpi_form.addRow("工程规格公差 (LSL ~ USL)：", self.lbl_spec_range)
        kpi_form.addRow("总均值 (X̿) / 平均极差 (R̄)：", self.lbl_xbar_r)
        kpi_form.addRow("过程能力指数 Cp / Cpk：", self.lbl_cp_cpk)
        kpi_form.addRow("预计过程不良率 (PPM)：", self.lbl_ppm)
        kpi_form.addRow("质量受控等级结论：", self.lbl_cap_grade)
        r_layout.addWidget(grp_kpi)

        grp_anom = QGroupBox("Western Electric 判异准则自动诊断记录")
        anom_layout = QVBoxLayout(grp_anom)
        self.table_spc_anomalies = QTableWidget(0, 4)
        self.table_spc_anomalies.setHorizontalHeaderLabels(["子组号", "关联批次", "触发判异准则", "异常详情描述"])
        self.table_spc_anomalies.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        anom_layout.addWidget(self.table_spc_anomalies)
        r_layout.addWidget(grp_anom)

        splitter.addWidget(right_panel)
        splitter.setSizes([820, 480])
        layout.addWidget(splitter)
        return page

    # ---------- 页签 2：全流程正反向质量谱系追溯 ----------
    def _build_trace_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)

        search_bar = QHBoxLayout()
        search_bar.addWidget(QLabel("正反向质量追溯检索（支持生产批次号 / 工单号 / 原材料炉批号 / 物料编码）："))
        self.edit_trace_kw = QLineEdit()
        self.edit_trace_kw.setPlaceholderText("输入关键字如 BAT-20261125-02 或 RAW-40Cr-A92，留空查询全部批次")
        btn_trace = QPushButton("执行谱系追溯")
        btn_trace.clicked.connect(self._run_trace_search)
        search_bar.addWidget(self.edit_trace_kw)
        search_bar.addWidget(btn_trace)
        layout.addLayout(search_bar)

        grp_b = QGroupBox("1. 生产批次与原材料炉批号绑定谱系")
        b_lay = QVBoxLayout(grp_b)
        self.table_trace_batches = QTableWidget(0, 10)
        self.table_trace_batches.setHorizontalHeaderLabels([
            "生产批次号", "工单号", "物料编码", "产品名称", "原材料炉批号",
            "原材料供应商", "产线单元", "批量/不良数", "质量放行状态", "建批时间"
        ])
        self.table_trace_batches.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        b_lay.addWidget(self.table_trace_batches)
        layout.addWidget(grp_b)

        bottom_split = QSplitter(Qt.Horizontal)

        grp_i = QGroupBox("2. 关联工序检验实绩记录 (IQC/IPQC/OQC)")
        i_lay = QVBoxLayout(grp_i)
        self.table_trace_insp = QTableWidget(0, 7)
        self.table_trace_insp.setHorizontalHeaderLabels(["检验单号", "批次号", "阶段", "检验特性", "抽检/合格数", "实测均值", "判定"])
        self.table_trace_insp.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        i_lay.addWidget(self.table_trace_insp)
        bottom_split.addWidget(grp_i)

        grp_n = QGroupBox("3. 关联不合格品评审与处置单 (NC)")
        n_lay = QVBoxLayout(grp_n)
        self.table_trace_nc = QTableWidget(0, 6)
        self.table_trace_nc.setHorizontalHeaderLabels(["NC单号", "批次号", "缺陷模式", "不良数量", "处置结论", "当前状态"])
        self.table_trace_nc.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        n_lay.addWidget(self.table_trace_nc)
        bottom_split.addWidget(grp_n)

        layout.addWidget(bottom_split)
        return page

    # ---------- 页签 3：IQC/IPQC/OQC 检验执行台账 ----------
    def _build_inspection_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)

        grp_new = QGroupBox("录入新批次质量检验实绩 (自动比对公差带判定 PASS / FAIL)")
        form_row = QHBoxLayout(grp_new)

        self.combo_insp_batch = QComboBox()
        self.combo_insp_std = QComboBox()
        self.spin_sample_cnt = QSpinBox()
        self.spin_sample_cnt.setRange(1, 200)
        self.spin_sample_cnt.setValue(20)
        self.spin_pass_cnt = QSpinBox()
        self.spin_pass_cnt.setRange(0, 200)
        self.spin_pass_cnt.setValue(20)
        self.spin_measured_avg = QDoubleSpinBox()
        self.spin_measured_avg.setDecimals(4)
        self.spin_measured_avg.setRange(-1000.0, 10000.0)
        self.spin_measured_avg.setValue(25.004)
        self.edit_insp_remark = QLineEdit("首检与巡检尺寸受控，符合工艺图纸要求")

        btn_save_insp = QPushButton("提交检验判定结果")
        btn_save_insp.setObjectName("SuccessBtn")
        btn_save_insp.clicked.connect(self._submit_inspection_record)

        form_row.addWidget(QLabel("批次："))
        form_row.addWidget(self.combo_insp_batch)
        form_row.addWidget(QLabel("检验标准："))
        form_row.addWidget(self.combo_insp_std)
        form_row.addWidget(QLabel("抽检数："))
        form_row.addWidget(self.spin_sample_cnt)
        form_row.addWidget(QLabel("合格数："))
        form_row.addWidget(self.spin_pass_cnt)
        form_row.addWidget(QLabel("实测均值："))
        form_row.addWidget(self.spin_measured_avg)
        form_row.addWidget(QLabel("备注："))
        form_row.addWidget(self.edit_insp_remark)
        form_row.addWidget(btn_save_insp)
        layout.addWidget(grp_new)

        self.table_inspections = QTableWidget(0, 10)
        self.table_inspections.setHorizontalHeaderLabels([
            "检验单号", "生产批次号", "检验阶段", "检验项目", "工程规格公差",
            "抽检/合格/不合格", "实测均值", "综合判定", "检验员", "检验时间"
        ])
        self.table_inspections.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        layout.addWidget(self.table_inspections)
        return page

    # ---------- 页签 4：不合格品评审与 CAPA 闭环 ----------
    def _build_nc_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)

        top_bar = QHBoxLayout()
        top_bar.addWidget(QLabel("选中下方“处理中”的不合格品评审单，填写纠正预防措施(CAPA)后点击闭环归档："))
        self.edit_capa_input = QLineEdit()
        self.edit_capa_input.setPlaceholderText("输入纠正预防措施，如：已完成砂轮修整并重新全检，25件全部合格放行")
        btn_close_nc = QPushButton("确认闭环所选 NC 单")
        btn_close_nc.setObjectName("SuccessBtn")
        btn_close_nc.clicked.connect(self._close_selected_nc)
        top_bar.addWidget(self.edit_capa_input)
        top_bar.addWidget(btn_close_nc)
        layout.addLayout(top_bar)

        self.table_nc = QTableWidget(0, 9)
        self.table_nc.setHorizontalHeaderLabels([
            "NC编号", "关联批次号", "产品名称", "缺陷模式描述", "不良数量",
            "根本原因分析", "MRB处置方式", "CAPA纠正预防措施", "单据状态"
        ])
        self.table_nc.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table_nc.setSelectionBehavior(QTableWidget.SelectRows)
        layout.addWidget(self.table_nc)
        return page

    # ---------- 页签 5：关键质量特性 (CTQ) 标准库 ----------
    def _build_standards_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)

        self.table_standards = QTableWidget(0, 10)
        self.table_standards.setHorizontalHeaderLabels([
            "标准编号", "物料编码", "产品名称", "检验阶段", "关键质量特性(CTQ)",
            "规格中心(Target)", "规格上限(USL)", "规格下限(LSL)", "计量单位", "测量器具"
        ])
        self.table_standards.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        layout.addWidget(self.table_standards)
        return page

    # ==================== 数据加载与业务交互处理 ====================

    def _list_batch_numbers(self):
        """获取全部生产批次号，供缺陷登记下拉框使用"""
        with self.db.connect() as conn:
            cur = conn.cursor()
            cur.execute("SELECT batch_no FROM production_batches ORDER BY create_time DESC;")
            return [r["batch_no"] for r in cur.fetchall()]

    def _refresh_all(self):
        self._load_standards_and_combos()
        self._update_spc_view()
        self._run_trace_search()
        self._load_inspections_table()
        self._load_nc_table()

    def _load_standards_and_combos(self):
        with self.db.connect() as conn:
            cur = conn.cursor()
            cur.execute("SELECT * FROM inspection_standards ORDER BY std_id;")
            stds = [dict(r) for r in cur.fetchall()]

            cur.execute("SELECT batch_no, part_name FROM production_batches ORDER BY create_time DESC;")
            batches = [dict(r) for r in cur.fetchall()]

        self.combo_spc_std.blockSignals(True)
        self.combo_spc_std.clear()
        self.combo_insp_std.clear()
        for s in stds:
            label = f"{s['std_id']} | {s['part_name']} - {s['ctq_item']} ({s['inspect_stage']})"
            self.combo_spc_std.addItem(label, s["std_id"])
            self.combo_insp_std.addItem(label, s["std_id"])
        self.combo_spc_std.blockSignals(False)

        self.combo_insp_batch.clear()
        for b in batches:
            self.combo_insp_batch.addItem(f"{b['batch_no']} ({b['part_name']})", b["batch_no"])

        self.table_standards.setRowCount(len(stds))
        for r_idx, s in enumerate(stds):
            vals = [
                s["std_id"], s["part_code"], s["part_name"], s["inspect_stage"],
                s["ctq_item"], f"{s['nominal_val']}", f"{s['usl']}", f"{s['lsl']}",
                s["unit"], s["gauge_tool"]
            ]
            for c_idx, v in enumerate(vals):
                self.table_standards.setItem(r_idx, c_idx, QTableWidgetItem(str(v)))

    def _update_spc_view(self):
        std_id = self.combo_spc_std.currentData()
        if not std_id:
            return
        res = self.engine.compute_xbar_r_analysis(std_id)
        self.spc_canvas.render_charts(res)

        std = res["standard"]
        self.lbl_spec_range.setText(f"{std['lsl']} ~ {std['usl']} {std['unit']} (中心值 {std['nominal_val']})")
        if res.get("has_enough_data"):
            self.lbl_xbar_r.setText(f"X̿ = {res['x_double_bar']} {std['unit']}  |  R̄ = {res['r_bar']} {std['unit']}")
            self.lbl_cp_cpk.setText(f"Cp = {res['cp']:.3f}   |   Cpk = {res['cpk']:.3f}")
            self.lbl_ppm.setText(f"{res['ppm']} PPM (组内 σ = {res['sigma_within']})")
            self.lbl_cap_grade.setText(res["capability_grade"])
            color = "#059669" if res["cpk"] >= 1.33 else ("#d97706" if res["cpk"] >= 1.0 else "#dc2626")
            self.lbl_cap_grade.setStyleSheet(f"font-weight: bold; color: {color};")

            anoms = res["anomalies"]
            self.table_spc_anomalies.setRowCount(len(anoms))
            for i, a in enumerate(anoms):
                self.table_spc_anomalies.setItem(i, 0, QTableWidgetItem(f"第 {a['subgroup_index']} 组"))
                self.table_spc_anomalies.setItem(i, 1, QTableWidgetItem(a["batch_no"]))
                self.table_spc_anomalies.setItem(i, 2, QTableWidgetItem(a["rule"]))
                self.table_spc_anomalies.setItem(i, 3, QTableWidgetItem(a["detail"]))

    def _add_spc_subgroup_sample(self):
        std_id = self.combo_spc_std.currentData()
        if not std_id:
            return
        with self.db.connect() as conn:
            cur = conn.cursor()
            cur.execute("SELECT * FROM inspection_standards WHERE std_id = ?;", (std_id,))
            std = dict(cur.fetchone())
            cur.execute("SELECT COALESCE(MAX(subgroup_index), 0) AS max_idx FROM spc_subgroups WHERE std_id = ?;", (std_id,))
            next_idx = cur.fetchone()["max_idx"] + 1

            nom = float(std["nominal_val"])
            tol = (float(std["usl"]) - float(std["lsl"])) / 6.0
            samples = [round(random.gauss(nom, tol * 0.45), 4) for _ in range(5)]
            xb = round(sum(samples) / 5.0, 4)
            rv = round(max(samples) - min(samples), 4)
            now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

            cur.execute("""
                INSERT INTO spc_subgroups (
                    std_id, batch_no, subgroup_index, sample_time,
                    x1, x2, x3, x4, x5, x_bar, r_range
                ) VALUES (?, 'BAT-20261128-05', ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """, (std_id, next_idx, now_str, *samples, xb, rv))
            conn.commit()

        self._update_spc_view()
        QMessageBox.information(self, "采样录入成功", f"已向 [{std_id}] 录入第 {next_idx} 组抽检样本，X̄={xb}，控制图与 Cpk 已实时刷新。")

    def _run_trace_search(self):
        kw = self.edit_trace_kw.text()
        data = self.engine.trace_by_keyword(kw)

        batches = data["batches"]
        self.table_trace_batches.setRowCount(len(batches))
        for i, b in enumerate(batches):
            vals = [
                b["batch_no"], b["work_order_no"], b["part_code"], b["part_name"],
                b["raw_material_lot"], b["supplier_name"], b["line_code"],
                f"{b['batch_qty']} / {b['defect_qty']}", b["quality_status"], b["create_time"]
            ]
            for c, v in enumerate(vals):
                item = QTableWidgetItem(str(v))
                if c == 8 and v != "合格放行":
                    item.setForeground(QColor("#dc2626"))
                self.table_trace_batches.setItem(i, c, item)

        insps = data["inspections"]
        self.table_trace_insp.setRowCount(len(insps))
        for i, r in enumerate(insps):
            vals = [
                r["record_id"], r["batch_no"], r["inspect_stage"], r["ctq_item"],
                f"{r['sample_count']} / {r['pass_count']}", f"{r['measured_avg']} {r['unit']}", r["result_flag"]
            ]
            for c, v in enumerate(vals):
                self.table_trace_insp.setItem(i, c, QTableWidgetItem(str(v)))

        ncs = data["nonconformances"]
        self.table_trace_nc.setRowCount(len(ncs))
        for i, n in enumerate(ncs):
            vals = [n["nc_id"], n["batch_no"], n["defect_mode"], n["defect_qty"], n["disposition"], n["status"]]
            for c, v in enumerate(vals):
                self.table_trace_nc.setItem(i, c, QTableWidgetItem(str(v)))

    def _load_inspections_table(self):
        with self.db.connect() as conn:
            cur = conn.cursor()
            cur.execute("""
                SELECT r.*, s.ctq_item, s.lsl, s.usl, s.unit
                FROM inspection_records r
                JOIN inspection_standards s ON r.std_id = s.std_id
                ORDER BY r.inspect_time DESC;
            """)
            rows = [dict(r) for r in cur.fetchall()]

        self.table_inspections.setRowCount(len(rows))
        for i, r in enumerate(rows):
            vals = [
                r["record_id"], r["batch_no"], r["inspect_stage"], r["ctq_item"],
                f"{r['lsl']} ~ {r['usl']} {r['unit']}",
                f"{r['sample_count']} / {r['pass_count']} / {r['fail_count']}",
                f"{r['measured_avg']} {r['unit']}", r["result_flag"],
                r["inspector_name"], r["inspect_time"]
            ]
            for c, v in enumerate(vals):
                item = QTableWidgetItem(str(v))
                if c == 7:
                    item.setForeground(QColor("#059669" if v == "PASS" else "#dc2626"))
                self.table_inspections.setItem(i, c, item)

    def _submit_inspection_record(self):
        batch_no = self.combo_insp_batch.currentData()
        std_id = self.combo_insp_std.currentData()
        s_cnt = self.spin_sample_cnt.value()
        p_cnt = min(self.spin_pass_cnt.value(), s_cnt)
        f_cnt = s_cnt - p_cnt
        avg_val = self.spin_measured_avg.value()

        with self.db.connect() as conn:
            cur = conn.cursor()
            cur.execute("SELECT * FROM inspection_standards WHERE std_id = ?;", (std_id,))
            std = dict(cur.fetchone())
            in_spec = (float(std["lsl"]) <= avg_val <= float(std["usl"])) and (f_cnt == 0)
            flag = "PASS" if in_spec else "FAIL"
            rec_id = f"INS-{datetime.now().strftime('%H%M%S')}"
            now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

            cur.execute("""
                INSERT INTO inspection_records VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """, (
                rec_id, batch_no, std_id, std["inspect_stage"], s_cnt, p_cnt, f_cnt,
                avg_val, flag, self.user_info["full_name"].split("（")[0], now_str,
                self.edit_insp_remark.text().strip()
            ))
            conn.commit()

        self._load_inspections_table()
        self._run_trace_search()
        QMessageBox.information(self, "检验单已保存", f"检验单 [{rec_id}] 已归档，自动公差判定结果：{flag}")

    def _load_nc_table(self):
        with self.db.connect() as conn:
            cur = conn.cursor()
            cur.execute("SELECT * FROM nonconformance_orders ORDER BY report_time DESC;")
            rows = [dict(r) for r in cur.fetchall()]

        self.table_nc.setRowCount(len(rows))
        for i, r in enumerate(rows):
            vals = [
                r["nc_id"], r["batch_no"], r["part_name"], r["defect_mode"],
                r["defect_qty"], r["root_cause"], r["disposition"], r["capa_action"], r["status"]
            ]
            for c, v in enumerate(vals):
                item = QTableWidgetItem(str(v))
                if c == 8:
                    item.setForeground(QColor("#dc2626" if v == "处理中" else "#059669"))
                self.table_nc.setItem(i, c, item)

    def _close_selected_nc(self):
        row = self.table_nc.currentRow()
        if row < 0:
            QMessageBox.warning(self, "提示", "请先在表格中点击选中一条不合格品评审单。")
            return
        nc_id = self.table_nc.item(row, 0).text()
        capa_text = self.edit_capa_input.text().strip()
        if not capa_text:
            QMessageBox.warning(self, "提示", "请先填写纠正预防措施 (CAPA) 内容后再执行闭环。")
            return

        with self.db.connect() as conn:
            cur = conn.cursor()
            cur.execute(
                "UPDATE nonconformance_orders SET capa_action = ?, status = '已关闭' WHERE nc_id = ?;",
                (capa_text, nc_id)
            )
            conn.commit()

        self._load_nc_table()
        self._run_trace_search()
        self.supplier_tab.refresh()
        QMessageBox.information(self, "闭环成功", f"不合格品评审单 [{nc_id}] 已完成 CAPA 验证并关闭。")

    def _show_about_dialog(self):
        QMessageBox.about(
            self,
            f"关于 {SOFTWARE_NAME}",
            f"<b>软件名称：</b>{SOFTWARE_NAME} {SOFTWARE_VERSION}<br>"
            f"<b>发布版本：</b>{SOFTWARE_VERSION} (正式版)<br>"
            f"<b>功能定位：</b>全流程质量检验协同、Xbar-R过程能力评估与批次谱系追溯<br>"
            f"<b>技术架构：</b>Python + PySide6 桌面GUI + Matplotlib + SQLite<br>"
            f"<b>执行标准：</b>GB/T 4091-2001 常规控制图 / ISO 22514 过程能力评估<br>"
            f"<b>著作权人：</b>{COPYRIGHT_OWNER}"
        )


def main():
    app = QApplication(sys.argv)
    app.setStyleSheet(DESKTOP_QSS)

    db = QualityDatabase()
    login_dlg = LoginDialog(db)
    if login_dlg.exec() != QDialog.Accepted or not login_dlg.user_info:
        sys.exit(0)

    engine = SPCAnalyticsEngine(db)
    win = QualityMainWindow(db, engine, login_dlg.user_info)
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()