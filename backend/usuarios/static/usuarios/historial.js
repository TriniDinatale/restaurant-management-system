"use strict";

const HISTORY_TURNOS_URL = "/api/pedidos/historial/turnos/";
const historyState = {
    TURNO_1: { page: 1, generation: 0 },
    TURNO_2: { page: 1, generation: 0 },
};

function historyMoney(value, difference = false) {
    const match = String(value).match(/^(-?)(\d+)(?:\.(\d{1,2}))?$/);
    if (!match) throw new Error("El servidor devolvió un importe inválido.");
    let cents = BigInt(match[2]) * 100n + BigInt((match[3] || "").padEnd(2, "0"));
    if (match[1]) cents = -cents;
    const formatted = formatRevenueCents(cents);
    if (!difference) return formatted;
    return cents > 0n ? `+${formatted}` : cents === 0n ? `${formatted} (sin diferencia)` : formatted;
}

function historyMessage(type, text, error = false) {
    const message = document.getElementById(`history-${type}-message`);
    message.textContent = text;
    message.classList.toggle("message-error", error);
    message.hidden = !text;
}

function historyLine(parent, label, value) {
    const line = makeElement("p", "", `${label}: ${value}`);
    parent.append(line);
}

function historyTable(parent, rows) {
    const wrap = makeElement("div", "history-table-wrap");
    const table = makeElement("table", "history-table");
    const head = document.createElement("thead");
    const heading = document.createElement("tr");
    for (const title of ["Medio", "Esperado", "Declarado", "Diferencia"]) {
        heading.append(makeElement("th", "", title));
    }
    head.append(heading);
    table.append(head);
    const body = document.createElement("tbody");
    for (const row of rows) {
        const tr = document.createElement("tr");
        tr.append(makeElement("th", "", row.medio));
        tr.append(makeElement("td", "", historyMoney(row.esperado)));
        tr.append(makeElement("td", "", historyMoney(row.declarado)));
        const diff = makeElement("td", "", historyMoney(row.diferencia, true));
        const cents = String(row.diferencia);
        if (cents.startsWith("-") && !/^-0(?:\.0+)?$/.test(cents)) {
            diff.classList.add("bar-revenue-difference-negative");
        } else if (!/^-?0(?:\.0+)?$/.test(cents)) {
            diff.classList.add("bar-revenue-difference-positive");
        }
        tr.append(diff);
        body.append(tr);
    }
    table.append(body);
    wrap.append(table);
    parent.append(wrap);
}

function historyConfirmationDate(value) {
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) {
        throw new Error("El servidor devolvió una fecha de confirmación inválida.");
    }
    const parts = new Intl.DateTimeFormat("es-AR", {
        timeZone: RESTAURANT_TIME_ZONE,
        year: "numeric", month: "2-digit", day: "2-digit",
        hour: "2-digit", minute: "2-digit", hourCycle: "h23",
    }).formatToParts(date);
    const part = (name) => parts.find((item) => item.type === name).value;
    return `${part("day")}/${part("month")}/${part("year")} — ${part("hour")}:${part("minute")} hs`;
}

function historyCloseDetail(parent, cierre) {
    const turno = { TURNO_1: "1", TURNO_2: "2" }[cierre.turno_tipo];
    if (!turno) throw new Error("El servidor devolvió un tipo de turno inválido.");
    historyLine(parent, "Nombre", cierre.mozo_nombre);
    historyLine(parent, "Turno", turno);
    historyLine(parent, "Fecha y hora", historyConfirmationDate(cierre.fecha_confirmacion));
    const rows = cierre.importes.map((item) => ({
        medio: item.medio, esperado: item.importe_esperado,
        declarado: item.importe_declarado, diferencia: item.diferencia,
    }));
    rows.push({
        medio: "TOTAL", esperado: cierre.total_esperado,
        declarado: cierre.total_declarado, diferencia: cierre.total_diferencia,
    });
    historyTable(parent, rows);
}

function historyTurnDetail(parent, turno) {
    parent.append(makeElement("h4", "", "Mozos y cierres individuales"));
    if (!turno.cierres.length && !turno.mozos_sin_cierre.length) {
        parent.append(makeElement("p", "intro", "No hay cierres individuales ni cobros de mozos en este turno."));
    }
    for (const cierre of turno.cierres) {
        const item = makeElement("section", "history-detail");
        historyCloseDetail(item, cierre);
        parent.append(item);
    }
    for (const mozo of turno.mozos_sin_cierre) {
        historyLine(parent, `${mozo.mozo_nombre} (mozo #${mozo.mozo_id})`,
            `${mozo.cantidad_cobros} cobro(s), sin cierre individual registrado`);
    }
}

async function loadHistoryDetail(id, container, retryLoad) {
    container.replaceChildren(makeElement("p", "intro", "Cargando detalle…"));
    try {
        const data = await fetchApi(`${HISTORY_TURNOS_URL}${id}/`);
        container.replaceChildren();
        historyTurnDetail(container, data);
        return true;
    } catch (error) {
        container.replaceChildren(makeElement("p", "message message-error",
            error.message || "No se pudo consultar el detalle."));
        const retry = makeElement("button", "button button-quiet", "Reintentar");
        retry.type = "button";
        retry.addEventListener("click", retryLoad);
        container.append(retry);
        return false;
    }
}

function historyTurnCard(turno) {
    const card = makeElement("article", "history-detail");
    historyLine(card, "Apertura", formatRestaurantDateTime(turno.fecha_apertura));
    historyLine(card, "Cierre", turno.fecha_cierre
        ? formatRestaurantDateTime(turno.fecha_cierre) : "Pendiente");
    historyLine(card, "Recaudación", turno.recaudacion
        ? `${turno.recaudacion.parcial ? "Parcial" : "Definitiva"}: ${historyMoney(turno.recaudacion.totales.declarados)}`
        : "No disponible: no hay cierre general histórico registrado");
    const details = document.createElement("details");
    details.append(makeElement("summary", "", "Ver detalle por mozo"));
    const content = makeElement("div", "history-detail-content");
    details.append(content);
    let loaded = false;
    let loading = false;
    const load = async () => {
        if (loaded || loading) return;
        loading = true;
        loaded = await loadHistoryDetail(turno.id, content, load);
        loading = false;
    };
    details.addEventListener("toggle", () => {
        if (details.open) return load();
    });
    card.append(details);
    return card;
}

async function loadHistoryList(type, page = 1) {
    const state = historyState[type];
    const generation = ++state.generation;
    const date = document.getElementById("history-date").value;
    const list = document.getElementById(`history-${type}-list`);
    const previous = document.getElementById(`history-${type}-prev`);
    const next = document.getElementById(`history-${type}-next`);
    previous.disabled = true;
    next.disabled = true;
    list.replaceChildren();
    document.getElementById(`history-${type}-page`).textContent = "";
    if (!date) {
        historyMessage(type, "Elegí una fecha para consultar el historial.");
        return;
    }
    const params = new URLSearchParams({
        desde: date, hasta: date, tipo_turno: type, page: String(page),
    });
    historyMessage(type, "Cargando historial…");
    try {
        const data = await fetchApi(`${HISTORY_TURNOS_URL}?${params}`);
        if (generation !== state.generation) return;
        if (!Array.isArray(data.results) || data.results.some((item) => item.tipo_turno !== type)) {
            throw new Error("El servidor devolvió un historial incompleto o de otro tipo de turno.");
        }
        state.page = page;
        for (const item of data.results) list.append(historyTurnCard(item));
        previous.disabled = !data.previous;
        next.disabled = !data.next;
        document.getElementById(`history-${type}-page`).textContent =
            `Página ${page} · ${data.count} registro(s)`;
        historyMessage(type, data.results.length ? "" : "No hay turnos registrados para esta fecha.");
    } catch (error) {
        if (generation !== state.generation) return;
        list.replaceChildren();
        document.getElementById(`history-${type}-page`).textContent = "";
        historyMessage(type, error.message || "No se pudo consultar el historial.", true);
    }
}

function historyToday() {
    const parts = new Intl.DateTimeFormat("en-US", {
        timeZone: RESTAURANT_TIME_ZONE, year: "numeric", month: "2-digit", day: "2-digit",
    }).formatToParts(new Date());
    const part = (name) => parts.find((item) => item.type === name).value;
    return `${part("year")}-${part("month")}-${part("day")}`;
}

function initializeHistorial() {
    const date = document.getElementById("history-date");
    date.value = historyToday();
    const refresh = () => {
        for (const type of ["TURNO_1", "TURNO_2"]) loadHistoryList(type);
    };
    document.getElementById("history-filter").addEventListener("submit", (event) => {
        event.preventDefault();
        refresh();
    });
    date.addEventListener("change", refresh);
    for (const type of ["TURNO_1", "TURNO_2"]) {
        document.getElementById(`history-${type}-prev`).addEventListener("click", () => {
            loadHistoryList(type, historyState[type].page - 1);
        });
        document.getElementById(`history-${type}-next`).addEventListener("click", () => {
            loadHistoryList(type, historyState[type].page + 1);
        });
    }
    refresh();
}
