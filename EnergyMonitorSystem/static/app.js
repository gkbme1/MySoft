/**
 * 软件名称：工厂综合能源监测与能效分析系统 V1.0
 * 模块名称：前端交互控制器与数据可视化渲染引擎 (app.js)
 * 版权声明：Copyright (c) 2026 李贵书 版权所有
 * 功能描述：管理登录状态、多视图切换、ECharts图表动态渲染、实时抄表触发、
 *           表计台账增删改查、越限告警工单确认闭环及技改项目登记。
 */

const AppState = {
    currentUser: null,
    charts: {
        trend: null,
        mediumPie: null,
        touBar: null,
        workshopBar: null,
        budgetBar: null,
        carbonTrend: null,
        carbonScope: null
    }
};

// ==================== 通用工具函数 ====================

function showToast(message) {
    const el = document.getElementById("toast-msg");
    el.textContent = message;
    el.classList.remove("hidden");
    setTimeout(() => el.classList.add("hidden"), 3200);
}

async function apiRequest(url, options = {}) {
    const resp = await fetch(url, {
        headers: {
            "Content-Type": "application/json",
            "X-Operator": AppState.currentUser ? AppState.currentUser.username : "anonymous"
        },
        ...options
    });
    const data = await resp.json();
    if (!resp.ok) {
        throw new Error(data.detail || "接口请求异常");
    }
    return data;
}

function openModal(modalId) {
    document.getElementById(modalId).classList.remove("hidden");
}

function closeModal(modalId) {
    document.getElementById(modalId).classList.add("hidden");
}

// ==================== 1. 登录与导航视图切换 ====================

document.getElementById("login-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const username = document.getElementById("username").value.trim();
    const password = document.getElementById("password").value.trim();
    const errBox = document.getElementById("login-error");
    errBox.textContent = "";

    try {
        const res = await apiRequest("/api/auth/login", {
            method: "POST",
            body: JSON.stringify({ username, password })
        });
        AppState.currentUser = res.user;
        document.getElementById("current-user-name").textContent = `${res.user.real_name} (${res.user.department})`;
        document.getElementById("link-export-report").href = `/api/export/report?operator=${encodeURIComponent(res.user.username)}`;
        document.getElementById("login-overlay").classList.add("hidden");
        document.getElementById("app-shell").classList.remove("hidden");
        initCharts();
        await refreshAllViews();
        showToast(`欢迎登录工厂综合能源监测与能效分析系统 V1.0`);
    } catch (err) {
        errBox.textContent = err.message;
    }
});

document.getElementById("btn-logout").addEventListener("click", () => {
    AppState.currentUser = null;
    document.getElementById("app-shell").classList.add("hidden");
    document.getElementById("login-overlay").classList.remove("hidden");
});

document.querySelectorAll(".nav-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
        document.querySelectorAll(".nav-btn").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");

        const target = btn.getAttribute("data-view");
        document.querySelectorAll(".view-section").forEach((sec) => sec.classList.remove("active"));
        document.getElementById(`view-${target}`).classList.add("active");

        // 切换视图时调整图表尺寸并加载最新数据
        Object.values(AppState.charts).forEach((c) => c && c.resize());
        if (target === "dashboard") await loadDashboardData();
        if (target === "meters") await loadMetersData();
        if (target === "tou") await loadTouData();
        if (target === "workshop") await loadWorkshopData();
        if (target === "alarms") await loadAlarmsData();
        if (target === "projects") await loadProjectsData();
        if (target === "budget") await loadBudgetData();
        if (target === "carbon") await loadCarbonData();
        if (target === "admin") await loadAdminData();
    });
});

document.querySelectorAll("[data-close]").forEach((btn) => {
    btn.addEventListener("click", () => closeModal(btn.getAttribute("data-close")));
});

// ==================== 2. ECharts 初始化与驾驶舱渲染 ====================

function initCharts() {
    AppState.charts.trend = echarts.init(document.getElementById("chart-hourly-trend"));
    AppState.charts.mediumPie = echarts.init(document.getElementById("chart-medium-pie"));
    AppState.charts.touBar = echarts.init(document.getElementById("chart-tou-bar"));
    AppState.charts.workshopBar = echarts.init(document.getElementById("chart-workshop-bar"));
    AppState.charts.budgetBar = echarts.init(document.getElementById("chart-budget-bar"));
    AppState.charts.carbonTrend = echarts.init(document.getElementById("chart-carbon-trend"));
    AppState.charts.carbonScope = echarts.init(document.getElementById("chart-carbon-scope"));

    window.addEventListener("resize", () => {
        Object.values(AppState.charts).forEach((c) => c && c.resize());
    });
}

async function loadDashboardData() {
    const days = document.getElementById("kpi-days-select").value;
    const kpi = await apiRequest(`/api/dashboard/kpi?days=${days}`);

    document.getElementById("kpi-tce").innerHTML = `${kpi.total_tce_tons.toFixed(3)} <span class="unit">tce</span>`;
    const momEl = document.getElementById("kpi-mom");
    momEl.textContent = `${kpi.tce_mom_percent >= 0 ? "+" : ""}${kpi.tce_mom_percent}%`;
    momEl.className = kpi.tce_mom_percent > 0 ? "text-red" : "text-emerald";

    document.getElementById("kpi-cost").textContent = `¥ ${kpi.total_cost_rmb.toLocaleString("zh-CN", { minimumFractionDigits: 2 })}`;
    document.getElementById("kpi-carbon").innerHTML = `${kpi.total_carbon_tons.toFixed(3)} <span class="unit">tCO₂</span>`;
    document.getElementById("kpi-meters").textContent = `${kpi.meter_online} / ${kpi.meter_total}`;
    document.getElementById("kpi-alarms").textContent = kpi.unack_alarms;
    document.getElementById("nav-alarm-badge").textContent = kpi.unack_alarms;

    // 渲染分介质台账表
    const tbody = document.getElementById("tbody-medium-breakdown");
    tbody.innerHTML = kpi.medium_breakdown.map((m) => `
        <tr>
            <td><strong>${m.medium_code}</strong></td>
            <td>${m.medium_name}</td>
            <td>${m.unit}</td>
            <td>${m.consumption.toLocaleString()}</td>
            <td class="text-cyan"><strong>${m.tce_tons.toFixed(3)}</strong></td>
            <td>${m.carbon_tons.toFixed(3)}</td>
            <td class="text-amber">¥ ${m.cost_rmb.toFixed(2)}</td>
        </tr>
    `).join("");

    // 渲染折标煤饼图
    AppState.charts.mediumPie.setOption({
        tooltip: { trigger: "item", formatter: "{b}: {c} tce ({d}%)" },
        legend: { bottom: 0, textStyle: { color: "#94a3b8", fontSize: 11 } },
        series: [{
            type: "pie",
            radius: ["42%", "68%"],
            center: ["50%", "44%"],
            itemStyle: { borderRadius: 5, borderColor: "#111827", borderWidth: 2 },
            label: { color: "#e2e8f0", fontSize: 11 },
            data: kpi.medium_breakdown.map((m) => ({
                name: m.medium_name,
                value: m.tce_tons
            }))
        }]
    });

    await loadHourlyTrendChart();
}

async function loadHourlyTrendChart() {
    const medium = document.getElementById("trend-medium-select").value;
    const hours = document.getElementById("trend-hours-select").value;
    const trend = await apiRequest(`/api/dashboard/trend?hours=${hours}&medium_code=${medium}`);

    AppState.charts.trend.setOption({
        tooltip: { trigger: "axis" },
        grid: { left: 55, right: 20, top: 30, bottom: 32 },
        xAxis: {
            type: "category",
            data: trend.timestamps,
            axisLabel: { color: "#94a3b8", fontSize: 11 },
            axisLine: { lineStyle: { color: "#334155" } }
        },
        yAxis: {
            type: "value",
            name: trend.unit,
            nameTextStyle: { color: "#94a3b8", fontSize: 11 },
            axisLabel: { color: "#94a3b8", fontSize: 11 },
            splitLine: { lineStyle: { color: "#1e293b" } }
        },
        series: [{
            name: "负荷消耗量",
            type: "line",
            smooth: true,
            symbol: "none",
            lineStyle: { width: 2.5, color: "#06b6d4" },
            areaStyle: {
                color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
                    { offset: 0, color: "rgba(6, 182, 212, 0.38)" },
                    { offset: 1, color: "rgba(6, 182, 212, 0.02)" }
                ])
            },
            data: trend.values
        }]
    });
}

document.getElementById("kpi-days-select").addEventListener("change", loadDashboardData);
document.getElementById("trend-medium-select").addEventListener("change", loadHourlyTrendChart);
document.getElementById("trend-hours-select").addEventListener("change", loadHourlyTrendChart);

// ==================== 3. 智能表计台账管理 ====================

async function loadMetersData() {
    const med = document.getElementById("filter-meter-medium").value;
    const ws = document.getElementById("filter-meter-workshop").value;
    const data = await apiRequest(`/api/meters?medium_code=${med}&workshop_id=${ws}`);

    const tbody = document.getElementById("tbody-meters");
    tbody.innerHTML = data.items.map((m) => {
        const isOver = m.latest_power > m.rated_power;
        const statusTag = m.online_status === 1
            ? `<span class="tag tag-green">在线采集</span>`
            : (m.online_status === 2 ? `<span class="tag tag-amber">停机检修</span>` : `<span class="tag tag-red">通讯离线</span>`);
        const extraMetric = m.medium_code === "ELEC"
            ? `PF: ${(m.latest_pf || 0.95).toFixed(3)}`
            : `${(m.latest_pressure || 0.72).toFixed(2)} MPa`;

        return `
            <tr>
                <td><strong>${m.meter_id}</strong></td>
                <td>${m.meter_name}</td>
                <td>${m.workshop_name}</td>
                <td>${m.medium_name}</td>
                <td>${m.protocol_type}</td>
                <td>${m.rated_power} ${m.unit}/h</td>
                <td class="${isOver ? "text-red" : "text-cyan"}"><strong>${(m.latest_power || 0).toFixed(2)}</strong></td>
                <td>${(m.latest_cumulative || 0).toLocaleString()}</td>
                <td>${extraMetric}</td>
                <td>${statusTag}</td>
                <td>
                    <button class="btn-sm" onclick="toggleMeterStatus('${m.meter_id}', ${m.online_status === 1 ? 2 : 1})">
                        ${m.online_status === 1 ? "设检修" : "恢复在线"}
                    </button>
                </td>
            </tr>
        `;
    }).join("");
}

async function toggleMeterStatus(meterId, targetStatus) {
    await apiRequest(`/api/meters/${meterId}/status`, {
        method: "PATCH",
        body: JSON.stringify({ online_status: targetStatus })
    });
    showToast(`表计 ${meterId} 状态已更新`);
    await loadMetersData();
}

document.getElementById("filter-meter-medium").addEventListener("change", loadMetersData);
document.getElementById("filter-meter-workshop").addEventListener("change", loadMetersData);
document.getElementById("btn-open-add-meter").addEventListener("click", () => openModal("modal-add-meter"));

document.getElementById("form-add-meter").addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    const payload = {
        meter_id: fd.get("meter_id").trim(),
        meter_name: fd.get("meter_name").trim(),
        medium_code: fd.get("medium_code"),
        workshop_id: fd.get("workshop_id"),
        install_location: fd.get("install_location").trim(),
        protocol_type: fd.get("protocol_type"),
        ct_ratio: Number(fd.get("ct_ratio")),
        rated_power: Number(fd.get("rated_power"))
    };
    try {
        await apiRequest("/api/meters", { method: "POST", body: JSON.stringify(payload) });
        closeModal("modal-add-meter");
        e.target.reset();
        showToast(`表计 ${payload.meter_id} 已成功接入系统`);
        await loadMetersData();
    } catch (err) {
        alert(err.message);
    }
});

// ==================== 4. 尖峰平谷分时电费分析 ====================

async function loadTouData() {
    const data = await apiRequest("/api/analysis/tou?days=7");
    document.getElementById("tou-summary-text").textContent =
        `近7日总用电量：${data.total_kwh.toLocaleString()} kWh | 分时总电费：¥ ${data.total_elec_cost.toLocaleString("zh-CN", { minimumFractionDigits: 2 })}`;

    AppState.charts.touBar.setOption({
        tooltip: { trigger: "axis" },
        legend: { data: ["用电量 (kWh)", "电费支出 (元)"], textStyle: { color: "#94a3b8" } },
        grid: { left: 60, right: 60, top: 40, bottom: 32 },
        xAxis: {
            type: "category",
            data: data.periods.map((p) => `${p.period_name}\n(${p.ratio_percent}%)`),
            axisLabel: { color: "#e2e8f0" }
        },
        yAxis: [
            { type: "value", name: "kWh", axisLabel: { color: "#94a3b8" }, splitLine: { lineStyle: { color: "#1e293b" } } },
            { type: "value", name: "元", axisLabel: { color: "#94a3b8" }, splitLine: { show: false } }
        ],
        series: [
            {
                name: "用电量 (kWh)",
                type: "bar",
                barWidth: 28,
                itemStyle: { color: "#3b82f6", borderRadius: [4, 4, 0, 0] },
                data: data.periods.map((p) => p.kwh)
            },
            {
                name: "电费支出 (元)",
                type: "bar",
                yAxisIndex: 1,
                barWidth: 28,
                itemStyle: { color: "#f59e0b", borderRadius: [4, 4, 0, 0] },
                data: data.periods.map((p) => p.cost_rmb)
            }
        ]
    });

    const adviceMap = {
        "尖峰时段": "严控非连续大功率辅机启停，避峰运行",
        "高峰时段": "优化热处理炉保温排程，降低同时系数",
        "平段时段": "维持常规生产节拍，保持高功率因数",
        "低谷时段": "优先安排高耗能批次加工与储冷/储气"
    };

    document.getElementById("tbody-tou-rules").innerHTML = data.tariff_schedule.map((r) => `
        <tr>
            <td><span class="tag" style="background:${r.color_tag}33;color:${r.color_tag}">${r.period_name}</span></td>
            <td>${String(r.start_hour).padStart(2, "0")}:00 - ${String(r.end_hour).padStart(2, "0")}:00</td>
            <td><strong>¥ ${r.price_per_kwh.toFixed(4)}</strong></td>
            <td>${adviceMap[r.period_name] || "按标准计划执行"}</td>
        </tr>
    `).join("");
}

// ==================== 5. 车间单耗对标分析 ====================

async function loadWorkshopData() {
    const data = await apiRequest("/api/analysis/workshops?days=7");
    const items = data.items;

    AppState.charts.workshopBar.setOption({
        tooltip: { trigger: "axis" },
        legend: { data: ["实际单耗 (kgce/单位)", "定额目标单耗 (kgce/单位)"], textStyle: { color: "#94a3b8" } },
        grid: { left: 55, right: 25, top: 36, bottom: 30 },
        xAxis: {
            type: "category",
            data: items.map((i) => i.workshop_name),
            axisLabel: { color: "#e2e8f0" }
        },
        yAxis: {
            type: "value",
            name: "kgce/单位",
            axisLabel: { color: "#94a3b8" },
            splitLine: { lineStyle: { color: "#1e293b" } }
        },
        series: [
            {
                name: "实际单耗 (kgce/单位)",
                type: "bar",
                barWidth: 26,
                itemStyle: { color: "#06b6d4" },
                data: items.map((i) => i.actual_unit_energy)
            },
            {
                name: "定额目标单耗 (kgce/单位)",
                type: "bar",
                barWidth: 26,
                itemStyle: { color: "#64748b" },
                data: items.map((i) => i.target_unit_energy)
            }
        ]
    });

    document.getElementById("tbody-workshops").innerHTML = items.map((w) => {
        const tagCls = w.status === "超标预警" ? "tag-red" : (w.status === "达标优秀" ? "tag-green" : "tag-blue");
        return `
            <tr>
                <td><strong>${w.workshop_id}</strong></td>
                <td>${w.workshop_name}</td>
                <td>${w.process_type}</td>
                <td>${w.manager_name}</td>
                <td>${w.total_tce_tons.toFixed(3)}</td>
                <td>${w.qualified_output.toLocaleString()}</td>
                <td class="text-cyan"><strong>${w.actual_unit_energy.toFixed(2)}</strong></td>
                <td>${w.target_unit_energy.toFixed(2)}</td>
                <td class="${w.deviation_percent > 0 ? "text-red" : "text-emerald"}">
                    ${w.deviation_percent >= 0 ? "+" : ""}${w.deviation_percent}%
                </td>
                <td><span class="tag ${tagCls}">${w.status}</span></td>
            </tr>
        `;
    }).join("");
}

// ==================== 6. 告警中心与节能技改 ====================

async function loadAlarmsData() {
    const status = document.getElementById("filter-alarm-status").value;
    const data = await apiRequest(`/api/alarms?ack_status=${status}`);

    document.getElementById("tbody-alarms").innerHTML = data.items.map((a) => {
        const sevCls = a.severity === "严重" ? "tag-red" : (a.severity === "警告" ? "tag-amber" : "tag-blue");
        const stText = a.ack_status === 0 ? "待响应" : (a.ack_status === 1 ? "已确认" : "已闭环");
        const stCls = a.ack_status === 0 ? "tag-red" : (a.ack_status === 1 ? "tag-amber" : "tag-green");

        return `
            <tr>
                <td><strong>${a.alarm_id}</strong></td>
                <td>${a.trigger_time}</td>
                <td>${a.workshop_name}</td>
                <td>${a.meter_name} (${a.meter_id})</td>
                <td>${a.alarm_type}</td>
                <td><span class="tag ${sevCls}">${a.severity}</span></td>
                <td><span class="text-red">${a.trigger_value}</span> / ${a.limit_value}</td>
                <td><span class="tag ${stCls}">${stText}</span></td>
                <td>${a.handler_remark || "-"}</td>
                <td>
                    ${a.ack_status < 2 ? `<button class="btn-sm" onclick="handleAckAlarm('${a.alarm_id}')">闭环处置</button>` : "已归档"}
                </td>
            </tr>
        `;
    }).join("");
}

async function handleAckAlarm(alarmId) {
    const remark = prompt(`请输入告警单 [${alarmId}] 的现场排查与处置措施：`, "已现场核查设备负荷并调整运行参数，指标恢复正常");
    if (!remark) return;
    await apiRequest(`/api/alarms/${alarmId}/ack`, {
        method: "POST",
        body: JSON.stringify({ ack_status: 2, handler_remark: remark })
    });
    showToast(`告警单 ${alarmId} 已闭环归档`);
    await loadAlarmsData();
    await loadDashboardData();
}

document.getElementById("filter-alarm-status").addEventListener("change", loadAlarmsData);

async function loadProjectsData() {
    const data = await apiRequest("/api/projects");
    document.getElementById("tbody-projects").innerHTML = data.items.map((p) => `
        <tr>
            <td><strong>${p.project_id}</strong></td>
            <td>${p.project_name}</td>
            <td>${p.workshop_name}</td>
            <td>${p.medium_name}</td>
            <td>${p.invest_amount.toFixed(1)}</td>
            <td class="text-emerald"><strong>${p.est_annual_save_tce.toFixed(1)}</strong></td>
            <td class="text-amber"><strong>${p.est_annual_save_rmb.toFixed(1)}</strong></td>
            <td>${p.payback_years} 年</td>
            <td><span class="tag tag-blue">${p.project_status}</span></td>
        </tr>
    `).join("");
}

document.getElementById("btn-open-add-project").addEventListener("click", () => openModal("modal-add-project"));
document.getElementById("form-add-project").addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    const payload = {
        project_id: fd.get("project_id").trim(),
        project_name: fd.get("project_name").trim(),
        workshop_id: fd.get("workshop_id"),
        medium_code: fd.get("medium_code"),
        invest_amount: Number(fd.get("invest_amount")),
        est_annual_save_tce: Number(fd.get("est_annual_save_tce")),
        est_annual_save_rmb: Number(fd.get("est_annual_save_rmb")),
        start_date: fd.get("start_date"),
        project_status: "立项评估中"
    };
    await apiRequest("/api/projects", { method: "POST", body: JSON.stringify(payload) });
    closeModal("modal-add-project");
    e.target.reset();
    showToast(`节能项目 ${payload.project_id} 已登记`);
    await loadProjectsData();
});

// ==================== 7. 实时采集仿真与“关于系统” ====================

document.getElementById("btn-poll-now").addEventListener("click", async () => {
    const res = await apiRequest("/api/realtime/poll", { method: "POST" });
    showToast(`实时抄表完成：轮询 ${res.polled_meters} 台表计，新触发告警 ${res.triggered_alarms} 条`);
    await refreshAllViews();
});

document.getElementById("btn-about").addEventListener("click", async () => {
    const info = await apiRequest("/api/system/about");
    document.getElementById("about-detail-box").innerHTML = `
        <p><strong>软件名称：</strong>${info.full_title}</p>
        <p><strong>发布版本：</strong>${info.version} (正式版)</p>
        <p><strong>功能定位：</strong>多能源介质实时监测、分时电费核算与车间单耗对标分析</p>
        <p><strong>技术架构：</strong>${info.architecture}</p>
        <p><strong>执行标准：</strong>${info.standard_ref}</p>
        <p><strong>著作权人：</strong>${info.developer}</p>
        <p><strong>服务时间：</strong>${info.server_time}</p>
    `;
    openModal("modal-about");
});

async function refreshAllViews() {
    await loadDashboardData();
    await loadMetersData();
    await loadTouData();
    await loadWorkshopData();
    await loadAlarmsData();
    await loadProjectsData();
}