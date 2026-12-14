"use strict";

const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

function createApp() {
    const nodes = new Map();
    const timers = new Map();
    let now = 0;
    let nextTimer = 0;
    const document = {
        addEventListener() {},
        getElementById(id) {
            if (!nodes.has(id)) {
                const classes = new Set();
                nodes.set(id, {
                    textContent: "", value: "", hidden: false, disabled: false,
                    classList: {
                        toggle(name, active) {
                            if (active) classes.add(name);
                            else classes.delete(name);
                        },
                        add(name) { classes.add(name); },
                        contains(name) { return classes.has(name); },
                    },
                    focus() {},
                });
            }
            return nodes.get(id);
        },
    };
    const window = {
        addEventListener() {},
        setTimeout(callback, delay) {
            const id = ++nextTimer;
            timers.set(id, { callback, at: now + delay });
            return id;
        },
        clearTimeout(id) { timers.delete(id); },
    };
    const advance = (milliseconds) => {
        const end = now + milliseconds;
        while (true) {
            const next = [...timers.entries()]
                .filter(([, timer]) => timer.at <= end)
                .sort((a, b) => a[1].at - b[1].at)[0];
            if (!next) break;
            timers.delete(next[0]);
            now = next[1].at;
            next[1].callback();
        }
        now = end;
    };
    const context = vm.createContext({ document, window, Intl, console });
    const source = readFileSync(path.join(__dirname, "static", "usuarios", "app.js"), "utf8");
    vm.runInContext(source, context);
    return { context, document, advance, timers, run: (code) => vm.runInContext(code, context) };
}

function revenueData() {
    return {
        turno: { id: 1, estado: "ABIERTO" },
        mozo: {
            mozo: { id: 2, nombre: "Mozo" }, cantidad_cobros: 1,
            estado_cierre: "PENDIENTE", requiere_cierre: true,
            tiene_cuentas_pendientes: false, cuentas_pendientes: 0,
            total_esperado: "10.00",
            importes: ["EFECTIVO", "TRANSFERENCIA", "TARJETA"].map((medio) => ({
                medio, importe_esperado: medio === "EFECTIVO" ? "10.00" : "0.00",
                importe_declarado: null, diferencia: null,
            })),
        },
    };
}

test("plano muestra demora de comida y conserva la selección de mesa", () => {
    const app = createApp();
    app.context.now = Date.parse("2026-01-01T12:05:00Z");
    app.context.mesa = {
        id: 7, numero: 7, identificacion: "Mesa 7",
        comida_pendiente_desde: "2026-01-01T12:00:00Z",
    };
    app.context.cuenta = {
        id: 3, mesa: 7, mozo_responsable_id: 1, mozo_responsable_nombre: "Mozo",
    };
    app.run(`
        Date.now = () => now;
        currentUser = { id: 1, rol: "MOZO" };
        makeElement = (tag, className, text) => ({
            tag, className, textContent: text || "", dataset: {}, children: [],
            attributes: {}, append(child) { this.children.push(child); },
            setAttribute(name, value) { this.attributes[name] = value; },
            addEventListener(name, callback) { this[name] = callback; },
        });
        openAccountForm = (table, account) => { window.selected = [table, account]; };
    `);
    const button = app.run("renderTableButton(mesa, cuenta)");
    assert.equal(button.children[0].textContent, "7");
    assert.equal(button.children[1].textContent, "5 min");
    assert.equal(button.attributes["aria-describedby"], "table-wait-7");
    button.click();
    assert.equal(app.context.window.selected[0], app.context.mesa);
    assert.equal(app.context.window.selected[1], app.context.cuenta);

    app.document.getElementById("zones").querySelectorAll = () => [button.children[1]];
    app.context.now += 60000;
    app.run("updateTableWaitTimes()");
    assert.equal(button.children[1].textContent, "6 min");

    app.context.mesa.comida_pendiente_desde = null;
    assert.equal(app.run("renderTableButton(mesa, cuenta)").children.length, 1);
});

test("plano ubica las 89 mesas declaradas sin solaparse", () => {
    const app = createApp();
    const layout = app.run("TABLE_LAYOUT");
    const allPositions = [];
    for (const [zone, count] of Object.entries({
        SALON: 39, VEREDA_A: 16, VEREDA_B: 20, CALLE_SAN_MARTIN: 14,
    })) {
        const positions = layout[zone];
        assert.deepEqual(Object.keys(positions).map(Number), Array.from({ length: count }, (_, i) => i + 1));
        allPositions.push(...Object.values(positions));
    }
    for (let i = 0; i < allPositions.length; i++) {
        for (let j = i + 1; j < allPositions.length; j++) {
            const a = allPositions[i];
            const b = allPositions[j];
            assert.ok(Math.hypot(a.x - b.x, a.y - b.y) >= 90);
        }
    }
    const position = (zone, number) => [layout[zone][number].x, layout[zone][number].y];
    assert.deepEqual(position("SALON", 1), [110, 395]);
    for (let column = 0; column < 4; column++) {
        const entries = Array.from({ length: 5 }, (_, row) => position("SALON", 2 + column * 5 + row));
        assert.deepEqual(entries.map(([x]) => x), Array(5).fill(230 + column * 100));
        assert.deepEqual(entries.map(([, y]) => y), [395, 495, 595, 695, 795]);
    }
    assert.deepEqual(position("SALON", 22), [630, 395]);
    for (const [row, numbers] of [[495, [23, 24]], [595, [25, 26]]]) {
        numbers.forEach((number, index) => assert.deepEqual(position("SALON", number), [710 + index * 100, row]));
    }
    for (const [row, numbers] of [
        [1055, [37, 34, 31, 27]],
        [1155, [38, 35, 32, 28]],
        [1255, [39, 36, 33, 29]],
    ]) {
        numbers.forEach((number, index) => assert.deepEqual(position("SALON", number), [540 + index * 100, row]));
    }
    assert.deepEqual(position("SALON", 30), [840, 1355]);
    for (let i = 0; i < 7; i++) {
        assert.deepEqual(position("VEREDA_A", i + 1), [100 + i * 100, 205]);
        assert.deepEqual(position("CALLE_SAN_MARTIN", i * 2 + 1), [1210, 520 + i * 100]);
        assert.deepEqual(position("CALLE_SAN_MARTIN", i * 2 + 2), [1310, 520 + i * 100]);
    }
    for (let i = 0; i < 6; i++) {
        assert.deepEqual(position("VEREDA_A", i + 8), [130 + i * 100, 105]);
    }
    assert.deepEqual(position("VEREDA_A", 14), [1065, 105]);
    assert.deepEqual(position("VEREDA_A", 15), [965, 205]);
    assert.deepEqual(position("VEREDA_A", 16), [1065, 205]);
    const veredaRows = [420, 520, 620, 720, 820, 1030, 1130, 1230, 1330, 1430];
    for (let i = 0; i < 10; i++) {
        assert.deepEqual(position("VEREDA_B", i + 1), [965, veredaRows[i]]);
        assert.deepEqual(position("VEREDA_B", i + 11), [1065, veredaRows[i]]);
    }
    assert.ok(Math.max(...Object.values(layout.VEREDA_A).map((p) => p.y))
        < Math.min(...Object.values(layout.SALON).map((p) => p.y)));
    assert.ok(Math.max(...Object.values(layout.SALON).map((p) => p.x))
        < Math.min(...Object.values(layout.VEREDA_B).map((p) => p.x)));
    assert.ok(Math.max(...Object.values(layout.VEREDA_B).map((p) => p.x))
        < Math.min(...Object.values(layout.CALLE_SAN_MARTIN).map((p) => p.x)));
});

test("plano conserva selección por ID, contadores, mesas sin posición y desplazamiento", () => {
    const app = createApp();
    app.run(`
        currentUser = { id: 1, rol: "MOZO" };
        captureListView = () => ({});
        restoreListView = () => {};
        makeElement = (tag, className, text) => ({
            tag, className, textContent: text || "", dataset: {}, children: [],
            attributes: {}, style: {
                setProperty(name, value) { this[name] = value; },
                removeProperty(name) { delete this[name]; },
            },
            get childElementCount() { return this.children.length; },
            append(child) { this.children.push(child); },
            focus() { window.scrollFocused = true; },
            setAttribute(name, value) { this.attributes[name] = value; },
            addEventListener(name, callback) { this[name] = callback; },
        });
        openAccountForm = (table, account) => { window.selected = [table, account]; };
    `);
    const container = app.document.getElementById("zones");
    container.children = [];
    container.replaceChildren = () => { container.children = []; };
    container.append = (child) => {
        container.children.push(child);
        child.remove = () => { container.children = container.children.filter((item) => item !== child); };
    };
    const previousScroll = { scrollLeft: 120, scrollTop: 230 };
    container.querySelector = (selector) => (
        selector === ".floor-plan-scroll" ? previousScroll : null
    );
    app.document.activeElement = previousScroll;
    app.context.mesas = [
        { id: 10, numero: 1, zona: "SALON", identificacion: "Salón · Mesa 1" },
        { id: 20, numero: 1, zona: "VEREDA_A", identificacion: "Vereda A · Mesa 1" },
        { id: 214, numero: 14, zona: "VEREDA_A", identificacion: "Vereda A · Mesa 14" },
        { id: 215, numero: 15, zona: "VEREDA_A", identificacion: "Vereda A · Mesa 15" },
        { id: 216, numero: 16, zona: "VEREDA_A", identificacion: "Vereda A · Mesa 16" },
        { id: 30, numero: 1, zona: "VEREDA_B", identificacion: "Vereda B · Mesa 1" },
        { id: 50, numero: 1, zona: "CALLE_SAN_MARTIN", identificacion: "Calle · Mesa 1" },
        { id: 39, numero: 39, zona: "SALON", identificacion: "Salón · Mesa 39" },
        { id: 40, numero: 40, zona: "SALON", identificacion: "Salón · Mesa 40" },
    ];
    app.context.cuentas = [{ id: 5, mesa: 20, mozo_responsable_id: 1 }];
    app.run("renderTables(mesas, cuentas)");
    const scroll = container.children[1];
    assert.equal(scroll.className, "floor-plan-scroll");
    assert.equal(scroll.scrollLeft, 120);
    assert.equal(scroll.scrollTop, 230);
    assert.equal(app.context.window.scrollFocused, true);
    const plan = scroll.children[0];
    assert.equal(plan.className, "floor-plan");
    assert.equal(plan.children.filter((child) => child.className === "floor-sidewalk").length, 1);
    assert.equal(plan.children.find((child) => child.textContent === "Esquina").className, "floor-reference");
    assert.equal(plan.children.filter((child) => child.className.startsWith("floor-zone ")).length, 4);
    assert.equal(plan.children.find((child) => child.className.includes("floor-stage")).textContent, "Escenario");
    const buttons = plan.children.filter((child) => child.className.includes("floor-table"));
    assert.equal(buttons.length, 8);
    for (const id of [10, 20, 30, 50, 214, 215, 216]) {
        buttons.find((button) => button.dataset.tableId === String(id)).click();
        assert.equal(app.context.window.selected[0].id, id);
    }
    assert.equal(app.context.window.selected[1], undefined);
    const table39 = buttons.find((button) => button.dataset.tableId === "39");
    assert.equal(table39.style.left, "540px");
    assert.equal(table39.style.top, "1255px");
    table39.click();
    assert.equal(app.context.window.selected[0].id, 39);
    assert.equal(container.children[2].textContent, "Mesas sin posición configurada");
    assert.equal(container.children[3].children[0].dataset.tableId, "40");
    const veredaButton = buttons.find((button) => button.dataset.tableId === "20");
    assert.equal(veredaButton.dataset.tableId, "20");
    veredaButton.click();
    assert.equal(app.context.window.selected[0].id, 20);
    assert.equal(app.context.window.selected[1].id, 5);
    const controls = container.children[0];
    container.querySelector = (selector) => container.children.find(
        (child) => `.${child.className}` === selector,
    ) || null;
    app.document.activeElement = null;
    app.run("renderTables(mesas, cuentas)");
    assert.equal(container.children[0], controls);
    assert.equal(container.children[1].scrollLeft, 120);
    assert.equal(container.children[1].scrollTop, 230);
});

test("plano móvil ajusta el bar completo y permite acercar zonas sin perder el zoom", () => {
    const app = createApp();
    Object.assign(app.context.window, {
        innerWidth: 375, innerHeight: 812, scrollY: 0,
        getComputedStyle: () => ({ maxHeight: "600px" }),
    });
    app.run(`
        makeElement = (tag, className, text) => ({
            tag, className, textContent: text || "", children: [], attributes: {},
            append(child) { this.children.push(child); },
            setAttribute(name, value) { this.attributes[name] = value; },
            addEventListener(name, callback) { this[name] = callback; },
        });
    `);
    app.context.scroll = {
        clientWidth: 320, clientHeight: 580, scrollLeft: 0, scrollTop: 0,
        getBoundingClientRect: () => ({ top: 120 }),
    };
    const style = {
        setProperty(name, value) { this[name] = value; },
        removeProperty(name) { delete this[name]; },
    };
    app.context.plan = { style };
    app.context.scroll.querySelector = () => app.context.plan;
    app.context.container = { querySelector: () => app.context.scroll };
    app.run("applyFloorPlanZoom(scroll, plan)");
    assert.ok(style.zoom * 1380 <= 320);
    assert.ok(style.zoom * 1510 <= 580);
    const controls = app.run("createFloorPlanControls(container)");
    controls.children[2].click();
    assert.equal(style.zoom, 0.6);
    controls.children[3].value = "VEREDA_B";
    controls.children[3].change();
    assert.equal(app.context.scroll.scrollLeft, 1015 * 0.6 - 160);
    assert.equal(app.context.scroll.scrollTop, 900 * 0.6 - 290);
    style.zoom = "";
    app.run("applyFloorPlanZoom(scroll, plan)");
    assert.equal(style.zoom, 0.6);
    controls.children[1].click();
    assert.ok(style.zoom * 1380 <= 320);
    assert.equal(app.context.scroll.scrollLeft, 0);
    assert.equal(app.context.scroll.scrollTop, 0);
});

test("cada página de Barra inicializa y actualiza solamente sus paneles", async () => {
    const cases = [
        ["preparación", ["bar-preparations", "bar-retirements"], ["preparaciones", "retiros"]],
        ["mesas", ["zones", "account-overlay"], ["mesas"]],
        ["delivery", ["delivery-panel"], ["delivery"]],
        ["turnos", ["shift-panel"], ["turno"]],
        ["recaudación", ["shift-panel", "bar-revenue-close"], ["turno"]],
    ];
    for (const [page, ids, expected] of cases) {
        const app = createApp();
        const present = new Set(["logout-button", ...ids]);
        const original = app.document.getElementById;
        app.document.getElementById = (id) => present.has(id) || id.endsWith("-list")
            ? Object.assign(original(id), { addEventListener() {} }) : null;
        app.document.body = { dataset: { page: "mesas" } };
        app.document.visibilityState = "visible";
        if (present.has("account-overlay")) app.document.getElementById("account-overlay").hidden = true;
        app.context.calls = [];
        app.context.window.setInterval = () => { app.context.calls.push("intervalo"); return 1; };
        app.run(`
            loadCurrentUser = async () => { currentUser = { id: 1, rol: "BARRA" }; return currentUser; };
            restoreUncertainOrderMesas = restoreUncertainCancellationRequests =
                restoreUncertainAccountPayments = () => "";
            initializeCancellationNotifications = initializeOrderForm =
                initializeShiftPanel = initializeRevenueClosePanel = () => {};
            initializeDelivery = () => {};
            loadTables = async () => { calls.push("mesas"); return true; };
            loadShiftStatus = async () => { calls.push("turno"); return true; };
            loadDeliveryAccounts = async () => { calls.push("delivery"); return true; };
            loadBarPreparations = async () => { calls.push("preparaciones"); return true; };
            loadBarRetirements = async () => { calls.push("retiros"); return true; };
            refreshCancellationNotifications = async () => true;
        `);
        await app.run("initializeOperationalPage()");
        app.context.calls.length = 0;
        await app.run("refreshOperationalData()");
        assert.deepEqual([...app.context.calls].sort(), [...expected].sort(), page);
        app.context.calls.length = 0;
        app.run("startOperationalRefresh()");
        assert.deepEqual(app.context.calls, [], `${page}: no crear intervalos duplicados`);
    }
});

test("turnos y recaudación muestran el turno sin requerir el formulario de la otra página", () => {
    for (const missing of ["shift-close", "shift-open-form"]) {
        const app = createApp();
        const original = app.document.getElementById;
        app.document.getElementById = (id) => id === missing ? null : original(id);
        app.context.turno = {
            id: 1, tipo_turno: "TURNO_1", fecha_apertura: "2026-01-01T12:00:00Z",
            importe_inicial_caja: "0.00", abierto_por_nombre: "Barra",
        };
        app.run("loadShiftClose = () => {}; renderShift({abierto: true, turno})");
        assert.equal(app.document.getElementById("shift-status").textContent, "Turno abierto");
    }
});

test("refresco silencioso conserva datos, evita consultas simultáneas y muestra errores", async () => {
    const { context, document, run, advance } = createApp();
    const pending = document.getElementById("shift-close-pending");
    const total = document.getElementById("shift-total-EFECTIVO");
    context.summary = {
        cuentas_pendientes: [], mozos_pendientes: [],
        declarados: { EFECTIVO: "10.00", TRANSFERENCIA: "0.00", TARJETA: "0.00" },
        revision: "a".repeat(64),
    };
    run("shiftCloseTurnId = 1; fetchApi = async () => ({turno: {estado: 'ABIERTO'}, resumen: summary})");
    await run("loadShiftClose()");
    assert.equal(pending.hidden, true);
    const oldTotal = total.textContent;

    run(`window.calls = 0; fetchApi = () => {
        window.calls++;
        if (window.calls === 1) return new Promise(resolve => { window.complete = resolve; });
        return Promise.resolve({turno: {estado: "ABIERTO"}, resumen: summary});
    }`);
    const refresh = run("loadShiftClose()");
    await run("loadShiftClose()");
    assert.equal(run("window.calls"), 1);
    assert.equal(pending.hidden, true);
    assert.equal(total.textContent, oldTotal);
    assert.equal(document.getElementById("shift-close-submit").disabled, false);
    context.summary.declarados.EFECTIVO = "15.00";
    run("window.complete({turno: {estado: 'ABIERTO'}, resumen: summary})");
    await refresh;
    assert.equal(run("window.calls"), 2);
    assert.notEqual(total.textContent, oldTotal);

    context.summary.mozos_pendientes = [{ nombre: "Mozo" }];
    await run("loadShiftClose()");
    advance(10000);
    assert.match(pending.textContent, /Mozos pendientes.*Mozo/);
    assert.equal(pending.hidden, false);
    assert.equal(document.getElementById("shift-close-submit").disabled, true);

    run("fetchApi = async () => { throw new Error('Sin conexión'); }");
    await run("loadShiftClose()");
    assert.match(pending.textContent, /Sin conexión/);
    assert.equal(pending.hidden, false);
    assert.equal(document.getElementById("shift-close-submit").disabled, true);
    assert.notEqual(total.textContent, "—");
});

test("cierre individual usa placeholders y conserva lo ingresado al refrescar", () => {
    const { context, document, run } = createApp();
    const html = readFileSync(path.join(__dirname, "templates", "usuarios", "mesas.html"), "utf8");
    context.data = revenueData();
    run("revenueCloseSelectedId = '2'; renderRevenueCloseWaiters = () => {}; renderRevenueCloseSummary(data)");
    for (const medio of ["EFECTIVO", "TRANSFERENCIA", "TARJETA"]) {
        const input = html.match(new RegExp(`<input\\s+id="bar-revenue-declared-${medio}"[^>]*>`))[0];
        assert.match(input, /placeholder="0,00"/);
        assert.match(input, /inputmode="decimal"/);
        assert.doesNotMatch(input, /\bvalue=/);
        assert.equal(document.getElementById(`bar-revenue-declared-${medio}`).value, "");
    }
    assert.equal(document.getElementById("bar-revenue-submit").disabled, false);
    document.getElementById("bar-revenue-declared-EFECTIVO").value = "7.50";
    run("renderRevenueCloseSummary(data)");
    assert.equal(document.getElementById("bar-revenue-declared-EFECTIVO").value, "7.50");
    assert.match(document.getElementById("bar-revenue-difference-EFECTIVO").textContent, /2,50/);
    document.getElementById("bar-revenue-declared-TARJETA").value = "";
    run("updateRevenueClosePreview()");
    assert.equal(document.getElementById("bar-revenue-submit").disabled, false);
    document.getElementById("bar-revenue-declared-TARJETA").value = "-1";
    run("updateRevenueClosePreview()");
    assert.equal(document.getElementById("bar-revenue-submit").disabled, true);
    document.getElementById("bar-revenue-declared-TARJETA").value = "1.234";
    run("updateRevenueClosePreview()");
    assert.equal(document.getElementById("bar-revenue-submit").disabled, true);
    document.getElementById("bar-revenue-declared-TARJETA").value = "abc";
    run("updateRevenueClosePreview()");
    assert.equal(document.getElementById("bar-revenue-submit").disabled, true);
    context.data.mozo.estado_cierre = "CONFIRMADO";
    context.data.mozo.cierre_id = 1;
    context.data.mozo.total_declarado = "7.50";
    context.data.mozo.total_diferencia = "-2.50";
    for (const item of context.data.mozo.importes) {
        item.importe_declarado = item.medio === "EFECTIVO" ? "7.50" : "0.00";
        item.diferencia = item.medio === "EFECTIVO" ? "-2.50" : "0.00";
    }
    run("clearRevenueCloseOperation = () => {}; renderRevenueCloseSummary(data)");
    assert.equal(document.getElementById("bar-revenue-declared-EFECTIVO").value, "7.50");
    for (const medio of ["EFECTIVO", "TRANSFERENCIA", "TARJETA"]) {
        assert.equal(document.getElementById(`bar-revenue-declared-${medio}`).disabled, true);
    }
});

test("al confirmar envía los tres medios y convierte los vacíos en cero", async () => {
    const { context, document, run } = createApp();
    context.data = revenueData();
    run(`revenueCloseSelectedId = '2';
        renderRevenueCloseWaiters = () => {};
        renderRevenueCloseSummary(data);
        generateIdempotencyKey = () => "clave";
        persistRevenueCloseOperation = () => true;
        clearRevenueCloseOperation = () => { revenueCloseOperation = null; };
        window.confirm = () => true;
        fetchApi = async (url, options) => {
            window.request = JSON.parse(options.body);
            const result = JSON.parse(JSON.stringify(data));
            result.mozo.estado_cierre = "CONFIRMADO";
            result.mozo.cierre_id = 1;
            result.mozo.total_declarado = "7.50";
            result.mozo.total_diferencia = "-2.50";
            for (const item of result.mozo.importes) {
                item.importe_declarado = window.request.importes_declarados[item.medio];
                item.diferencia = item.medio === "EFECTIVO" ? "-2.50" : "0.00";
            }
            return result;
        };`);
    document.getElementById("bar-revenue-declared-EFECTIVO").value = "7,50";
    await run("submitRevenueClose()");
    assert.deepEqual(JSON.parse(JSON.stringify(run("window.request.importes_declarados"))), {
        EFECTIVO: "7.50", TRANSFERENCIA: "0.00", TARJETA: "0.00",
    });
    assert.equal(document.getElementById("bar-revenue-declared-EFECTIVO").value, "7.50");
    assert.equal(document.getElementById("bar-revenue-declared-TRANSFERENCIA").value, "0.00");
    assert.equal(document.getElementById("bar-revenue-declared-TRANSFERENCIA").disabled, true);
});

test("mensajes temporales duran cinco segundos sin volver en los renders", async () => {
    const { context, document, run, advance, timers } = createApp();
    const shift = document.getElementById("shift-message");
    const revenue = document.getElementById("bar-revenue-message");
    context.data = revenueData();
    run(`revenueCloseSelectedId = '2'; renderRevenueCloseWaiters = () => {};
        renderRevenueCloseSummary(data);
        setShiftMessage("Turno abierto correctamente.");
        setRevenueCloseMessage("Cierre confirmado", "success");`);
    advance(3000);
    run(`renderRevenueCloseSummary(data);
        setShiftMessage("Nuevo aviso");
        setRevenueCloseMessage("Nuevo cierre", "success");`);
    assert.equal(timers.size, 2);
    advance(2000);
    assert.equal(shift.textContent, "Nuevo aviso");
    assert.equal(revenue.textContent, "Nuevo cierre");
    advance(2999);
    assert.equal(shift.hidden, false);
    assert.equal(revenue.hidden, false);
    advance(1);
    assert.equal(shift.hidden, true);
    assert.equal(revenue.hidden, true);
    context.data.mozo.estado_cierre = "CONFIRMADO";
    context.data.mozo.cierre_id = 1;
    context.data.mozo.total_declarado = "0.00";
    context.data.mozo.total_diferencia = "-10.00";
    for (const item of context.data.mozo.importes) {
        item.importe_declarado = "0.00";
        item.diferencia = item.medio === "EFECTIVO" ? "-10.00" : "0.00";
    }
    run("clearRevenueCloseOperation = () => {}; renderRevenueCloseSummary(data)");
    assert.equal(revenue.hidden, true);
    assert.equal(timers.size, 0);

    run('setShiftMessage("Revisá la conexión", true); setRevenueCloseMessage("Error", "error")');
    context.data = revenueData();
    context.data.mozo.tiene_cuentas_pendientes = true;
    context.data.mozo.cuentas_pendientes = 1;
    run("renderRevenueCloseSummary(data)");
    advance(10000);
    assert.equal(shift.hidden, false);
    assert.equal(revenue.hidden, false);
    assert.equal(document.getElementById("bar-revenue-pending-warning").hidden, false);
    assert.equal(document.getElementById("bar-revenue-submit").disabled, true);

    run("renderShift = () => {}; fetchApi = async () => ({abierto: false})");
    await run("loadShiftStatus(true)");
    assert.equal(shift.textContent, "Revisá la conexión");
});

test("apertura usa cero para caja vacía y rechaza valores inválidos", async () => {
    const { context, run } = createApp();
    context.form = {
        elements: {
            tipo_turno: { value: "TURNO_1", focus() {} },
            importe_inicial_caja: { value: "", focus() {} },
        },
        reset() {},
    };
    run(`window.requests = [];
        generateIdempotencyKey = () => "clave";
        fetchApi = async (url, options) => {
            window.requests.push(JSON.parse(options.body));
            return {estado: "ABIERTO"};
        };
        renderShift = () => {};
        loadShiftStatus = async () => true;
        setShiftMessage = () => {};`);
    for (const amount of ["", "0", "12,50", "-1", "abc"]) {
        context.form.elements.importe_inicial_caja.value = amount;
        await run("submitShiftOpen({preventDefault() {}, currentTarget: form})");
    }
    assert.deepEqual(
        Array.from(run("window.requests"), (request) => request.importe_inicial_caja),
        ["0.00", "0.00", "12.50"],
    );
});
