/**
 * 软件名称：工厂综合能源监测与能效分析系统 V1.0
 * 模块名称：能耗预算管控、碳排放核算与系统管理前端控制器 (planning.js)
 * 版权声明：Copyright (c) 2026 李贵书 版权所有
 * 功能描述：渲染月度能耗预算执行台账与执行率对比图、预算编制弹窗提交，
 *           碳排放逐日趋势与核算范围构成图表、分介质/分车间排放明细，
 *           以及操作员账号新增、启停、口令重置与系统操作审计日志检索。
 */

// ==================== 通用格式化工具 ====================

function formatMoney(value) {
    return `¥ ${Number(value || 0).toLocaleString("zh-CN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

function formatNumber(value, digits = 1) {
    return Number(value || 0).toLocaleString("zh-CN", { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

function currentMonthStr() {
    const d = new Date();
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
}

function budgetStatusClass(status) {
    if (status === "预计超支") return "tag-red";
    if (status === "临界预警") return "tag-amber";
    return "tag-green";
}

function rateColorClass(rate) {
    if (rate > 100) return "text-red";
    if (rate >= 90) return "text-amber";
    return "text-emerald";
}

// ==================== 1. 能耗预算管控 ====================

async function loadBudgetData() {
    const monthInput = document.getElementById("budget-month-input");
    if (!monthInput.value) monthInput.value = currentMonthStr();
    const data = await apiRequest(`/api/budget/plans?plan_month=${monthInput.value}`);
    const sum = data.summary;

    document.getElementById("budget-kpi-total").textContent = formatMoney(sum.total_budget_cost);
    document.getElementById("budget-kpi-count").textContent = sum.plan_count;
    document.getElementById("budget-kpi-actual").textContent = formatMoney(sum.total_actual_cost);
    document.getElementById("budget-kpi-rate").textContent = `${sum.overall_exec_rate.toFixed(1)}%`;
    document.getElementById("budget-kpi-forecast").textContent = formatMoney(sum.total_forecast_cost);
    document.getElementById("budget-kpi-warn").textContent = sum.warn_count;

    renderBudgetChart(data.items);

    if (data.items.length === 0) {
        document.getElementById("tbody-budget").innerHTML =
            `<tr><td colspan="11" style="text-align:center">该月份暂无预算数据，请点击“编制/调整预算”录入</td></tr>`;
        return;
    }

    document.getElementById("tbody-budget").innerHTML = data.items.map((b) => `
        <tr>
            <td>${b.workshop_name}</td>
            <td>${b.medium_name}</td>
            <td>${formatNumber(b.budget_qty)} ${b.unit}</td>
            <td>${formatNumber(b.budget_cost, 2)}</td>
            <td>${formatNumber(b.actual_qty)} ${b.unit}</td>
            <td>${formatNumber(b.actual_cost, 2)}</td>
            <td class="${rateColorClass(b.exec_rate)}"><strong>${b.exec_rate.toFixed(1)}%</strong></td>
            <td>${formatNumber(b.forecast_qty)} ${b.unit}</td>
            <td class="${rateColorClass(b.forecast_rate)}"><strong>${b.forecast_rate.toFixed(1)}%</strong></td>
            <td><span class="tag ${budgetStatusClass(b.status)}">${b.status}</span></td>
            <td>${b.compiler}</td>
        </tr>
    `).join("");
}

function renderBudgetChart(items) {
    // 以“车间-介质”为横轴类别，对比当前执行率与月末预测执行率
    const categories = items.map((i) => `${i.workshop_id}\n${i.medium_name}`);
    AppState.charts.budgetBar.setOption({
        tooltip: { trigger: "axis" },
        legend: { data: ["当前执行率 (%)", "月末预测执行率 (%)"], textStyle: { color: "#94a3b8" } },
        grid: { left: 50, right: 20, top: 36, bottom: 48 },
        xAxis: {
            type: "category",
            data: categories,
            axisLabel: { color: "#e2e8f0", fontSize: 10, interval: 0 }
        },
        yAxis: {
            type: "value",
            name: "%",
            axisLabel: { color: "#94a3b8" },
            splitLine: { lineStyle: { color: "#1e293b" } }
        },
        series: [
            {
                name: "当前执行率 (%)",
                type: "bar",
                barWidth: 14,
                itemStyle: { color: "#06b6d4" },
                data: items.map((i) => i.exec_rate)
            },
            {
                name: "月末预测执行率 (%)",
                type: "bar",
                barWidth: 14,
                itemStyle: {
                    color: (p) => (p.value > 100 ? "#ef4444" : (p.value >= 90 ? "#f59e0b" : "#10b981"))
                },
                data: items.map((i) => i.forecast_rate),
                markLine: {
                    symbol: "none",
                    lineStyle: { color: "#ef4444", type: "dashed" },
                    label: { color: "#ef4444", position: "insideEndTop", formatter: "预算线 100%" },
                    data: [{ yAxis: 100 }]
                }
            }
        ]
    }, true);
}

document.getElementById("btn-budget-query").addEventListener("click", loadBudgetData);

document.getElementById("btn-open-add-budget").addEventListener("click", () => {
    const form = document.getElementById("form-add-budget");
    form.plan_month.value = document.getElementById("budget-month-input").value || currentMonthStr();
    openModal("modal-add-budget");
});

document.getElementById("form-add-budget").addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    const payload = {
        plan_month: fd.get("plan_month"),
        workshop_id: fd.get("workshop_id"),
        medium_code: fd.get("medium_code"),
        budget_qty: Number(fd.get("budget_qty")),
        remark: (fd.get("remark") || "").trim()
    };
    try {
        const res = await apiRequest("/api/budget/plans", { method: "POST", body: JSON.stringify(payload) });
        closeModal("modal-add-budget");
        showToast(`预算已保存，折算预算费用 ${formatMoney(res.budget_cost)}`);
        document.getElementById("budget-month-input").value = payload.plan_month;
        await loadBudgetData();
    } catch (err) {
        showToast(`预算保存失败：${err.message}`);
    }
});

// ==================== 2. 碳排放核算 ====================

async function loadCarbonData() {
    const days = document.getElementById("carbon-days-select").value;
    const data = await apiRequest(`/api/carbon/report?days=${days}`);

    document.getElementById("carbon-kpi-total").innerHTML = `${data.total_carbon_tons.toFixed(3)} <span class="unit">tCO₂</span>`;
    document.getElementById("carbon-kpi-daily").innerHTML = `${data.avg_daily_carbon_tons.toFixed(3)} <span class="unit">tCO₂/d</span>`;
    document.getElementById("carbon-kpi-intensity").textContent = data.carbon_intensity.toFixed(3);

    const scope1 = data.scopes.filter((s) => s.scope.startsWith("范围一")).reduce((a, s) => a + s.carbon_tons, 0);
    const scope2 = data.scopes.filter((s) => s.scope.startsWith("范围二")).reduce((a, s) => a + s.carbon_tons, 0);
    const total = data.total_carbon_tons || 1;
    document.getElementById("carbon-kpi-scope").textContent =
        `${(scope1 / total * 100).toFixed(1)}% / ${(scope2 / total * 100).toFixed(1)}%`;

    AppState.charts.carbonTrend.setOption({
        tooltip: { trigger: "axis" },
        grid: { left: 55, right: 20, top: 30, bottom: 32 },
        xAxis: {
            type: "category",
            data: data.daily_trend.dates,
            axisLabel: { color: "#94a3b8" }
        },
        yAxis: {
            type: "value",
            name: "tCO₂",
            axisLabel: { color: "#94a3b8" },
            splitLine: { lineStyle: { color: "#1e293b" } }
        },
        series: [{
            name: "碳排放量",
            type: "bar",
            barWidth: 28,
            itemStyle: { color: "#10b981", borderRadius: [4, 4, 0, 0] },
            label: { show: true, position: "top", color: "#e2e8f0", fontSize: 10 },
            data: data.daily_trend.values
        }]
    }, true);

    AppState.charts.carbonScope.setOption({
        tooltip: { trigger: "item", formatter: "{b}<br/>{c} tCO₂ ({d}%)" },
        legend: { bottom: 0, orient: "vertical", textStyle: { color: "#94a3b8", fontSize: 10 } },
        series: [{
            type: "pie",
            radius: ["24%", "44%"],
            center: ["50%", "30%"],
            itemStyle: { borderRadius: 5, borderColor: "#111827", borderWidth: 2 },
            label: { color: "#e2e8f0", fontSize: 10, formatter: "{d}%" },
            data: data.scopes.map((s) => ({ name: s.scope, value: s.carbon_tons }))
        }]
    }, true);

    document.getElementById("tbody-carbon-medium").innerHTML = data.mediums.map((m) => `
        <tr>
            <td>${m.medium_name}</td>
            <td>${m.scope}</td>
            <td>${formatNumber(m.consumption)} ${m.unit}</td>
            <td>${m.carbon_factor}</td>
            <td class="text-emerald"><strong>${m.carbon_tons.toFixed(3)}</strong></td>
            <td>${m.share_percent.toFixed(1)}%</td>
        </tr>
    `).join("");

    document.getElementById("tbody-carbon-workshop").innerHTML = data.workshops.map((w) => `
        <tr>
            <td>${w.workshop_name}</td>
            <td class="text-emerald"><strong>${w.carbon_tons.toFixed(3)}</strong></td>
            <td>${w.share_percent.toFixed(1)}%</td>
            <td>${formatNumber(w.qualified_output)}</td>
            <td>${w.carbon_intensity.toFixed(3)} kgCO₂/单位</td>
        </tr>
    `).join("");
}

document.getElementById("carbon-days-select").addEventListener("change", loadCarbonData);

// ==================== 3. 系统管理：账号与审计日志 ====================

async function loadAdminData() {
    await loadUsersTable();
    await loadOperationLogs();
}

async function loadUsersTable() {
    const data = await apiRequest("/api/admin/users");
    document.getElementById("user-role-select").innerHTML =
        data.roles.map((r) => `<option value="${r}">${r}</option>`).join("");

    document.getElementById("tbody-users").innerHTML = data.items.map((u, idx) => {
        const enabled = u.status === 1;
        return `
            <tr>
                <td>${idx + 1}</td>
                <td><strong>${u.username}</strong></td>
                <td>${u.real_name}</td>
                <td>${u.department}</td>
                <td><span class="tag tag-blue">${u.role_name}</span></td>
                <td>${u.last_login || "从未登录"}</td>
                <td><span class="tag ${enabled ? "tag-green" : "tag-red"}">${enabled ? "启用" : "停用"}</span></td>
                <td>
                    <button class="btn-sm" onclick="toggleUserStatus(${u.user_id}, ${enabled ? 0 : 1})">${enabled ? "停用" : "启用"}</button>
                    <button class="btn-sm" onclick="resetUserPassword(${u.user_id}, '${u.username}')">重置口令</button>
                </td>
            </tr>
        `;
    }).join("");
}

async function toggleUserStatus(userId, targetStatus) {
    try {
        await apiRequest(`/api/admin/users/${userId}/status`, {
            method: "PATCH",
            body: JSON.stringify({ status: targetStatus })
        });
        showToast(targetStatus === 1 ? "账号已启用" : "账号已停用");
        await loadAdminData();
    } catch (err) {
        showToast(`操作失败：${err.message}`);
    }
}

async function resetUserPassword(userId, username) {
    const pwd = prompt(`请输入账号 [${username}] 的新登录口令（不少于6位）：`, "");
    if (!pwd) return;
    if (pwd.length < 6) {
        showToast("口令长度不能少于 6 位");
        return;
    }
    try {
        await apiRequest(`/api/admin/users/${userId}/reset-password`, {
            method: "POST",
            body: JSON.stringify({ new_password: pwd })
        });
        showToast(`账号 ${username} 口令已重置`);
        await loadOperationLogs();
    } catch (err) {
        showToast(`口令重置失败：${err.message}`);
    }
}

async function loadOperationLogs() {
    const moduleName = document.getElementById("log-module-select").value;
    const keyword = document.getElementById("log-keyword-input").value.trim();
    const params = new URLSearchParams({ module_name: moduleName, limit: "100" });
    if (keyword) params.append("keyword", keyword);
    const data = await apiRequest(`/api/admin/logs?${params.toString()}`);

    document.getElementById("tbody-logs").innerHTML = data.items.map((l) => `
        <tr>
            <td>${l.log_id}</td>
            <td>${l.op_time}</td>
            <td>${l.username}</td>
            <td>${l.module_name}</td>
            <td>${l.action_type}</td>
            <td>${l.op_detail}</td>
            <td>${l.client_ip}</td>
            <td><span class="tag ${l.result_flag === 1 ? "tag-green" : "tag-red"}">${l.result_flag === 1 ? "成功" : "失败"}</span></td>
        </tr>
    `).join("") || `<tr><td colspan="8" style="text-align:center">暂无符合条件的日志记录</td></tr>`;
}

document.getElementById("btn-log-query").addEventListener("click", loadOperationLogs);
document.getElementById("log-module-select").addEventListener("change", loadOperationLogs);

document.getElementById("btn-open-add-user").addEventListener("click", () => openModal("modal-add-user"));

document.getElementById("form-add-user").addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    const payload = {
        username: fd.get("username").trim(),
        password: fd.get("password"),
        real_name: fd.get("real_name").trim(),
        department: fd.get("department").trim(),
        role_name: fd.get("role_name")
    };
    try {
        await apiRequest("/api/admin/users", { method: "POST", body: JSON.stringify(payload) });
        closeModal("modal-add-user");
        e.target.reset();
        showToast(`操作员账号 ${payload.username} 创建成功`);
        await loadAdminData();
    } catch (err) {
        showToast(`账号创建失败：${err.message}`);
    }
});
