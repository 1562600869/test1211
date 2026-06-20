const API = '/api';

function toast(msg, type = 'info') {
    const el = document.getElementById('toast');
    el.textContent = msg;
    el.className = `toast show toast-${type}`;
    setTimeout(() => el.classList.remove('show'), 2600);
}

async function http(url, opts = {}) {
    const options = Object.assign({ headers: {} }, opts);
    if (options.body && typeof options.body !== 'string') {
        options.body = JSON.stringify(options.body);
        options.headers['Content-Type'] = 'application/json';
    }
    const res = await fetch(url, options);
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
        throw new Error(data.error || `请求失败: ${res.status}`);
    }
    return data;
}

function fmtDT(s) {
    if (!s) return '-';
    return s.replace('T', ' ');
}

function statusBadge(status) {
    const map = {
        '适航': 'badge-green',
        '维修中': 'badge-orange',
        '停飞': 'badge-red',
        '待飞': 'badge-blue',
        '已起飞': 'badge-yellow',
        '已完成': 'badge-green',
        '已取消': 'badge-gray',
    };
    return `<span class="badge ${map[status] || 'badge-gray'}">${status}</span>`;
}

let selectedAircraft = null;

async function loadAircraft() {
    const list = await http(`${API}/aircraft`);
    const tbody = document.querySelector('#aircraft-table tbody');
    tbody.innerHTML = '';
    list.forEach(a => {
        const tr = document.createElement('tr');
        tr.innerHTML = `
            <td>${a.tail_number}</td>
            <td>${a.aircraft_type}</td>
            <td>${statusBadge(a.status)}</td>
            <td>${a.last_maintenance_date}</td>
            <td>
                <button class="btn btn-xs btn-secondary" data-edit='${JSON.stringify(a)}'>编辑</button>
            </td>
        `;
        tbody.appendChild(tr);
    });

    const selOpts = list.map(a => `<option value="${a.tail_number}">${a.tail_number}（${a.status}）</option>`).join('');
    document.getElementById('stats-aircraft-select').innerHTML = '<option value="">-- 选择飞机 --</option>' + selOpts;

    const airworthy = list.filter(a => a.status === '适航');
    document.getElementById('plan-aircraft-select').innerHTML =
        '<option value="">-- 请选择（仅适航飞机）--</option>' +
        airworthy.map(a => `<option value="${a.tail_number}">${a.tail_number}（${a.aircraft_type}）</option>`).join('');

    tbody.querySelectorAll('[data-edit]').forEach(btn => {
        btn.addEventListener('click', () => {
            const a = JSON.parse(btn.dataset.edit);
            selectedAircraft = a;
            const f = document.getElementById('aircraft-form');
            f.tail_number.value = a.tail_number;
            f.aircraft_type.value = a.aircraft_type;
            f.status.value = a.status;
            f.last_maintenance_date.value = a.last_maintenance_date;
            f.tail_number.readOnly = true;
            toast(`已选中 ${a.tail_number}，可修改后点"更新选中"`, 'info');
        });
    });
}

async function loadPlans() {
    const list = await http(`${API}/flight-plans`);
    const tbody = document.querySelector('#plans-table tbody');
    tbody.innerHTML = '';
    list.forEach(p => {
        const tr = document.createElement('tr');
        const period = `${fmtDT(p.plan_start)} ~ ${fmtDT(p.plan_end)}`;
        let actions = '';
        if (p.status === '待飞') {
            actions = `<button class="btn btn-xs btn-primary" data-takeoff="${p.id}">确认起飞</button>`;
        } else if (p.status === '已起飞') {
            actions = `<button class="btn btn-xs btn-success" data-landing="${p.id}">记录降落</button>`;
        }
        tr.innerHTML = `
            <td>${p.id}</td>
            <td>${p.applicant_nickname}<br><small>${p.applicant_phone}</small></td>
            <td>${p.tail_number}</td>
            <td><small>${period}</small></td>
            <td>${p.flight_type}</td>
            <td>${statusBadge(p.status)}</td>
            <td>${fmtDT(p.actual_takeoff)}</td>
            <td>${fmtDT(p.actual_landing)}</td>
            <td>${actions}</td>
        `;
        tbody.appendChild(tr);
    });

    tbody.querySelectorAll('[data-takeoff]').forEach(btn => {
        btn.addEventListener('click', async () => {
            if (!confirm('确认该飞机已起飞？')) return;
            try {
                await http(`${API}/flight-plans/${btn.dataset.takeoff}/takeoff`, { method: 'POST' });
                toast('已确认起飞', 'success');
                loadPlans();
                loadStats();
            } catch (e) { toast(e.message, 'error'); }
        });
    });

    tbody.querySelectorAll('[data-landing]').forEach(btn => {
        btn.addEventListener('click', async () => {
            if (!confirm('确认该飞机已降落？')) return;
            try {
                await http(`${API}/flight-plans/${btn.dataset.landing}/landing`, { method: 'POST' });
                toast('已记录降落', 'success');
                loadPlans();
                loadStats();
            } catch (e) { toast(e.message, 'error'); }
        });
    });
}

async function loadStats() {
    const typeStats = await http(`${API}/stats/flight-types`);
    const colors = { '训练': 'blue', '体验': 'green', '竞技': 'orange' };
    document.getElementById('flight-type-stats').innerHTML =
        Object.entries(typeStats).map(([k, v]) => `
            <div class="stat-card stat-${colors[k]}">
                <div class="stat-label">${k}</div>
                <div class="stat-value">${v} 次</div>
            </div>
        `).join('');
}

async function loadAircraftStats(tailNumber) {
    if (!tailNumber) {
        document.getElementById('aircraft-stats').innerHTML = '请选择飞机查看统计';
        return;
    }
    try {
        const s = await http(`${API}/stats/aircraft/${encodeURIComponent(tailNumber)}`);
        document.getElementById('aircraft-stats').innerHTML = `
            <div class="stat-detail">
                <div>机号：<strong>${s.tail_number}</strong></div>
                <div>本月飞行次数：<strong>${s.month_flight_count} 次</strong></div>
                <div>本月总飞行时长：<strong>${s.month_total_minutes} 分钟</strong>（${Math.floor(s.month_total_minutes/60)}小时${s.month_total_minutes%60}分）</div>
            </div>
        `;
    } catch (e) { toast(e.message, 'error'); }
}

function bindEvents() {
    document.querySelectorAll('.nav-btn').forEach(btn => {
        btn.addEventListener('click', () => {
            document.querySelectorAll('.nav-btn').forEach(b => b.classList.remove('active'));
            document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
            btn.classList.add('active');
            document.getElementById(`tab-${btn.dataset.tab}`).classList.add('active');
        });
    });

    document.getElementById('aircraft-form').addEventListener('submit', async (e) => {
        e.preventDefault();
        const f = e.target;
        const data = {
            tail_number: f.tail_number.value.trim(),
            aircraft_type: f.aircraft_type.value,
            status: f.status.value,
            last_maintenance_date: f.last_maintenance_date.value,
        };
        try {
            await http(`${API}/aircraft`, { method: 'POST', body: data });
            toast('飞机添加成功', 'success');
            f.reset();
            f.tail_number.readOnly = false;
            selectedAircraft = null;
            loadAircraft();
        } catch (err) { toast(err.message, 'error'); }
    });

    document.getElementById('update-aircraft-btn').addEventListener('click', async () => {
        const f = document.getElementById('aircraft-form');
        if (!selectedAircraft) { toast('请先点击列表中的"编辑"选择飞机', 'error'); return; }
        const data = {
            tail_number: f.tail_number.value.trim(),
            aircraft_type: f.aircraft_type.value,
            status: f.status.value,
            last_maintenance_date: f.last_maintenance_date.value,
        };
        try {
            await http(`${API}/aircraft/update`, { method: 'POST', body: data });
            toast('飞机更新成功', 'success');
            f.reset();
            f.tail_number.readOnly = false;
            selectedAircraft = null;
            loadAircraft();
            loadPlans();
        } catch (err) { toast(err.message, 'error'); }
    });

    document.getElementById('plan-form').addEventListener('submit', async (e) => {
        e.preventDefault();
        const f = e.target;
        const data = {
            applicant_nickname: f.applicant_nickname.value.trim(),
            applicant_phone: f.applicant_phone.value.trim(),
            tail_number: f.tail_number.value,
            flight_type: f.flight_type.value,
            plan_start: f.plan_start.value,
            plan_end: f.plan_end.value,
        };
        try {
            await http(`${API}/flight-plans`, { method: 'POST', body: data });
            toast('飞行计划申请成功', 'success');
            f.reset();
            loadPlans();
            loadStats();
        } catch (err) { toast(err.message, 'error'); }
    });

    document.getElementById('stats-aircraft-select').addEventListener('change', (e) => {
        loadAircraftStats(e.target.value);
    });
}

async function main() {
    bindEvents();
    const today = new Date().toISOString().split('T')[0];
    document.querySelector('input[name="last_maintenance_date"]').value = today;
    try {
        await Promise.all([loadAircraft(), loadPlans(), loadStats()]);
    } catch (e) { toast(e.message, 'error'); }
}

document.addEventListener('DOMContentLoaded', main);
