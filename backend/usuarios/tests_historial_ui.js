"use strict";

const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

function createHistory() {
    const nodes = new Map();
    function element(tag = "div") {
        return {
            tag, textContent: "", value: "", hidden: false, disabled: false, children: [],
            events: {},
            classList: { toggle() {}, add() {} },
            append(...items) { this.children.push(...items); },
            replaceChildren(...items) { this.children = items; },
            addEventListener(name, callback) { this.events[name] = callback; },
        };
    }
    const document = {
        createElement: element,
        getElementById(id) {
            if (!nodes.has(id)) nodes.set(id, element());
            return nodes.get(id);
        },
    };
    const context = vm.createContext({
        document, URLSearchParams, Intl, RESTAURANT_TIME_ZONE: "America/Argentina/Cordoba",
        makeElement(tag, className, text) {
            const node = element(tag);
            node.textContent = text || "";
            return node;
        },
        formatRevenueCents: (cents) => `${cents}`,
        formatRestaurantDateTime: (date) => date,
    });
    vm.runInContext(readFileSync(path.join(__dirname, "static", "usuarios", "historial.js"), "utf8"), context);
    return { document, context, run: (code) => vm.runInContext(code, context) };
}

test("importes y diferencias se presentan con centavos exactos", () => {
    const { run } = createHistory();
    assert.equal(run("historyMoney('90071992547409.91')"), "9007199254740991");
    assert.equal(run("historyMoney('0.00', true)"), "0 (sin diferencia)");
    assert.equal(run("historyMoney('2.50', true)"), "+250");
    assert.equal(run("historyMoney('-1.25', true)"), "-125");
    assert.throws(() => run("historyMoney('1.234')"), /importe inválido/);
});

test("cada grupo consulta la fecha de apertura y mantiene su paginación", async () => {
    const { document, context, run } = createHistory();
    const html = readFileSync(path.join(__dirname, "templates", "usuarios", "admin_panel.html"), "utf8");
    const form = html.match(/<form id="history-filter"[\s\S]*?<\/form>/)[0];
    assert.equal((form.match(/<input\b/g) || []).length, 1);
    assert.match(form, /type="date"/);
    assert.doesNotMatch(form, /<select\b|name="(mozo|estado|turno|desde|hasta)"/);
    document.getElementById("history-date").value = "2025-01-01";
    context.items = [1, 2].map((id) => ({
        id, tipo_turno: "TURNO_1", estado: "CERRADO",
        fecha_apertura: "2025-01-02T02:00:00Z", fecha_cierre: "2025-01-02T04:00:00Z",
        recaudacion: { parcial: false, totales: { declarados: id === 1 ? "31.00" : "9.00" } },
        cantidad_cierres: 1,
    }));
    run(`fetchApi = async (url) => {
        globalThis.lastUrl = url;
        return {results: url.includes('TURNO_1') ? items : [], count: 21, next: 'next', previous: null};
    }`);
    await run("loadHistoryList('TURNO_1')");
    const query = new URLSearchParams(run("lastUrl").split("?")[1]);
    assert.equal(query.get("desde"), "2025-01-01");
    assert.equal(query.get("hasta"), "2025-01-01");
    assert.equal(query.get("tipo_turno"), "TURNO_1");
    const cards = document.getElementById("history-TURNO_1-list").children;
    assert.equal(cards.length, 2);
    assert.deepEqual(cards[0].children.slice(0, 3).map((node) => node.textContent), [
        "Apertura: 2025-01-02T02:00:00Z",
        "Cierre: 2025-01-02T04:00:00Z",
        "Recaudación: Definitiva: 3100",
    ]);
    assert.equal(cards[1].children[2].textContent, "Recaudación: Definitiva: 900");
    assert.equal(cards[0].children.length, 4);
    assert.equal(cards[0].children[3].children[0].textContent, "Ver detalle por mozo");
    assert.equal(document.getElementById("history-TURNO_1-next").disabled, false);
    await run("loadHistoryList('TURNO_2')");
    assert.match(document.getElementById("history-TURNO_2-message").textContent, /No hay turnos/);
    assert.equal(query.get("tipo_turno"), "TURNO_1");
    assert.match(run("lastUrl"), /tipo_turno=TURNO_2/);
});

test("turno abierto muestra cierre pendiente y recaudación parcial", () => {
    const { context, document, run } = createHistory();
    context.turno = {
        id: 8, estado: "ABIERTO", fecha_apertura: "2025-01-02T02:00:00Z",
        fecha_cierre: null, cantidad_cierres: 2,
        recaudacion: { parcial: true, totales: { declarados: "12.50" } },
    };
    run("document.getElementById('list').append(historyTurnCard(turno))");
    const card = document.getElementById("list").children[0];
    assert.deepEqual(card.children.slice(0, 3).map((node) => node.textContent), [
        "Apertura: 2025-01-02T02:00:00Z",
        "Cierre: Pendiente",
        "Recaudación: Parcial: 1250",
    ]);
    assert.equal(card.children.length, 4);
    assert.equal(card.children[3].children[0].textContent, "Ver detalle por mozo");
});

test("lista vacía y error de consulta se muestran explícitamente", async () => {
    const { document, run } = createHistory();
    document.getElementById("history-date").value = "2025-01-01";
    run("fetchApi = async () => ({results: [], count: 0, next: null, previous: null})");
    await run("loadHistoryList('TURNO_1')");
    assert.match(document.getElementById("history-TURNO_1-message").textContent, /No hay turnos/);
    assert.equal(document.getElementById("history-TURNO_1-next").disabled, true);
    run("fetchApi = async () => { throw new Error('Sin conexión'); }");
    await run("loadHistoryList('TURNO_1')");
    assert.equal(document.getElementById("history-TURNO_1-message").textContent, "Sin conexión");
    assert.equal(document.getElementById("history-TURNO_1-message").hidden, false);
});

test("una respuesta anterior no reemplaza la fecha seleccionada", async () => {
    const { document, run } = createHistory();
    const date = document.getElementById("history-date");
    date.value = "2025-01-01";
    run(`fetchApi = (url) => new Promise(resolve => {
        if (url.includes('2025-01-01')) globalThis.completeOld = resolve;
        else globalThis.completeNew = resolve;
    })`);
    const oldRequest = run("loadHistoryList('TURNO_1')");
    date.value = "2025-01-02";
    const newRequest = run("loadHistoryList('TURNO_1')");
    run("completeNew({results: [], count: 0, next: null, previous: null})");
    await newRequest;
    run("completeOld({results: [{id: 1, tipo_turno: 'TURNO_1'}], count: 1, next: null, previous: null})");
    await oldRequest;
    assert.equal(document.getElementById("history-TURNO_1-list").children.length, 0);
    assert.match(document.getElementById("history-TURNO_1-message").textContent, /No hay turnos/);
});

test("el detalle despliega los importes persistidos del mozo del turno elegido", async () => {
    const { context, document, run } = createHistory();
    context.turno = {
        id: 1, tipo_turno: "TURNO_1", estado: "CERRADO",
        fecha_apertura: "2025-01-01", fecha_cierre: "2025-01-01",
        abierto_por_nombre: "Barra", cerrado_por_nombre: "Barra",
        importe_inicial_caja: "0.00", cantidad_cierres: 0, recaudacion: null,
        cierres: [{
            id: 8, mozo_id: 3, mozo_nombre: "Ana", turno_id: 1, turno_tipo: "TURNO_1",
            estado: "CONFIRMADO", fecha_confirmacion: "2025-01-02T04:00:00Z",
            confirmado_por_nombre: "Barra", cantidad_cobros: 1,
            total_esperado: "10.00", total_declarado: "9.00", total_diferencia: "-1.00",
            importes: [
                { medio: "EFECTIVO", importe_esperado: "10.00", importe_declarado: "9.00", diferencia: "-1.00" },
                { medio: "TRANSFERENCIA", importe_esperado: "0.00", importe_declarado: "0.00", diferencia: "0.00" },
                { medio: "TARJETA", importe_esperado: "0.00", importe_declarado: "0.00", diferencia: "0.00" },
            ],
        }], mozos_sin_cierre: [],
    };
    document.getElementById("history-date").value = "2025-01-01";
    run(`fetchApi = async (url) => {
        globalThis.lastUrl = url;
        if (url.endsWith('/1/')) return turno;
        return {results:[turno], count:1, next:null, previous:null};
    }`);
    await run("loadHistoryList('TURNO_1')");
    const card = document.getElementById("history-TURNO_1-list").children[0];
    assert.match(card.children.map((node) => node.textContent).join(" "), /No disponible/);
    const details = card.children.find((node) => node.tag === "details");
    details.open = true;
    await details.events.toggle();
    assert.match(run("lastUrl"), /\/turnos\/1\/$/);
    const content = details.children[1];
    const close = content.children.find((node) => node.tag === "section");
    assert.deepEqual(close.children.slice(0, 3).map((node) => node.textContent), [
        "Nombre: Ana",
        "Turno: 1",
        "Fecha y hora: 02/01/2025 — 01:00 hs",
    ]);
    const table = close.children.find((node) => node.tag === "div").children[0];
    const rows = table.children[1].children;
    assert.deepEqual(rows.map((row) => row.children.map((cell) => cell.textContent)), [
        ["EFECTIVO", "1000", "900", "-100"],
        ["TRANSFERENCIA", "0", "0", "0 (sin diferencia)"],
        ["TARJETA", "0", "0", "0 (sin diferencia)"],
        ["TOTAL", "1000", "900", "-100"],
    ]);
});

test("el encabezado usa el tipo de turno y la fecha real en horario del restaurante", () => {
    const { context, document, run } = createHistory();
    context.cierre = {
        id: 99, mozo_id: 44, mozo_nombre: "mozo_prueba", turno_id: 55,
        turno_tipo: "TURNO_2", fecha_confirmacion: "2026-11-25T16:34:00Z",
        estado: "CONFIRMADO", confirmado_por_nombre: "barra_prueba", cantidad_cobros: 1,
        importes: [], total_esperado: "0.00", total_declarado: "0.00", total_diferencia: "0.00",
    };
    run("historyCloseDetail(document.getElementById('detail'), cierre)");
    const header = document.getElementById("detail").children.slice(0, 3)
        .map((node) => node.textContent);
    assert.deepEqual(header, [
        "Nombre: mozo_prueba", "Turno: 2", "Fecha y hora: 25/11/2026 — 13:34 hs",
    ]);
    assert.doesNotMatch(header.join(" "), /#|CONFIRMADO|barra_prueba|cobros/i);
});
