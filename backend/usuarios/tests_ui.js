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
