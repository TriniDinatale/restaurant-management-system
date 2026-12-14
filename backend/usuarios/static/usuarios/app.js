"use strict";

const API = {
    csrf: "/api/usuarios/csrf/",
    login: "/api/usuarios/login/",
    logout: "/api/usuarios/logout/",
    me: "/api/usuarios/me/",
    mesas: "/api/pedidos/mesas/",
    cuentas: "/api/pedidos/cuentas/",
    preparaciones: "/api/pedidos/preparacion/",
    estadoPreparacion: (preparationId) =>
        `/api/pedidos/preparacion/${preparationId}/estado/`,
    retirosBarra: "/api/pedidos/barra/retiros/",
    confirmarRetiroBarra: (pedidoId) =>
        `/api/pedidos/barra/retiros/${pedidoId}/confirmar/`,
    productos: "/api/productos/",
    pedidosPorMesa: "/api/pedidos/mesas/cargas/",
    cargasBarra: "/api/pedidos/barra/cargas/",
    turnos: "/api/pedidos/turnos/",
    turnoActual: "/api/pedidos/turnos/actual/",
    cierreGeneral: (id) => `/api/pedidos/turnos/${id}/cierre/`,
    cierreRecaudacionMozo: "/api/pedidos/turnos/recaudacion/",
    consumoCuenta: (cuentaId) => `/api/pedidos/cuentas/${cuentaId}/consumo/`,
    cobrarCuenta: (cuentaId) => `/api/pedidos/cuentas/${cuentaId}/cobrar/`,
    cancelacionesCuenta: (cuentaId, detalleId) =>
        `/api/pedidos/cuentas/${cuentaId}/detalles/${detalleId}/cancelaciones/`,
    cancelacionesPendientes: "/api/pedidos/cancelaciones/pendientes/",
    notificacionesCancelacion: "/api/pedidos/cancelaciones/notificaciones/",
    marcarCancelacionesLeidas:
        "/api/pedidos/cancelaciones/notificaciones/leidas/",
    resolverCancelacion: (id) => `/api/pedidos/cancelaciones/${id}/resolver/`,
    avisosRetiro: "/api/pedidos/avisos/",
    marcarAvisoRetiroLeido: (noticeId) =>
        `/api/pedidos/avisos/${noticeId}/leido/`,
};

const ZONES = [
    ["SALON", "Salón interior"],
    ["VEREDA_A", "Vereda Alem"],
    ["VEREDA_B", "Vereda San Martín"],
    ["CALLE_SAN_MARTIN", "Calle San Martín"],
];

const TABLE_LAYOUT = {
    SALON: {
        1: { x: 110, y: 395 },
        2: { x: 230, y: 395 }, 3: { x: 230, y: 495 },
        4: { x: 230, y: 595 }, 5: { x: 230, y: 695 }, 6: { x: 230, y: 795 },
        7: { x: 330, y: 395 }, 8: { x: 330, y: 495 },
        9: { x: 330, y: 595 }, 10: { x: 330, y: 695 }, 11: { x: 330, y: 795 },
        12: { x: 430, y: 395 }, 13: { x: 430, y: 495 },
        14: { x: 430, y: 595 }, 15: { x: 430, y: 695 }, 16: { x: 430, y: 795 },
        17: { x: 530, y: 395 }, 18: { x: 530, y: 495 },
        19: { x: 530, y: 595 }, 20: { x: 530, y: 695 }, 21: { x: 530, y: 795 },
        22: { x: 630, y: 395 },
        23: { x: 710, y: 495 }, 24: { x: 810, y: 495 },
        25: { x: 710, y: 595 }, 26: { x: 810, y: 595 },
        37: { x: 540, y: 1055 }, 34: { x: 640, y: 1055 },
        31: { x: 740, y: 1055 }, 27: { x: 840, y: 1055 },
        38: { x: 540, y: 1155 }, 35: { x: 640, y: 1155 },
        32: { x: 740, y: 1155 }, 28: { x: 840, y: 1155 },
        39: { x: 540, y: 1255 }, 36: { x: 640, y: 1255 },
        33: { x: 740, y: 1255 }, 29: { x: 840, y: 1255 },
        30: { x: 840, y: 1355 },
    },
    VEREDA_A: {
        1: { x: 100, y: 205 }, 2: { x: 200, y: 205 },
        3: { x: 300, y: 205 }, 4: { x: 400, y: 205 },
        5: { x: 500, y: 205 }, 6: { x: 600, y: 205 }, 7: { x: 700, y: 205 },
        8: { x: 130, y: 105 }, 9: { x: 230, y: 105 },
        10: { x: 330, y: 105 }, 11: { x: 430, y: 105 },
        12: { x: 530, y: 105 }, 13: { x: 630, y: 105 }, 14: { x: 1065, y: 105 },
        15: { x: 965, y: 205 }, 16: { x: 1065, y: 205 },
    },
    VEREDA_B: {
        1: { x: 965, y: 420 }, 2: { x: 965, y: 520 },
        3: { x: 965, y: 620 }, 4: { x: 965, y: 720 },
        5: { x: 965, y: 820 }, 6: { x: 965, y: 1030 },
        7: { x: 965, y: 1130 }, 8: { x: 965, y: 1230 },
        9: { x: 965, y: 1330 }, 10: { x: 965, y: 1430 },
        11: { x: 1065, y: 420 }, 12: { x: 1065, y: 520 },
        13: { x: 1065, y: 620 }, 14: { x: 1065, y: 720 },
        15: { x: 1065, y: 820 }, 16: { x: 1065, y: 1030 },
        17: { x: 1065, y: 1130 }, 18: { x: 1065, y: 1230 },
        19: { x: 1065, y: 1330 }, 20: { x: 1065, y: 1430 },
    },
    CALLE_SAN_MARTIN: {
        1: { x: 1210, y: 520 }, 3: { x: 1210, y: 620 },
        5: { x: 1210, y: 720 }, 7: { x: 1210, y: 820 },
        9: { x: 1210, y: 920 }, 11: { x: 1210, y: 1020 },
        13: { x: 1210, y: 1120 },
        2: { x: 1310, y: 520 }, 4: { x: 1310, y: 620 },
        6: { x: 1310, y: 720 }, 8: { x: 1310, y: 820 },
        10: { x: 1310, y: 920 }, 12: { x: 1310, y: 1020 },
        14: { x: 1310, y: 1120 },
    },
};

const PLAN_REFERENCES = [
    ["Esquina", 940, 35],
    ["Puerta A", 45, 250],
    ["Puerta B", 850, 270],
    ["Puerta C", 935, 930],
    ["Caja", 185, 1355],
    ["Escalera ↑", 45, 450],
    ["Columna", 580, 690],
    ["Escenario", 680, 690, "floor-stage"],
];

const ROLE_LABELS = {
    ADMINISTRADOR: "Administrador",
    MOZO: "Mozo",
    BARRA: "Barra",
    COCINA: "Cocina",
};

const DELIVERY_STATUS_LABELS = {
    PENDIENTE: "Pendiente",
    RETIRO_HABILITADO: "Retiro habilitado",
    CANCELADO: "Cancelado",
};

function deliveryStatusDisplay(estado) {
    if (Object.hasOwn(DELIVERY_STATUS_LABELS, estado)) {
        return {
            label: DELIVERY_STATUS_LABELS[estado],
            className: `consumption-delivery-${estado.toLowerCase()}`,
        };
    }
    return {
        label: "Estado desconocido",
        className: "consumption-delivery-desconocido",
    };
}

const RESTAURANT_TIME_ZONE = "America/Argentina/Cordoba";

const SHIFT_TYPE_LABELS = {
    TURNO_1: "Turno 1 — Mañana",
    TURNO_2: "Turno 2 — Tarde/Noche",
};

const REVENUE_PAYMENT_METHODS = ["EFECTIVO", "TRANSFERENCIA", "TARJETA"];
const REVENUE_CLOSE_STATUS_LABELS = {
    BLOQUEADO: "Bloqueado",
    CONFIRMADO: "Confirmado",
    NO_REQUIERE_CIERRE: "No requiere cierre",
    PENDIENTE: "Pendiente",
};

let shiftOpenOperation = null;
let shiftOpenPending = false;
let shiftMessageIsError = false;
let shiftStatusError = false;
let shiftCloseTurnId = null;
let shiftCloseSummary = null;
let shiftCloseLoading = false;
let shiftCloseRefreshAgain = false;
let shiftCloseError = false;
let shiftClosePending = false;
let shiftCloseGeneration = 0;
let revenueCloseOperation = null;
let revenueClosePending = false;
let revenueCloseChecking = false;
let revenueCloseUncertain = false;
let revenueCloseTurn = null;
let revenueCloseWaiters = [];
let revenueCloseSummary = null;
let revenueCloseSelectedId = "";
let revenueCloseDetailGeneration = 0;
let revenueCloseInputsTouched = false;
let revenueCloseAmountError = false;
const panelMessageTimers = new Map();

let csrfToken = "";
let currentUser = null;
let floorPlanZoom = null;
let orderContext = null;
let orderProducts = [];
let selectedProducts = new Map();
let orderPending = false;
let orderCatalogLoaded = false;
let orderViewGeneration = 0;
let accountViewGeneration = 0;
let accountContext = null;
let accountReturnFocus = null;
let orderReturnFocus = null;
let cancellationContext = null;
let cancellationReturnFocus = null;
let cancellationViewGeneration = 0;
let cancellationPending = false;
let cancellationsViewGeneration = 0;
let notificationRefreshPending = false;
let notificationRefreshPromise = null;
const accountConsumptionRequests = new Map();
const inFlightGetRequests = new Map();
let apiReadEpoch = 0;
let accountConsumptionRefreshPromise = null;
let accountConsumptionRefreshAccountId = null;
let accountConsumptionStale = false;
let accountTotalCents = null;
let accountPaymentPending = false;
let operationalRefreshPromise = null;
let operationalRefreshAgain = false;
let operationalRefreshTimer = null;
let barRetirementMessageTimer = null;
let barPreparationMessageTimer = null;
const uncertainOrderAccounts = new Set();
const uncertainCancellationRequests = new Map();
const uncertainAccountPayments = new Map();
const recentlyClosedAccountIds = new Set();
const uncertainCancellationResolutions = new Set();
const resolvingCancellationRequests = new Set();
const cancellationNotificationStates = new Map();
const confirmingBarRetirements = new Set();
const transitioningBarPreparations = new Set();
const readingRetirementNotices = new Set();

function uncertainOrdersStorageKey(userId) {
    return `restaurant:uncertain-order-mesas:${userId}`;
}

function uncertainCancellationsStorageKey(userId) {
    return `restaurant:uncertain-cancellations:${userId}`;
}

function uncertainPaymentsStorageKey(userId) {
    return `restaurant:uncertain-account-payments:${userId}`;
}

function restoreUncertainAccountPayments(userId) {
    uncertainAccountPayments.clear();
    try {
        const saved = JSON.parse(
            sessionStorage.getItem(uncertainPaymentsStorageKey(userId)) || "[]",
        );
        if (!Array.isArray(saved)) {
            throw new Error("El registro local de cobros inciertos tiene un formato inválido.");
        }
        for (const entry of saved) {
            if (
                !Array.isArray(entry)
                || entry.length !== 2
                || !Number.isSafeInteger(entry[0])
                || entry[0] < 1
                || !entry[1]
                || entry[1].cuenta_id !== entry[0]
                || !Number.isSafeInteger(entry[1].mesa_id)
                || entry[1].mesa_id < 1
                || typeof entry[1].clave_idempotencia !== "string"
                || !/^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i
                    .test(entry[1].clave_idempotencia)
                || !/^(0|[1-9]\d*)\.\d{2}$/.test(entry[1].total_esperado)
                || !Array.isArray(entry[1].importes)
            ) {
                throw new Error("El registro local de cobros inciertos tiene datos inválidos.");
            }
            const seenMethods = new Set();
            for (const payment of entry[1].importes) {
                if (
                    !payment
                    || !["EFECTIVO", "TRANSFERENCIA", "TARJETA"].includes(payment.medio)
                    || seenMethods.has(payment.medio)
                    || !/^[1-9]\d*\.\d{2}$/.test(payment.importe)
                ) {
                    throw new Error("El registro local de cobros inciertos tiene pagos inválidos.");
                }
                seenMethods.add(payment.medio);
            }
            uncertainAccountPayments.set(entry[0], entry[1]);
        }
        return "";
    } catch (error) {
        uncertainAccountPayments.clear();
        return error.message || "No se pudieron recuperar las claves de cobro inciertas.";
    }
}

function persistUncertainAccountPayments() {
    try {
        sessionStorage.setItem(
            uncertainPaymentsStorageKey(currentUser.id),
            JSON.stringify([...uncertainAccountPayments.entries()]),
        );
        return true;
    } catch {
        return false;
    }
}

function restoreUncertainCancellationRequests(userId) {
    uncertainCancellationRequests.clear();
    try {
        const saved = JSON.parse(
            sessionStorage.getItem(uncertainCancellationsStorageKey(userId)) || "[]",
        );
        if (!Array.isArray(saved)) {
            throw new Error("El registro local de cancelaciones inciertas tiene un formato inválido.");
        }
        for (const entry of saved) {
            if (
                !Array.isArray(entry)
                || entry.length !== 2
                || typeof entry[0] !== "string"
                || !/^\d+:\d+$/.test(entry[0])
                || !entry[1]
                || typeof entry[1].clave_idempotencia !== "string"
                || !/^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i
                    .test(entry[1].clave_idempotencia)
                || !isValidQuantity(String(entry[1].cantidad))
                || (
                    entry[1].motivo !== undefined
                    && typeof entry[1].motivo !== "string"
                )
            ) {
                throw new Error("El registro local de cancelaciones inciertas tiene datos inválidos.");
            }
            uncertainCancellationRequests.set(entry[0], entry[1]);
        }
        return "";
    } catch (error) {
        uncertainCancellationRequests.clear();
        return error.message
            || "No se pudieron recuperar las claves de solicitudes inciertas.";
    }
}

function persistUncertainCancellationRequests() {
    try {
        sessionStorage.setItem(
            uncertainCancellationsStorageKey(currentUser.id),
            JSON.stringify([...uncertainCancellationRequests.entries()]),
        );
        return true;
    } catch {
        return false;
    }
}

function restoreUncertainOrderMesas(userId) {
    uncertainOrderAccounts.clear();
    try {
        const savedIds = JSON.parse(
            sessionStorage.getItem(uncertainOrdersStorageKey(userId)) || "[]",
        );
        if (!Array.isArray(savedIds)) {
            throw new Error("El registro local de envíos inciertos tiene un formato inválido.");
        }
        for (const id of savedIds) {
            if (Number.isSafeInteger(id) && id > 0) {
                uncertainOrderAccounts.add(id);
            }
        }
        return "";
    } catch (error) {
        return error.message
            || "No se pudieron recuperar los bloqueos de envíos inciertos.";
    }
}

function markOrderUncertain(mesaId) {
    uncertainOrderAccounts.add(mesaId);
    try {
        sessionStorage.setItem(
            uncertainOrdersStorageKey(currentUser.id),
            JSON.stringify([...uncertainOrderAccounts]),
        );
    } catch {
        showMessage(
            "El envío no pudo confirmarse y quedó bloqueado en esta página, "
                + "pero el navegador no pudo guardar el bloqueo para recargas.",
            true,
        );
    }
}

function showMessage(text, isError = false) {
    const message = document.getElementById("page-message");
    if (!message) return;
    message.textContent = text;
    message.classList.toggle("message-error", isError);
    message.hidden = !text;
}

function formatApiError(data, fallback) {
    if (!data) return fallback;
    if (typeof data === "string") return data;
    if (Array.isArray(data)) {
        return data
            .map((item) => formatApiError(item, ""))
            .filter(Boolean)
            .join(" ") || fallback;
    }
    if (typeof data.detail === "string") return data.detail;
    const messages = Object.entries(data)
        .flatMap(([field, messages]) => {
            const values = Array.isArray(messages) ? messages : [messages];
            return values.map((message) => {
                const label = field === "mesa" ? "Mesa" : field;
                const detail = formatApiError(message, "");
                return detail ? `${label}: ${detail}` : "";
            });
        })
        .filter(Boolean)
        .join(" ");
    return messages || fallback;
}

async function readJson(response) {
    try {
        return await response.json();
    } catch {
        return null;
    }
}

async function fetchCsrfToken() {
    const response = await fetch(API.csrf, {
        credentials: "same-origin",
        headers: { Accept: "application/json" },
    });
    const data = await readJson(response);
    if (!response.ok || !data || typeof data.csrfToken !== "string") {
        throw new Error("No se pudo preparar la protección CSRF. Actualizá la página.");
    }
    csrfToken = data.csrfToken;
    return csrfToken;
}

class StaleApiReadError extends Error {}

function invalidateReadRequests() {
    apiReadEpoch += 1;
    inFlightGetRequests.clear();
    accountConsumptionRequests.clear();
}

function fetchApi(url, options = {}) {
    const method = (options.method || "GET").toUpperCase();
    const readOnly = ["GET", "HEAD"].includes(method);
    const requestKey = `${method} ${url}`;
    if (readOnly && inFlightGetRequests.has(requestKey)) {
        return inFlightGetRequests.get(requestKey);
    }
    const requestEpoch = apiReadEpoch;

    const request = (async () => {
        const headers = { Accept: "application/json", ...(options.headers || {}) };
        if (options.body !== undefined) headers["Content-Type"] = "application/json";
        if (!["GET", "HEAD", "OPTIONS", "TRACE"].includes(method)) {
            headers["X-CSRFToken"] = await fetchCsrfToken();
        }

        const response = await fetch(url, {
            ...options,
            method,
            headers,
            credentials: "same-origin",
        });
        const data = await readJson(response);
        if (!response.ok) {
            if (response.status === 401 || response.status === 403) {
                await handleAuthenticationFailure();
            }
            const error = new Error(
                formatApiError(data, "No se pudo completar la solicitud."),
            );
            error.status = response.status;
            throw error;
        }
        if (readOnly && requestEpoch !== apiReadEpoch) {
            throw new StaleApiReadError("La respuesta quedó desactualizada.");
        }
        return data;
    })();
    if (!readOnly) {
        return request.then(
            (data) => {
                invalidateReadRequests();
                return data;
            },
            (error) => {
                invalidateReadRequests();
                throw error;
            },
        );
    }

    const trackedRequest = request.finally(() => {
        if (inFlightGetRequests.get(requestKey) === trackedRequest) {
            inFlightGetRequests.delete(requestKey);
        }
    });
    inFlightGetRequests.set(requestKey, trackedRequest);
    return trackedRequest;
}

async function handleAuthenticationFailure() {
    let response;
    try {
        response = await fetch(API.me, {
            credentials: "same-origin",
            headers: { Accept: "application/json" },
        });
    } catch {
        showMessage("No se pudo verificar la sesión. Revisá la conexión e intentá actualizar.", true);
        return;
    }

    if (response.status === 401 || response.status === 403) {
        window.location.assign("/");
        return;
    }
    if (!response.ok) {
        showMessage("No se pudo verificar la sesión. Intentá actualizar.", true);
    }
}

async function submitLogin(event) {
    event.preventDefault();
    showMessage("");
    const form = event.currentTarget;
    const submitButton = form.querySelector('button[type="submit"]');
    const username = form.elements.username.value.trim();
    const password = form.elements.password.value;
    submitButton.disabled = true;
    submitButton.textContent = "Ingresando…";

    try {
        const token = await fetchCsrfToken();
        const response = await fetch(API.login, {
            method: "POST",
            credentials: "same-origin",
            headers: {
                Accept: "application/json",
                "Content-Type": "application/json",
                "X-CSRFToken": token,
            },
            body: JSON.stringify({ username, password }),
        });
        const data = await readJson(response);
        if (!response.ok) {
            throw new Error(formatApiError(data, "No se pudo iniciar sesión."));
        }
        form.reset();
        window.location.assign("/");
    } catch (error) {
        showMessage(error.message || "No se pudo iniciar sesión. Intentá nuevamente.", true);
        submitButton.disabled = false;
        submitButton.textContent = "Ingresar";
    }
}

function roleName(role) {
    return ROLE_LABELS[role] || role;
}

function showUser(user) {
    currentUser = user;
    const label = document.getElementById("user-label");
    if (label) label.textContent = `${user.username} · ${roleName(user.rol)}`;
}

async function loadCurrentUser() {
    try {
        const user = await fetchApi(API.me);
        showUser(user);
        return user;
    } catch (error) {
        showMessage(error.message || "No se pudo cargar el usuario.", true);
        return null;
    }
}

async function logout() {
    const button = document.getElementById("logout-button");
    button.disabled = true;
    try {
        await fetchApi(API.logout, { method: "POST", body: "{}" });
        window.location.assign("/");
    } catch (error) {
        showMessage(error.message || "No se pudo cerrar la sesión.", true);
        button.disabled = false;
    }
}

function makeElement(tag, className, text) {
    const element = document.createElement(tag);
    if (className) element.className = className;
    if (text !== undefined) element.textContent = text;
    return element;
}

function captureListView(container) {
    const focused = container.contains(document.activeElement)
        ? document.activeElement.closest(
            "[data-preparation-id], [data-order-id], [data-request-id], [data-notice-id], [data-table-id], [data-delivery-id], [data-floor-control]",
        )
        : null;
    const focusAttribute = focused
        ? [...focused.attributes].find((attribute) => attribute.name.startsWith("data-"))
        : null;
    return {
        scrollTop: container.scrollTop,
        windowScrollY: window.scrollY,
        focusAttribute: focusAttribute && focusAttribute.name,
        focusValue: focusAttribute && focusAttribute.value,
        focusTagName: focused && focused.tagName,
    };
}

function restoreListView(container, state) {
    container.scrollTop = state.scrollTop;
    if (window.scrollY !== state.windowScrollY) {
        window.scrollTo(window.scrollX, state.windowScrollY);
    }
    if (!state.focusAttribute) return;
    const candidates = [...container.querySelectorAll(
        `[${state.focusAttribute}]`,
    )].filter((element) => (
        element.getAttribute(state.focusAttribute) === state.focusValue
    ));
    const replacement = candidates.find(
        (element) => element.tagName === state.focusTagName,
    ) || candidates[0];
    if (replacement) replacement.focus();
}

function canLoadOrder(cuenta) {
    if (!currentUser) return false;
    if (currentUser.rol === "MOZO") {
        return !cuenta
            || cuenta.mozo_responsable_id === null
            || cuenta.mozo_responsable_id === currentUser.id;
    }
    return currentUser.rol === "BARRA" && Boolean(cuenta);
}

function canPlaceOrder(cuenta) {
    if (!currentUser) return false;
    if (cuenta && uncertainAccountPayments.has(cuenta.id)) return false;
    if (cuenta && cuenta.estado === "INCIERTA") return false;
    if (currentUser.rol === "MOZO") {
        return !cuenta
            || cuenta.mozo_responsable_id === null
            || cuenta.mozo_responsable_id === currentUser.id;
    }
    return currentUser.rol === "BARRA"
        && Boolean(cuenta)
        && cuenta.mozo_responsable_id !== null;
}

function canRequestCancellation(cuenta) {
    return Boolean(
        currentUser
        && currentUser.rol === "MOZO"
        && cuenta
        && cuenta.mozo_responsable_id === currentUser.id,
    );
}

function canChargeAccount(cuenta) {
    return Boolean(
        currentUser
        && currentUser.rol === "MOZO"
        && cuenta
        && cuenta.mozo_responsable_id === currentUser.id,
    );
}

function cancellationDetailKey(cuentaId, detailId) {
    return `${cuentaId}:${detailId}`;
}

function generateIdempotencyKey() {
    const cryptoApi = typeof globalThis === "undefined"
        ? null
        : globalThis.crypto;
    if (cryptoApi && typeof cryptoApi.randomUUID === "function") {
        return cryptoApi.randomUUID();
    }
    if (!cryptoApi || typeof cryptoApi.getRandomValues !== "function") {
        throw new Error(
            "Este navegador no permite generar una clave segura para la solicitud. "
                + "Usá un navegador actualizado con soporte de aleatoriedad criptográfica.",
        );
    }

    const bytes = new Uint8Array(16);
    try {
        cryptoApi.getRandomValues(bytes);
    } catch (error) {
        const reason = error instanceof Error && error.message
            ? ` (${error.message})`
            : "";
        throw new Error(
            `No se pudo generar una clave segura para la solicitud${reason}.`,
        );
    }
    bytes[6] = (bytes[6] & 0x0f) | 0x40;
    bytes[8] = (bytes[8] & 0x3f) | 0x80;
    const hex = [...bytes].map((byte) => byte.toString(16).padStart(2, "0"));
    return [
        hex.slice(0, 4).join(""),
        hex.slice(4, 6).join(""),
        hex.slice(6, 8).join(""),
        hex.slice(8, 10).join(""),
        hex.slice(10, 16).join(""),
    ].join("-");
}

function reconcileUncertainCancellationRequests(cuentaId, consumption) {
    const foundKeys = new Set();
    for (const pedido of consumption.pedidos) {
        for (const detalle of pedido.detalles) {
            for (const solicitud of detalle.solicitudes_cancelacion || []) {
                foundKeys.add(solicitud.clave_idempotencia);
            }
        }
    }
    const prefix = `${cuentaId}:`;
    let changed = false;
    for (const [detailKey, operation] of uncertainCancellationRequests) {
        if (
            detailKey.startsWith(prefix)
            && foundKeys.has(operation.clave_idempotencia)
        ) {
            uncertainCancellationRequests.delete(detailKey);
            changed = true;
        }
    }
    if (changed) persistUncertainCancellationRequests();
}

function renderTableButton(mesa, cuenta) {
    const button = makeElement("button", "zone-table-button");
    button.type = "button";
    button.append(makeElement("span", "zone-table-number", String(mesa.numero)));
    if (mesa.comida_pendiente_desde) {
        const since = Date.parse(mesa.comida_pendiente_desde);
        if (Number.isFinite(since)) {
            const wait = makeElement("span", "zone-table-wait");
            wait.dataset.foodSince = String(since);
            wait.id = `table-wait-${mesa.id}`;
            button.setAttribute("aria-describedby", wait.id);
            updateTableWait(wait);
            button.append(wait);
        } else {
            console.error("Fecha de comida pendiente inválida para la mesa", mesa.id);
        }
    }
    const uncertain = uncertainOrderAccounts.has(mesa.id);
    const uncertainPayment = [...uncertainAccountPayments.entries()]
        .find(([, operation]) => operation.mesa_id === mesa.id);
    const status = !cuenta
        ? uncertainPayment
            ? "Cobro sin confirmar · seleccioná para reintentar"
            : "Sin cuenta abierta"
        : `Cuenta abierta · ${cuenta.mozo_responsable_nombre || "Sin responsable"}`;
    button.setAttribute(
        "aria-label",
        `${mesa.identificacion}. ${status}${uncertain
            ? ". Envío anterior sin confirmar; nueva carga bloqueada."
            : ""}`,
    );
    button.dataset.tableId = String(mesa.id);
    button.disabled = !canLoadOrder(cuenta) || uncertain;
    if (!button.disabled) {
        button.addEventListener("click", () => {
            if (!cuenta && uncertainPayment) {
                openAccountForm(mesa, {
                    id: uncertainPayment[0],
                    mesa: mesa.id,
                    estado: "INCIERTA",
                    mozo_responsable_id: currentUser.id,
                    mozo_responsable_nombre: currentUser.username,
                });
            } else {
                openAccountForm(mesa, cuenta);
            }
        });
    }
    return button;
}

function updateTableWait(wait) {
    const minutes = Math.max(0, Math.floor((Date.now() - Number(wait.dataset.foodSince)) / 60000));
    wait.textContent = `${minutes} min`;
    wait.setAttribute("aria-label", `Comida pendiente hace ${minutes} minutos`);
}

function updateTableWaitTimes() {
    const container = document.getElementById("zones");
    if (!container) return;
    container.querySelectorAll(".zone-table-wait").forEach(updateTableWait);
}

function formatMoney(value) {
    const amount = Number(value);
    if (!Number.isFinite(amount)) return "Precio no disponible";
    return new Intl.NumberFormat("es-AR", {
        style: "currency",
        currency: "ARS",
    }).format(amount);
}

function parseRevenueMoneyCents(value, allowNegative = false) {
    const normalized = String(value).trim().replace(",", ".");
    const match = normalized.match(
        allowNegative
            ? /^(-?)(0|[1-9]\d{0,9})(?:\.(\d{1,2}))?$/
            : /^(0|[1-9]\d{0,9})(?:\.(\d{1,2}))?$/,
    );
    if (!match) return null;
    const negative = allowNegative && match[1] === "-";
    const whole = BigInt(allowNegative ? match[2] : match[1]);
    const fraction = (allowNegative ? match[3] : match[2]) || "";
    const cents = whole * 100n + BigInt(fraction.padEnd(2, "0") || "0");
    if (cents > 999999999999n) return null;
    return negative ? -cents : cents;
}

function centsToRevenueMoney(cents) {
    const negative = cents < 0n;
    const absolute = negative ? -cents : cents;
    const whole = absolute / 100n;
    const fraction = String(absolute % 100n).padStart(2, "0");
    return `${negative ? "-" : ""}${whole}.${fraction}`;
}

function formatRevenueCents(cents) {
    const negative = cents < 0n;
    const absolute = negative ? -cents : cents;
    const integer = new Intl.NumberFormat("es-AR", {
        maximumFractionDigits: 0,
    }).format(absolute / 100n);
    const fraction = String(absolute % 100n).padStart(2, "0");
    const currencyParts = new Intl.NumberFormat("es-AR", {
        style: "currency",
        currency: "ARS",
        minimumFractionDigits: 2,
        maximumFractionDigits: 2,
    }).formatToParts(negative ? -1 : 0);
    return currencyParts.map((part) => {
        if (part.type === "integer") return integer;
        if (part.type === "fraction") return fraction;
        return part.value;
    }).join("");
}

function moneyToCents(value) {
    const normalized = String(value).trim().replace(",", ".");
    if (!/^(0|[1-9]\d*)(?:\.\d{1,2})?$/.test(normalized)) return null;
    const [whole, fraction = ""] = normalized.split(".");
    const cents = Number(whole) * 100 + Number(fraction.padEnd(2, "0"));
    return Number.isSafeInteger(cents) ? cents : null;
}

function centsToMoney(cents) {
    return `${Math.floor(cents / 100)}.${String(cents % 100).padStart(2, "0")}`;
}

function setOrderMessage(text, isError = false, isUncertain = false) {
    const message = document.getElementById("order-message");
    message.textContent = text;
    message.classList.toggle("message-error", isError);
    message.classList.toggle("order-uncertain", isUncertain);
    message.hidden = !text;
}

function isValidQuantity(value) {
    if (!/^[1-9]\d*$/.test(value)) return false;
    return Number.isSafeInteger(Number(value));
}

function updateOrderTotal() {
    let total = 0;
    let valid = selectedProducts.size > 0;
    let validQuantities = true;
    for (const { product, quantity } of selectedProducts.values()) {
        if (!isValidQuantity(quantity)) {
            valid = false;
            validQuantities = false;
            continue;
        }
        total += Number(product.precio) * Number(quantity);
    }
    document.getElementById("order-total").textContent =
        `Total estimado: ${validQuantities ? formatMoney(total) : "—"}`;
    const uncertain = orderContext
        && uncertainOrderAccounts.has(orderContext.mesa.id);
    const submit = document.getElementById("order-submit");
    submit.disabled = !valid
        || !orderCatalogLoaded
        || orderPending
        || uncertain
        || !orderContext
        || !canPlaceOrder(orderContext.cuenta);
    if (uncertain) {
        submit.textContent = "Resultado sin confirmar";
    } else if (orderPending) {
        submit.textContent = "Enviando…";
    } else {
        submit.textContent = "Enviar pedido";
    }
}

function setOrderPending(pending) {
    orderPending = pending;
    document.getElementById("order-cancel").disabled = pending;
    document.getElementById("order-close").disabled = pending;
    document.getElementById("product-search").disabled = pending;
    document
        .querySelectorAll("#product-catalog button, #order-summary input, #order-summary button")
        .forEach((control) => {
            control.disabled = pending;
        });
    updateOrderTotal();
}

function renderProductCatalog() {
    const container = document.getElementById("product-catalog");
    const query = document.getElementById("product-search").value
        .trim()
        .toLocaleLowerCase("es");
    const filtered = orderProducts.filter((product) =>
        product.nombre.toLocaleLowerCase("es").includes(query),
    );
    container.replaceChildren();
    if (filtered.length === 0) {
        container.append(makeElement(
            "p",
            "catalog-empty",
            query ? "No hay productos que coincidan con la búsqueda."
                : "No hay productos disponibles.",
        ));
        return;
    }

    const categories = new Map();
    for (const product of filtered) {
        const name = product.categoria_nombre || "Sin categoría";
        if (!categories.has(name)) categories.set(name, []);
        categories.get(name).push(product);
    }
    for (const [categoryName, products] of [...categories].sort(([a], [b]) =>
        a.localeCompare(b, "es"),
    )) {
        const section = makeElement("section", "product-category");
        section.append(makeElement("h3", "", categoryName));
        for (const product of products) {
            const row = makeElement("div", "product-choice");
            const info = makeElement("div", "product-info");
            info.append(makeElement("span", "product-name", product.nombre));
            info.append(makeElement("span", "product-price", formatMoney(product.precio)));
            row.append(info);
            const isSelected = selectedProducts.has(product.id);
            const button = makeElement(
                "button",
                "button button-secondary",
                isSelected ? "Agregado" : "Agregar",
            );
            button.type = "button";
            button.disabled = isSelected
                || orderPending
                || !orderContext
                || !canPlaceOrder(orderContext.cuenta);
            button.addEventListener("click", () => addOrderProduct(product));
            row.append(button);
            section.append(row);
        }
        container.append(section);
    }
}

function renderOrderSummary() {
    const summary = document.getElementById("order-summary");
    summary.replaceChildren();
    if (selectedProducts.size === 0) {
        summary.append(makeElement("p", "summary-empty", "Todavía no agregaste productos."));
        updateOrderTotal();
        return;
    }

    for (const [productId, item] of selectedProducts) {
        const row = makeElement("div", "summary-item");
        const info = makeElement("div", "summary-info");
        info.append(makeElement("span", "summary-name", item.product.nombre));
        info.append(makeElement(
            "span",
            "summary-price",
            `${formatMoney(item.product.precio)} c/u`,
        ));
        row.append(info);

        const controls = makeElement("div", "summary-item-controls");
        const quantity = makeElement("input", "summary-quantity");
        quantity.type = "number";
        quantity.min = "1";
        quantity.step = "1";
        quantity.inputMode = "numeric";
        quantity.setAttribute("aria-label", `Cantidad de ${item.product.nombre}`);
        quantity.value = item.quantity;
        quantity.addEventListener("input", () => {
            item.quantity = quantity.value;
            quantity.setCustomValidity(
                isValidQuantity(quantity.value)
                    ? ""
                    : "Ingresá una cantidad entera positiva.",
            );
            updateOrderTotal();
        });
        controls.append(quantity);

        const remove = makeElement("button", "button button-quiet summary-remove", "Quitar");
        remove.type = "button";
        remove.addEventListener("click", () => {
            selectedProducts.delete(productId);
            renderOrderSummary();
            renderProductCatalog();
        });
        controls.append(remove);
        row.append(controls);
        summary.append(row);
    }
    updateOrderTotal();
}

function addOrderProduct(product) {
    if (
        orderPending
        || !orderContext
        || !canPlaceOrder(orderContext.cuenta)
        || selectedProducts.has(product.id)
    ) return;
    selectedProducts.set(product.id, { product, quantity: "1" });
    renderOrderSummary();
    renderProductCatalog();
}

function isCurrentOrderView(generation) {
    return orderViewGeneration === generation
        && Boolean(orderContext)
        && !document.getElementById("order-overlay").hidden;
}

function isCurrentAccountView(generation) {
    return accountViewGeneration === generation
        && Boolean(accountContext)
        && !document.getElementById("account-overlay").hidden;
}

function isCurrentCancellationView(generation) {
    return cancellationViewGeneration === generation
        && Boolean(cancellationContext)
        && !document.getElementById("cancellation-overlay").hidden
        && document.getElementById("account-overlay").hidden;
}

function setAccountMessage(text, isError = false) {
    const message = document.getElementById("account-message");
    message.textContent = text;
    message.classList.toggle("message-error", isError);
    message.hidden = !text;
}

function setAccountPaymentMessage(text, isError = false) {
    const message = document.getElementById("payment-message");
    message.textContent = text;
    message.classList.toggle("message-error", isError);
    message.hidden = !text;
}

function accountPaymentValues() {
    return ["EFECTIVO", "TRANSFERENCIA", "TARJETA"].map((medio) => ({
        medio,
        input: document.querySelector(`#payment-${medio.toLowerCase()}`),
    }));
}

function updateAccountPayment() {
    const form = document.getElementById("account-payment");
    if (!form) return;
    const cuenta = accountContext && accountContext.cuenta;
    const enabled = canChargeAccount(cuenta);
    form.hidden = !enabled;
    if (!enabled) return;

    const retryOperation = uncertainAccountPayments.get(cuenta.id);
    document.getElementById("payment-current-total").textContent =
        accountTotalCents === null
            ? "Consultando el total vigente…"
            : `Total vigente: ${formatMoney(centsToMoney(accountTotalCents))}`;
    document.getElementById("payment-methods").hidden =
        accountTotalCents === 0;

    let amountCents = 0;
    let valid = true;
    for (const { input } of accountPaymentValues()) {
        input.disabled = accountPaymentPending || Boolean(retryOperation);
        if (input.value.trim() === "") continue;
        const cents = moneyToCents(input.value);
        if (cents === null || cents <= 0) {
            valid = false;
        } else {
            amountCents += cents;
        }
    }
    const difference = accountTotalCents === null
        ? null
        : accountTotalCents - amountCents;
    const differenceLabel = difference === null
        ? "Diferencia pendiente: —"
        : difference > 0
            ? `Diferencia pendiente: ${formatMoney(centsToMoney(difference))}`
            : difference < 0
                ? `Excede el total por: ${formatMoney(centsToMoney(-difference))}`
                : "Diferencia pendiente: $0,00";
    document.getElementById("payment-difference").textContent =
        retryOperation
            ? "Hay un cobro sin confirmación. Reintentá la misma operación."
            : differenceLabel;

    const submit = document.getElementById("account-payment-submit");
    submit.disabled = accountPaymentPending
        || (accountTotalCents === null && !retryOperation)
        || (!retryOperation && (
            accountConsumptionStale
            || !valid
            || (accountTotalCents > 0 && amountCents !== accountTotalCents)
        ));
    submit.textContent = accountPaymentPending
        ? "Procesando…"
        : retryOperation
            ? "Reintentar cobro y cierre"
            : accountTotalCents === 0
                ? "Cerrar cuenta"
                : "Cobrar y cerrar";
    for (const { input } of accountPaymentValues()) {
        input.disabled = accountPaymentPending || Boolean(retryOperation)
            || accountTotalCents === 0;
    }
}

function initializeAccountPaymentForm(cuenta) {
    const form = document.getElementById("account-payment");
    form.reset();
    accountTotalCents = null;
    accountPaymentPending = false;
    setAccountPaymentMessage("");
    if (cuenta) {
        const operation = uncertainAccountPayments.get(cuenta.id);
        if (operation) {
            const fields = new Map(accountPaymentValues().map(({ medio, input }) => [
                medio,
                input,
            ]));
            for (const payment of operation.importes) {
                fields.get(payment.medio).value = payment.importe;
            }
        }
    }
    updateAccountPayment();
}

function showNoConsumption() {
    const container = document.getElementById("account-consumption");
    container.replaceChildren(makeElement("p", "summary-empty", "Sin consumos"));
    document.getElementById("consumption-loading").hidden = true;
    const total = document.getElementById("account-total");
    total.textContent = "Total acumulado: $0,00";
    total.hidden = false;
    accountTotalCents = 0;
    updateAccountPayment();
}

function showUnassignedAccountMessage() {
    document.getElementById("account-consumption").replaceChildren(
        makeElement(
            "p",
            "summary-empty",
            "El consumo no está disponible hasta que la cuenta tenga responsable.",
        ),
    );
    document.getElementById("consumption-loading").hidden = true;
    document.getElementById("account-total").hidden = true;
}

function showAccountError(message) {
    document.getElementById("consumption-loading").hidden = true;
    document.getElementById("account-consumption").replaceChildren();
    document.getElementById("account-total").hidden = true;
    accountTotalCents = null;
    updateAccountPayment();
    setAccountMessage(message, true);
}

function setActiveFormOverlay(activeOverlayId) {
    for (const overlayId of [
        "account-overlay",
        "order-overlay",
        "cancellation-overlay",
    ]) {
        const overlay = document.getElementById(overlayId);
        if (overlay) overlay.inert = overlayId !== activeOverlayId;
    }
}

function canViewCurrentAccountConsumption(cuenta) {
    return Boolean(
        cuenta
        && currentUser
        && (
            currentUser.rol === "BARRA"
            || (
                currentUser.rol === "MOZO"
                && cuenta.mozo_responsable_id === currentUser.id
            )
        ),
    );
}

function fetchAccountConsumption(cuentaId) {
    const pendingRequest = accountConsumptionRequests.get(cuentaId);
    if (pendingRequest) return pendingRequest;

    const request = fetchApi(API.consumoCuenta(cuentaId)).finally(() => {
        if (accountConsumptionRequests.get(cuentaId) === request) {
            accountConsumptionRequests.delete(cuentaId);
        }
    });
    accountConsumptionRequests.set(cuentaId, request);
    return request;
}

async function refreshAccountConsumption(cuentaId) {
    if (
        !accountContext
        || !accountContext.cuenta
        || accountContext.cuenta.id !== cuentaId
        || !canViewCurrentAccountConsumption(accountContext.cuenta)
    ) return false;

    accountConsumptionStale = true;
    updateAccountPayment();
    if (document.getElementById("account-overlay").hidden) {
        return true;
    }

    if (accountConsumptionRefreshPromise) {
        const pendingAccountId = accountConsumptionRefreshAccountId;
        const refreshed = await accountConsumptionRefreshPromise;
        if (
            !accountContext
            || !accountContext.cuenta
            || accountContext.cuenta.id !== cuentaId
            || !canViewCurrentAccountConsumption(accountContext.cuenta)
        ) return false;
        if (document.getElementById("account-overlay").hidden) {
            accountConsumptionStale = true;
            return true;
        }
        if (pendingAccountId === cuentaId) {
            if (refreshed && !accountConsumptionStale) return true;
            if (!refreshed) return false;
        }
    }

    const contextAtStart = accountContext;
    const generation = accountViewGeneration;
    const request = (async () => {
        try {
            const data = await fetchAccountConsumption(cuentaId);
            if (
                accountContext !== contextAtStart
                || accountViewGeneration !== generation
                || !accountContext.cuenta
                || accountContext.cuenta.id !== cuentaId
                || !canViewCurrentAccountConsumption(accountContext.cuenta)
            ) return false;
            if (document.getElementById("account-overlay").hidden) {
                accountConsumptionStale = true;
                return true;
            }
            reconcileUncertainCancellationRequests(cuentaId, data);
            accountConsumptionStale = false;
            if (accountContext.cuenta.estado === "INCIERTA") {
                accountContext.cuenta.estado = "ABIERTA";
                updateAccountHeader();
            }
            renderAccountConsumption(data);
            updateAccountPayment();
            if (uncertainOrderAccounts.has(accountContext.mesa.id)) {
                updateAccountHeader();
            } else {
                setAccountMessage("");
            }
            return true;
        } catch (error) {
            if (error instanceof StaleApiReadError) {
                accountConsumptionStale = true;
                return false;
            }
            if (
                accountContext === contextAtStart
                && accountViewGeneration === generation
                && !document.getElementById("account-overlay").hidden
            ) {
                accountConsumptionStale = true;
                updateAccountPayment();
                setAccountMessage(
                    "No se pudo actualizar el consumo. Se conserva la información mostrada.",
                );
            }
            return false;
        } finally {
            if (accountConsumptionRefreshPromise === request) {
                accountConsumptionRefreshPromise = null;
                accountConsumptionRefreshAccountId = null;
            }
        }
    })();
    accountConsumptionRefreshPromise = request;
    accountConsumptionRefreshAccountId = cuentaId;
    return request;
}

function cancellationStatusLabel(status) {
    return {
        PENDIENTE: "Pendiente",
        ACEPTADA: "Aceptada",
        RECHAZADA: "Rechazada",
    }[status] || "Estado desconocido";
}

function renderCancellationHistory(detail, row) {
    for (const solicitud of detail.solicitudes_cancelacion || []) {
        const item = makeElement("div", `cancellation-history cancellation-${solicitud.estado.toLowerCase()}`);
        const outcome = solicitud.estado === "PENDIENTE"
            ? "sin descontar del consumo"
            : solicitud.estado === "ACEPTADA"
                ? "unidades descontadas"
                : "sin descuento";
        item.append(makeElement(
            "strong",
            "",
            `${cancellationStatusLabel(solicitud.estado)} · ${solicitud.cantidad} u. · ${outcome}`,
        ));
        if (solicitud.motivo) {
            item.append(makeElement("span", "", `Motivo: ${solicitud.motivo}`));
        }
        row.append(item);
    }
}

function renderAccountConsumption(consumption) {
    const container = document.getElementById("account-consumption");
    const scrollTop = container.scrollTop;
    const focusedButton = container.contains(document.activeElement)
        ? document.activeElement.closest(".cancellation-request-open")
        : null;
    const focusedDetailId = focusedButton && focusedButton.dataset.detailId;
    container.replaceChildren();
    if (consumption.pedidos.length === 0) {
        container.append(makeElement("p", "summary-empty", "Sin consumos"));
    } else {
        for (const pedido of consumption.pedidos) {
            const order = makeElement("section", "consumption-order");
            const orderHeading = makeElement("div", "consumption-order-heading");
            const authorName = pedido.autor_nombre || "Autor no disponible";
            const date = new Date(pedido.fecha_creacion);
            const createdAt = Number.isNaN(date.getTime())
                ? "Fecha no disponible"
                : new Intl.DateTimeFormat("es-AR", {
                    dateStyle: "short",
                    timeStyle: "short",
                }).format(date);
            orderHeading.append(makeElement("strong", "", `Pedido · ${createdAt}`));
            orderHeading.append(makeElement("span", "", `Autor: ${authorName}`));
            if (pedido.agregado_por_barra) {
                orderHeading.append(makeElement(
                    "span",
                    "consumption-barra-label",
                    `Agregado por barra · ${authorName}`,
                ));
            }
            order.append(orderHeading);
            for (const detalle of pedido.detalles) {
                const row = makeElement("div", "consumption-item");
                row.dataset.detailId = String(detalle.id);
                row.tabIndex = -1;
                const productInfo = makeElement("div", "consumption-product");
                productInfo.append(makeElement(
                    "span",
                    "consumption-product-name",
                    detalle.producto_nombre,
                ));
                productInfo.append(makeElement(
                    "span",
                    "consumption-item-price",
                    `${formatMoney(detalle.precio_unitario)} c/u`,
                ));
                const deliveryState = deliveryStatusDisplay(detalle.estado_entrega);
                productInfo.append(makeElement(
                    "span",
                    `consumption-delivery-status ${deliveryState.className}`,
                    deliveryState.label,
                ));
                row.append(productInfo);
                row.append(makeElement(
                    "span",
                    "consumption-quantity",
                    `Original: ${detalle.cantidad} · Canceladas: ${
                        detalle.cantidad_cancelada
                    } · Vigentes: ${detalle.cantidad_vigente}`,
                ));
                row.append(makeElement(
                    "strong",
                    "consumption-subtotal",
                    `Vigente: ${formatMoney(detalle.subtotal)}`,
                ));
                if (Number(detalle.subtotal_original) !== Number(detalle.subtotal)) {
                    row.append(makeElement(
                        "span",
                        "consumption-original-subtotal",
                        `Original: ${formatMoney(detalle.subtotal_original)}`,
                    ));
                }
                renderCancellationHistory(detalle, row);
                const operationKey = accountContext
                    ? cancellationDetailKey(accountContext.cuenta.id, detalle.id)
                    : "";
                const uncertainOperation = operationKey
                    ? uncertainCancellationRequests.get(operationKey)
                    : null;
                if (canRequestCancellation(accountContext && accountContext.cuenta)
                    && (
                        uncertainOperation
                        || detalle.puede_solicitar_cancelacion
                    )) {
                    const cancelButton = makeElement(
                        "button",
                        "button button-quiet cancellation-request-open",
                        uncertainOperation
                            ? "Reintentar solicitud"
                            : "Cancelar",
                    );
                    cancelButton.type = "button";
                    cancelButton.dataset.detailId = String(detalle.id);
                    cancelButton.dataset.productName = detalle.producto_nombre;
                    cancelButton.dataset.available = String(
                        detalle.cantidad_disponible_cancelacion,
                    );
                    cancelButton.dataset.retry = String(Boolean(uncertainOperation));
                    productInfo.append(cancelButton);
                }
                order.append(row);
            }
            container.append(order);
        }
    }
    document.getElementById("consumption-loading").hidden = true;
    const total = document.getElementById("account-total");
    total.textContent = `Total acumulado: ${formatMoney(consumption.total)}`;
    total.hidden = false;
    accountTotalCents = moneyToCents(consumption.total);
    updateAccountPayment();
    container.scrollTop = scrollTop;
    if (focusedDetailId) {
        const replacement = [...container.querySelectorAll(
            ".cancellation-request-open",
        )].find((button) => button.dataset.detailId === focusedDetailId);
        const focusedRow = [...container.querySelectorAll(
            ".consumption-item",
        )].find((row) => row.dataset.detailId === focusedDetailId);
        if (replacement) replacement.focus();
        else if (focusedRow) focusedRow.focus();
    }
}

function updateAccountHeader() {
    if (!accountContext) return;
    const { mesa, cuenta } = accountContext;
    document.getElementById("account-context").textContent = cuenta
        ? `${mesa.identificacion} · Cuenta #${cuenta.id}`
        : `${mesa.identificacion} · Sin cuenta abierta`;
    const responsible = cuenta
        ? cuenta.mozo_responsable_nombre || "Sin responsable"
        : "Se asignará al enviar el primer pedido";
    document.getElementById("account-responsible").textContent =
        `Responsable: ${responsible}`;
    const uncertain = uncertainOrderAccounts.has(mesa.id);
    const newOrderButton = document.getElementById("new-order-open");
    newOrderButton.hidden = !canPlaceOrder(cuenta) || uncertain;
    newOrderButton.disabled = false;
    if (uncertain) {
        setAccountMessage(
            "Un envío anterior para esta mesa no pudo confirmarse. "
                + "No vuelvas a enviarlo; consultá con el responsable antes de otra carga.",
        );
    } else {
        setAccountMessage("");
    }
}

async function loadAccountConsumption(
    generation = accountViewGeneration,
    failureMessage = "No se pudo consultar el consumo de la cuenta.",
) {
    if (!isCurrentAccountView(generation)) return false;
    const { cuenta } = accountContext;
    if (!cuenta) {
        showNoConsumption();
        return true;
    }
    if (!cuenta.mozo_responsable_id && currentUser.rol === "MOZO") {
        showUnassignedAccountMessage();
        return true;
    }

    const loading = document.getElementById("consumption-loading");
    document.getElementById("account-consumption").replaceChildren();
    document.getElementById("account-total").hidden = true;
    accountTotalCents = null;
    updateAccountPayment();
    setAccountMessage("");
    loading.hidden = false;
    try {
        const data = await fetchAccountConsumption(cuenta.id);
        if (!isCurrentAccountView(generation)) return false;
        reconcileUncertainCancellationRequests(cuenta.id, data);
        accountConsumptionStale = false;
        if (cuenta.estado === "INCIERTA") {
            cuenta.estado = "ABIERTA";
            updateAccountHeader();
        }
        renderAccountConsumption(data);
        updateAccountPayment();
        return true;
    } catch (error) {
        if (!isCurrentAccountView(generation)) return false;
        if (error instanceof StaleApiReadError) {
            accountConsumptionStale = true;
            document.getElementById("consumption-loading").hidden = true;
            updateAccountPayment();
            return false;
        }
        showAccountError(failureMessage
            ? `${failureMessage} ${error.message || ""}`.trim()
            : error.message || "No se pudo consultar el consumo de la cuenta.");
        return false;
    }
}

function openAccountForm(mesa, cuenta) {
    closeNotificationPanel();
    accountReturnFocus = document.activeElement;
    accountContext = { mesa, cuenta: cuenta || null };
    accountConsumptionStale = false;
    initializeAccountPaymentForm(cuenta);
    const generation = ++accountViewGeneration;
    document.querySelector(".topbar").inert = true;
    document.querySelector(".page-shell").inert = true;
    document.getElementById("account-overlay").hidden = false;
    document.getElementById("order-overlay").hidden = true;
    setActiveFormOverlay("account-overlay");
    updateAccountHeader();
    document.getElementById("account-consumption").replaceChildren();
    document.getElementById("account-total").hidden = true;
    document.getElementById("consumption-loading").hidden = false;
    setAccountMessage("");
    const firstAction = document.getElementById("new-order-open").hidden
        ? document.getElementById("account-close")
        : document.getElementById("new-order-open");
    firstAction.focus();
    loadAccountConsumption(generation);
}

function closeAccountForm() {
    if (
        document.getElementById("account-overlay").hidden
        || !document.getElementById("order-overlay").hidden
        || accountPaymentPending
    ) return;
    accountViewGeneration += 1;
    accountContext = null;
    accountConsumptionStale = false;
    accountTotalCents = null;
    document.getElementById("account-overlay").hidden = true;
    setActiveFormOverlay(null);
    document.querySelector(".topbar").inert = false;
    document.querySelector(".page-shell").inert = false;
    if (accountReturnFocus && accountReturnFocus.isConnected) {
        accountReturnFocus.focus();
    } else {
        document.querySelector("#zones .zone-table-button")?.focus();
    }
    accountReturnFocus = null;
}

function openCancellationForm(button) {
    if (
        !accountContext
        || !accountContext.cuenta
        || !canRequestCancellation(accountContext.cuenta)
        || document.getElementById("account-overlay").hidden
    ) return;
    closeNotificationPanel();
    const detailId = Number(button.dataset.detailId);
    const available = Number(button.dataset.available);
    const detailKey = cancellationDetailKey(accountContext.cuenta.id, detailId);
    const pendingOperation = uncertainCancellationRequests.get(detailKey) || null;
    const isRetry = button.dataset.retry === "true" && Boolean(pendingOperation);
    if (
        !Number.isSafeInteger(detailId)
        || detailId < 1
        || !Number.isSafeInteger(available)
        || (!isRetry && available < 1)
    ) return;

    let claveIdempotencia = isRetry
        ? pendingOperation.clave_idempotencia
        : null;
    if (!isRetry) {
        try {
            claveIdempotencia = generateIdempotencyKey();
        } catch (error) {
            setAccountMessage(
                error.message || "No se pudo generar una clave segura para la solicitud.",
                true,
            );
            return;
        }
    }

    cancellationReturnFocus = button;
    cancellationContext = {
        cuentaId: accountContext.cuenta.id,
        detailId,
        available,
        detailKey,
        claveIdempotencia,
        retryOperation: isRetry,
    };
    const generation = ++cancellationViewGeneration;
    cancellationPending = false;
    document.getElementById("account-overlay").hidden = true;
    document.getElementById("cancellation-overlay").hidden = false;
    setActiveFormOverlay("cancellation-overlay");
    document.getElementById("cancellation-product").textContent =
        `${button.dataset.productName} · Disponibles para solicitar: ${available}`;
    document.getElementById("cancellation-quantity").max = String(available);
    document.getElementById("cancellation-quantity").value = isRetry
        ? String(pendingOperation.cantidad)
        : "";
    document.getElementById("cancellation-quantity").disabled = isRetry;
    document.getElementById("cancellation-submit").disabled = false;
    document.getElementById("cancellation-submit").textContent =
        isRetry ? "Reintentar solicitud" : "Solicitar cancelación";
    document.getElementById("cancellation-message").hidden = true;
    document.getElementById("cancellation-message").textContent = "";
    document.getElementById("cancellation-quantity").focus();
    if (!isCurrentCancellationView(generation)) closeCancellationForm(false);
}

function closeCancellationForm(restoreFocus = true) {
    if (
        document.getElementById("cancellation-overlay").hidden
        || cancellationPending
    ) return;
    cancellationViewGeneration += 1;
    cancellationContext = null;
    document.getElementById("cancellation-overlay").hidden = true;
    document.getElementById("account-overlay").hidden = false;
    setActiveFormOverlay("account-overlay");
    if (
        restoreFocus
        && cancellationReturnFocus
        && cancellationReturnFocus.isConnected
    ) {
        cancellationReturnFocus.focus();
    } else {
        document.getElementById("account-close").focus();
    }
    cancellationReturnFocus = null;
    if (accountConsumptionStale && accountContext && accountContext.cuenta) {
        refreshAccountConsumption(accountContext.cuenta.id);
    }
}

async function submitCancellation(event) {
    event.preventDefault();
    if (!cancellationContext || cancellationPending) return;
    const quantity = document.getElementById("cancellation-quantity").value;
    const quantityInput = document.getElementById("cancellation-quantity");
    if (
        !cancellationContext.retryOperation
        && (
            !isValidQuantity(quantity)
            || Number(quantity) > cancellationContext.available
        )
    ) {
        showCancellationMessage(
            "Ingresá una cantidad disponible.",
            true,
        );
        return;
    }

    if (
        !cancellationContext.retryOperation
        && !cancellationContext.claveIdempotencia
    ) {
        try {
            cancellationContext.claveIdempotencia = generateIdempotencyKey();
        } catch (error) {
            showCancellationMessage(
                error.message || "No se pudo generar una clave segura para la solicitud.",
                true,
            );
            return;
        }
    }

    const context = { ...cancellationContext };
    const operation = context.retryOperation
        ? uncertainCancellationRequests.get(context.detailKey)
        : {
            clave_idempotencia: context.claveIdempotencia,
            cantidad: Number(quantity),
        };
    if (!operation) {
        showCancellationMessage(
            "No se encontró la solicitud original para reintentar. Cerrá esta ventana y actualizá la cuenta.",
            true,
        );
        return;
    }
    const previousOperation = uncertainCancellationRequests.get(context.detailKey);
    uncertainCancellationRequests.set(context.detailKey, operation);
    if (!persistUncertainCancellationRequests()) {
        if (previousOperation) {
            uncertainCancellationRequests.set(context.detailKey, previousOperation);
        } else {
            uncertainCancellationRequests.delete(context.detailKey);
        }
        showCancellationMessage(
            "No se pudo guardar la clave de idempotencia en esta sesión. "
                + "La solicitud no se envió.",
            true,
        );
        return;
    }
    const generation = cancellationViewGeneration;
    cancellationPending = true;
    document.getElementById("cancellation-submit").disabled = true;
    document.getElementById("cancellation-submit").textContent = "Enviando…";
    quantityInput.disabled = true;
    try {
        await fetchApi(
            API.cancelacionesCuenta(context.cuentaId, context.detailId),
            {
                method: "POST",
                body: JSON.stringify(operation),
            },
        );
        if (!isCurrentCancellationView(generation)) return;
        cancellationPending = false;
        uncertainCancellationRequests.delete(context.detailKey);
        persistUncertainCancellationRequests();
        closeCancellationForm(false);
        const accountGeneration = ++accountViewGeneration;
        document.getElementById("account-consumption").replaceChildren();
        document.getElementById("account-total").hidden = true;
        document.getElementById("consumption-loading").hidden = false;
        await loadAccountConsumption(
            accountGeneration,
            "La solicitud se registró, pero no se pudo actualizar el consumo.",
        );
        document.getElementById("account-close").focus();
    } catch (error) {
        if (!isCurrentCancellationView(generation)) return;
        cancellationPending = false;
        const confirmedRejection = Number.isInteger(error.status)
            && error.status >= 400
            && error.status < 500;
        if (confirmedRejection) accountConsumptionStale = true;
        if (confirmedRejection && error.status !== 409) {
            uncertainCancellationRequests.delete(context.detailKey);
            persistUncertainCancellationRequests();
            cancellationContext.retryOperation = false;
            try {
                cancellationContext.claveIdempotencia = generateIdempotencyKey();
            } catch (keyError) {
                cancellationContext.claveIdempotencia = null;
                document.getElementById("cancellation-submit").disabled = true;
                showCancellationMessage(
                    "La solicitud anterior fue rechazada. No se pudo generar una clave "
                        + "segura para una nueva solicitud; cerrá y volvé a abrir el formulario.",
                    true,
                );
                return;
            }
            quantityInput.disabled = false;
            document.getElementById("cancellation-submit").disabled = false;
            document.getElementById("cancellation-submit").textContent =
                "Solicitar cancelación";
        } else {
            cancellationContext.retryOperation = true;
            document.getElementById("cancellation-submit").disabled = false;
            document.getElementById("cancellation-submit").textContent =
                "Reintentar solicitud";
        }
        showCancellationMessage(
            confirmedRejection
                ? error.message || "No se pudo registrar la solicitud."
                : "No se pudo confirmar si la solicitud llegó al sector. "
                    + "No la reenvíes; cerrá esta ventana y actualizá el consumo.",
            true,
        );
    }
}

async function submitAccountPayment(event) {
    event.preventDefault();
    if (
        !accountContext
        || !accountContext.cuenta
        || !canChargeAccount(accountContext.cuenta)
        || accountPaymentPending
    ) return;

    const cuentaId = accountContext.cuenta.id;
    const savedOperation = uncertainAccountPayments.get(cuentaId);
    let operation = savedOperation;
    if (!operation) {
        if (accountTotalCents === null || accountConsumptionStale) {
            setAccountPaymentMessage(
                "Actualizá el consumo antes de cobrar la cuenta.",
                true,
            );
            return;
        }
        const importes = [];
        let totalIngresado = 0;
        for (const { medio, input } of accountPaymentValues()) {
            if (input.value.trim() === "") continue;
            const cents = moneyToCents(input.value);
            if (cents === null || cents <= 0) {
                setAccountPaymentMessage(
                    "Cada importe debe ser un monto positivo con hasta dos decimales.",
                    true,
                );
                return;
            }
            totalIngresado += cents;
            importes.push({
                medio,
                importe: centsToMoney(cents),
            });
        }
        if (
            (accountTotalCents === 0 && importes.length > 0)
            || (accountTotalCents > 0 && totalIngresado !== accountTotalCents)
        ) {
            setAccountPaymentMessage(
                "La suma de los medios debe coincidir exactamente con el total vigente.",
                true,
            );
            return;
        }
        try {
            operation = {
                cuenta_id: cuentaId,
                mesa_id: accountContext.mesa.id,
                clave_idempotencia: generateIdempotencyKey(),
                total_esperado: centsToMoney(accountTotalCents),
                importes,
            };
        } catch (error) {
            setAccountPaymentMessage(
                error.message || "No se pudo generar una clave segura para el cobro.",
                true,
            );
            return;
        }
    }

    const lines = operation.importes.length
        ? operation.importes.map(
            ({ medio, importe }) => `${medio}: ${formatMoney(importe)}`,
        ).join("\n")
        : "Sin pagos: el total es $0,00.";
    const verb = savedOperation ? "Reintentar el cobro" : "Registrar el cobro";
    if (!window.confirm(
        `${verb} por ${formatMoney(operation.total_esperado)} y cerrar la cuenta?\n\n${lines}`,
    )) return;

    if (!savedOperation) {
        uncertainAccountPayments.set(cuentaId, operation);
        if (!persistUncertainAccountPayments()) {
            uncertainAccountPayments.delete(cuentaId);
            setAccountPaymentMessage(
                "No se pudo guardar la clave del cobro en esta sesión. No se envió la operación.",
                true,
            );
            return;
        }
    }

    const contextAtStart = accountContext;
    const generation = accountViewGeneration;
    accountPaymentPending = true;
    setAccountPaymentMessage("");
    updateAccountPayment();
    let result;
    try {
        result = await fetchApi(API.cobrarCuenta(cuentaId), {
            method: "POST",
            body: JSON.stringify({
                clave_idempotencia: operation.clave_idempotencia,
                total_esperado: operation.total_esperado,
                importes: operation.importes,
            }),
        });
    } catch (error) {
        if (
            accountContext !== contextAtStart
            || accountViewGeneration !== generation
        ) return;
        accountPaymentPending = false;
        const rejected = Number.isInteger(error.status)
            && error.status >= 400
            && error.status < 500;
        if (rejected) {
            uncertainAccountPayments.delete(cuentaId);
            persistUncertainAccountPayments();
            if (error.status === 409) {
                accountConsumptionStale = true;
            }
        }
        updateAccountPayment();
        setAccountPaymentMessage(
            rejected
                ? error.message || "No se pudo cobrar y cerrar la cuenta."
                : "No se pudo confirmar el resultado del cobro. Reintentá la misma operación; no se duplicará.",
            true,
        );
        if (
            error.status === 409
            || accountContext.cuenta.estado === "INCIERTA"
        ) {
            await refreshAccountConsumption(cuentaId);
        }
        return;
    }

    if (
        !result
        || result.cuenta !== cuentaId
        || result.total_cobrado !== operation.total_esperado
    ) {
        accountPaymentPending = false;
        updateAccountPayment();
        setAccountPaymentMessage(
            "La respuesta del servidor no confirmó el cobro. Reintentá la misma operación; no se duplicará.",
            true,
        );
        return;
    }

    recentlyClosedAccountIds.add(cuentaId);
    uncertainAccountPayments.delete(cuentaId);
    const pendingStateCleared = persistUncertainAccountPayments();
    accountPaymentPending = false;
    if (accountContext === contextAtStart) {
        closeAccountForm();
    }
    if (!pendingStateCleared) {
        showMessage(
            "El cobro quedó confirmado, pero no se pudo limpiar su estado local. "
                + "No vuelvas a cobrar esta cuenta.",
            true,
        );
    }

    const refreshedTables = await loadTables();
    if (!refreshedTables) {
        showMessage(
            "El cobro quedó confirmado y la cuenta está cerrada, pero no se pudieron actualizar las mesas.",
            true,
        );
    }
}

function showCancellationMessage(text, isError = false) {
    const message = document.getElementById("cancellation-message");
    message.textContent = text;
    message.classList.toggle("message-error", isError);
    message.hidden = !text;
}

function restoreAccountFocus() {
    const preferred = document.getElementById("new-order-open");
    if (preferred && !preferred.hidden && !preferred.disabled) {
        preferred.focus();
        return;
    }
    document.getElementById("account-close").focus();
}

async function openOrderForm() {
    if (!accountContext || !canPlaceOrder(accountContext.cuenta)) return;
    closeNotificationPanel();
    orderReturnFocus = document.activeElement;
    const { mesa, cuenta } = accountContext;
    accountViewGeneration += 1;
    document.getElementById("account-overlay").hidden = true;
    setActiveFormOverlay("order-overlay");
    ++orderViewGeneration;
    orderContext = { mesa, cuenta };
    orderProducts = [];
    selectedProducts = new Map();
    orderPending = false;
    orderCatalogLoaded = false;
    const accountStatus = cuenta
        ? `Cuenta abierta · Responsable: ${
            cuenta.mozo_responsable_nombre || "Sin responsable"
        }`
        : "Sin cuenta abierta · Se abrirá al enviar el pedido";
    document.getElementById("order-context").textContent =
        `${mesa.identificacion} · ${accountStatus}`;
    document.getElementById("product-search").value = "";
    document.getElementById("order-overlay").hidden = false;
    document.getElementById("catalog-loading").hidden = false;
    document.getElementById("catalog-loading").textContent = canPlaceOrder(cuenta)
        ? "Cargando productos…"
        : "Barra no puede cargar productos en una cuenta sin responsable.";
    document.getElementById("product-catalog").replaceChildren();
    document.getElementById("order-summary").replaceChildren(
        makeElement("p", "summary-empty", "Todavía no agregaste productos."),
    );
    setOrderMessage("");
    if (uncertainOrderAccounts.has(mesa.id)) {
        setOrderMessage(
            "Un envío anterior para esta mesa no pudo confirmarse. "
                + "No vuelvas a enviarlo desde esta sesión.",
            false,
            true,
        );
    }
    updateOrderTotal();
    document.getElementById("product-search").focus();

    if (uncertainOrderAccounts.has(mesa.id)) {
        document.getElementById("catalog-loading").hidden = true;
        return;
    }
    const generation = orderViewGeneration;
    try {
        const products = await fetchApi(API.productos);
        if (!isCurrentOrderView(generation)) return;
        orderProducts = products;
        orderCatalogLoaded = true;
        document.getElementById("catalog-loading").hidden = true;
        renderProductCatalog();
        renderOrderSummary();
    } catch (error) {
        if (!isCurrentOrderView(generation)) return;
        document.getElementById("catalog-loading").hidden = true;
        setOrderMessage(
            error.message || "No se pudo cargar el catálogo de productos.",
            true,
        );
        updateOrderTotal();
    }
}

function closeOrderForm(refreshConsumption = true, restoreFocus = true) {
    if (orderPending) return;
    orderViewGeneration += 1;
    document.getElementById("order-overlay").hidden = true;
    setActiveFormOverlay("account-overlay");
    orderContext = null;
    selectedProducts = new Map();
    orderProducts = [];
    orderCatalogLoaded = false;
    document.getElementById("account-overlay").hidden = false;
    updateAccountHeader();
    if (
        restoreFocus
        && orderReturnFocus
        && orderReturnFocus.isConnected
        && !orderReturnFocus.hidden
    ) {
        orderReturnFocus.focus();
    } else if (restoreFocus) {
        restoreAccountFocus();
    }
    orderReturnFocus = null;
    if (refreshConsumption) {
        const generation = ++accountViewGeneration;
        if (accountConsumptionStale && accountContext && accountContext.cuenta) {
            refreshAccountConsumption(
                accountContext.cuenta.id,
            );
        } else {
            loadAccountConsumption(generation);
        }
    }
}

async function refreshAccountAfterOrder(mesa) {
    if (
        !accountContext
        || accountContext.mesa.id !== mesa.id
        || document.getElementById("account-overlay").hidden
    ) return;
    const generation = ++accountViewGeneration;
    document.getElementById("new-order-open").disabled = true;
    document.getElementById("account-close").focus();
    document.getElementById("account-consumption").replaceChildren();
    document.getElementById("account-total").hidden = true;
    document.getElementById("consumption-loading").hidden = false;
    const refreshed = await loadTables();
    if (!isCurrentAccountView(generation)) return;
    if (!refreshed) {
        showAccountError(
            "El pedido fue enviado, pero el consumo no pudo actualizarse. "
                + "Volvé a mesas, actualizá los datos y abrí la cuenta nuevamente.",
        );
        return;
    }
    const cuenta = refreshed.cuentas.find((item) => item.mesa === mesa.id) || null;
    if (!cuenta) {
        showAccountError(
            "El pedido fue enviado, pero no se encontró la cuenta abierta para actualizar el consumo. "
                + "Volvé a mesas y actualizá los datos.",
        );
        return;
    }
    accountContext.cuenta = cuenta;
    updateAccountHeader();
    document.getElementById("new-order-open").disabled = true;
    const updated = await loadAccountConsumption(
        generation,
        "El pedido fue enviado, pero no se pudo actualizar el consumo.",
    );
    if (isCurrentAccountView(generation)) {
        document.getElementById("new-order-open").disabled = false;
        if (updated) setAccountMessage("Pedido enviado correctamente.");
    }
}

async function submitOrder() {
    if (!orderContext || orderPending || !orderCatalogLoaded) return;
    if (uncertainOrderAccounts.has(orderContext.mesa.id)) return;
    if (selectedProducts.size === 0) {
        setOrderMessage("Agregá al menos un producto antes de enviar.", true);
        return;
    }
    for (const { quantity } of selectedProducts.values()) {
        if (!isValidQuantity(quantity)) {
            setOrderMessage("Las cantidades deben ser números enteros positivos.", true);
            return;
        }
    }

    setOrderPending(true);

    let token;
    try {
        token = await fetchCsrfToken();
    } catch (error) {
        setOrderPending(false);
        setOrderMessage(
            error.message || "No se pudo preparar el envío; el pedido no fue enviado.",
            true,
        );
        return;
    }

    const { mesa, cuenta } = orderContext;
    const endpoint = currentUser.rol === "BARRA"
        ? API.cargasBarra
        : API.pedidosPorMesa;
    const body = {
        mesa: mesa.id,
        detalles: [...selectedProducts.values()].map(({ product, quantity }) => ({
            producto: product.id,
            cantidad: Number(quantity),
        })),
    };
    if (currentUser.rol === "BARRA") body.cuenta = cuenta.id;
    setOrderMessage("");

    let response;
    try {
        response = await fetch(endpoint, {
            method: "POST",
            credentials: "same-origin",
            headers: {
                Accept: "application/json",
                "Content-Type": "application/json",
                "X-CSRFToken": token,
            },
            body: JSON.stringify(body),
        });
    } catch {
        markOrderUncertain(mesa.id);
        setOrderPending(false);
        setOrderMessage(
            "No se pudo confirmar si el pedido fue recibido. No lo reenvíes; "
                + "consultá con el responsable antes de intentar otra carga.",
            false,
            true,
        );
        return;
    }

    const data = await readJson(response);
    if (response.status >= 500) {
        markOrderUncertain(mesa.id);
        setOrderPending(false);
        setOrderMessage(
            "El servidor tuvo un error y no se pudo confirmar si el pedido fue recibido. "
                + "No lo reenvíes; consultá con el responsable antes de intentar otra carga.",
            false,
            true,
        );
        return;
    }
    if (!response.ok) {
        if (response.status === 401 || response.status === 403) {
            await handleAuthenticationFailure();
        }
        setOrderPending(false);
        setOrderMessage(
            formatApiError(data, "El servidor rechazó el pedido."),
            true,
        );
        return;
    }

    setOrderPending(false);
    closeOrderForm(false, false);
    document.getElementById("account-close").focus();
    await refreshAccountAfterOrder(mesa);
}

function applyFloorPlanZoom(scroll, plan) {
    if (!(window.innerWidth < 900)) {
        plan.style.zoom = "";
        plan.style.removeProperty("--floor-number-size");
        return;
    }
    const maxHeight = parseFloat(window.getComputedStyle(scroll).maxHeight) - 20;
    const pageTop = scroll.getBoundingClientRect().top + window.scrollY;
    const availableHeight = Math.min(maxHeight, Math.max(140, window.innerHeight - pageTop - 16));
    const fit = Math.min(1, (scroll.clientWidth - 2) / 1380, availableHeight / 1510);
    const zoom = floorPlanZoom === null ? fit : Math.max(fit, floorPlanZoom);
    plan.style.zoom = zoom;
    plan.style.setProperty("--floor-number-size", `${Math.min(52, 12 / zoom)}px`);
}

function resizeFloorPlan() {
    const scroll = document.querySelector("#zones .floor-plan-scroll");
    if (!scroll) return;
    const plan = scroll.querySelector(".floor-plan");
    applyFloorPlanZoom(scroll, plan);
    if (floorPlanZoom === null) {
        scroll.scrollLeft = 0;
        scroll.scrollTop = 0;
    }
}

function createFloorPlanControls(container) {
    const controls = makeElement("div", "floor-zoom-controls");
    const button = (text, label, name, onClick) => {
        const element = makeElement("button", "floor-zoom-button", text);
        element.type = "button";
        element.setAttribute("aria-label", label);
        element.setAttribute("data-floor-control", name);
        element.addEventListener("click", onClick);
        controls.append(element);
    };
    const zoomTo = (zoom, center) => {
        const scroll = container.querySelector(".floor-plan-scroll");
        const plan = scroll.querySelector(".floor-plan");
        const previousZoom = parseFloat(plan.style.zoom);
        const x = center ? center.x : (scroll.scrollLeft + scroll.clientWidth / 2) / previousZoom;
        const y = center ? center.y : (scroll.scrollTop + scroll.clientHeight / 2) / previousZoom;
        floorPlanZoom = zoom;
        applyFloorPlanZoom(scroll, plan);
        if (zoom === null) {
            scroll.scrollLeft = 0;
            scroll.scrollTop = 0;
        } else {
            const scale = parseFloat(plan.style.zoom);
            scroll.scrollLeft = x * scale - scroll.clientWidth / 2;
            scroll.scrollTop = y * scale - scroll.clientHeight / 2;
        }
    };
    button("−", "Reducir plano", "out", () => {
        zoomTo(floorPlanZoom === null || floorPlanZoom <= 0.6
            ? null : Math.max(0.6, floorPlanZoom / 1.35));
    });
    button("Ver todo", "Ver todo el plano", "fit", () => zoomTo(null));
    button("+", "Ampliar plano", "in", () => {
        zoomTo(floorPlanZoom === null ? 0.6 : Math.min(1, floorPlanZoom * 1.35));
    });
    const select = makeElement("select", "floor-zone-select");
    select.setAttribute("aria-label", "Acercar una zona del plano");
    select.setAttribute("data-floor-control", "zone");
    for (const [value, label] of [
        ["", "Ir a zona"], ["SALON", "Salón"], ["VEREDA_A", "Vereda Alem"],
        ["VEREDA_B", "Vereda San Martín"], ["CALLE_SAN_MARTIN", "Calle San Martín"],
    ]) {
        const option = makeElement("option", "", label);
        option.value = value;
        select.append(option);
    }
    const centers = {
        SALON: { x: 450, y: 800 }, VEREDA_A: { x: 650, y: 135 },
        VEREDA_B: { x: 1015, y: 900 }, CALLE_SAN_MARTIN: { x: 1260, y: 820 },
    };
    select.addEventListener("change", () => {
        if (centers[select.value]) zoomTo(0.6, centers[select.value]);
        select.value = "";
    });
    controls.append(select);
    return controls;
}

function renderTables(mesas, cuentas) {
    const container = document.getElementById("zones");
    const viewState = captureListView(container);
    const previousControls = container.querySelector(".floor-zoom-controls");
    const previousScroll = container.querySelector(".floor-plan-scroll");
    const scrollLeft = previousScroll ? previousScroll.scrollLeft : 0;
    const scrollTop = previousScroll ? previousScroll.scrollTop : 0;
    const scrollFocused = previousScroll && document.activeElement === previousScroll;
    if (mesas.length === 0) {
        container.replaceChildren();
        container.append(makeElement("p", "empty-zone", "Todavía no hay mesas configuradas."));
        document.getElementById("loading-message").hidden = true;
        restoreListView(container, viewState);
        return;
    }
    if (previousControls) {
        for (const child of [...container.children]) {
            if (child !== previousControls) child.remove();
        }
    } else {
        container.replaceChildren();
    }
    const accountsByTable = new Map(
        cuentas
            .filter((cuenta) => (
                !recentlyClosedAccountIds.has(cuenta.id)
                && !uncertainAccountPayments.has(cuenta.id)
            ))
            .map((cuenta) => [cuenta.mesa, cuenta]),
    );
    const scroll = makeElement("div", "floor-plan-scroll");
    scroll.tabIndex = 0;
    scroll.setAttribute("role", "region");
    scroll.setAttribute("aria-label", "Plano general de mesas");
    const plan = makeElement("div", "floor-plan");
    const sidewalk = makeElement("div", "floor-sidewalk");
    sidewalk.setAttribute("aria-hidden", "true");
    plan.append(sidewalk);
    for (const [zone, label] of ZONES) {
        const area = makeElement(
            "div", `floor-zone floor-zone-${zone.toLowerCase().replaceAll("_", "-")}`,
        );
        const count = mesas.filter((mesa) => mesa.zona === zone).length;
        area.append(makeElement("h2", "floor-zone-label", label));
        area.append(makeElement("span", "floor-zone-count", `${count} ${count === 1 ? "mesa" : "mesas"}`));
        plan.append(area);
    }
    for (const [label, x, y, extraClass] of PLAN_REFERENCES) {
        const reference = makeElement(
            "span", extraClass ? `floor-reference ${extraClass}` : "floor-reference", label,
        );
        reference.style.left = `${x}px`;
        reference.style.top = `${y}px`;
        plan.append(reference);
    }
    const unplaced = makeElement("div", "zone-table-unplaced");
    for (const mesa of mesas) {
        const button = renderTableButton(mesa, accountsByTable.get(mesa.id));
        const position = TABLE_LAYOUT[mesa.zona] && TABLE_LAYOUT[mesa.zona][mesa.numero];
        if (position) {
            button.className += " floor-table";
            button.style.left = `${position.x}px`;
            button.style.top = `${position.y}px`;
            plan.append(button);
        } else {
            unplaced.append(button);
        }
    }
    scroll.append(plan);
    if (!previousControls) container.append(createFloorPlanControls(container));
    container.append(scroll);
    document.getElementById("loading-message").hidden = true;
    applyFloorPlanZoom(scroll, plan);
    scroll.scrollLeft = scrollLeft;
    scroll.scrollTop = scrollTop;
    if (unplaced.childElementCount) {
        container.append(makeElement("p", "", "Mesas sin posición configurada"));
        container.append(unplaced);
    }
    restoreListView(container, viewState);
    if (scrollFocused) scroll.focus({ preventScroll: true });
}

async function loadTables(silent = false) {
    const loading = document.getElementById("loading-message");
    if (!silent) {
        loading.hidden = false;
        loading.textContent = "Cargando mesas y cuentas…";
        showMessage("");
    }
    try {
        const [mesas, cuentas] = await Promise.all([
            fetchApi(API.mesas),
            fetchApi(API.cuentas),
        ]);
        renderTables(mesas, cuentas);
        return { mesas, cuentas };
    } catch (error) {
        if (silent || error instanceof StaleApiReadError) {
            loading.hidden = true;
        }
        if (!silent && !(error instanceof StaleApiReadError)) {
            loading.textContent = "No se pudieron cargar los datos.";
            showMessage(
                error.message || "No se pudieron cargar mesas y cuentas.",
                true,
            );
        }
        return null;
    }
}

function setBarRetirementMessage(text, isError = false, autoHideMs = 0) {
    if (barRetirementMessageTimer !== null) {
        window.clearTimeout(barRetirementMessageTimer);
        barRetirementMessageTimer = null;
    }
    const message = document.getElementById("bar-retirements-message");
    message.textContent = text;
    message.classList.toggle("message-error", isError);
    message.hidden = !text;
    if (text && !isError && autoHideMs > 0) {
        barRetirementMessageTimer = window.setTimeout(() => {
            barRetirementMessageTimer = null;
            setBarRetirementMessage("");
        }, autoHideMs);
    }
}

function setBarPreparationMessage(text, isError = false) {
    if (barPreparationMessageTimer !== null) {
        window.clearTimeout(barPreparationMessageTimer);
        barPreparationMessageTimer = null;
    }

    const message = document.getElementById("bar-preparations-message");
    message.textContent = text;
    message.classList.toggle("message-error", isError);
    message.hidden = !text;

    if (text && !isError) {
        barPreparationMessageTimer = window.setTimeout(() => {
            barPreparationMessageTimer = null;
            setBarPreparationMessage("");
        }, 10000);
    }
}

function renderBarPreparations(preparations) {
    const container = document.getElementById("bar-preparations-list");
    const viewState = captureListView(container);
    const pendingPreparations = preparations.filter(
        (preparation) => preparation.estado !== "LISTO",
    );
    container.replaceChildren();
    if (!pendingPreparations.length) {
        container.append(makeElement(
            "p",
            "summary-empty",
            "No hay productos de Barra pendientes de preparación.",
        ));
        restoreListView(container, viewState);
        return;
    }

    const zoneLabels = {
        SALON: "Salón",
        VEREDA_A: "Vereda A",
        VEREDA_B: "Vereda B",
    };
    const stateLabels = {
        PENDIENTE: "Pendiente",
        EN_PREPARACION: "En preparación",
        LISTO: "Listo",
    };
    for (const preparation of pendingPreparations) {
        const card = makeElement("article", "cancellation-card");
        card.dataset.preparationId = String(preparation.id);
        const header = makeElement("header", "cancellation-card-header");
        header.append(makeElement("h3", "", `Pedido #${preparation.pedido}`));
        header.append(makeElement(
            "span",
            "cancellation-status bar-preparation-status",
            stateLabels[preparation.estado] || preparation.estado,
        ));
        card.append(header);
        card.append(makeElement(
            "p",
            "",
            `${preparation.mesa === null ? "DELIVERY" : "SALÓN"} · ${
                preparation.identificacion
                || `${zoneLabels[preparation.zona] || preparation.zona} · Mesa ${preparation.mesa}`
            }`,
        ));
        card.append(makeElement("h4", "", "Productos de Barra"));
        const products = makeElement("ul", "bar-retirement-products");
        for (const detail of preparation.detalles || []) {
            products.append(makeElement(
                "li",
                "",
                `${detail.producto_nombre} · ${detail.cantidad} unidad(es)`,
            ));
        }
        card.append(products);

        if (preparation.estado !== "LISTO") {
            const button = makeElement(
                "button",
                "button button-primary",
                "Pedido listo",
            );
            button.type = "button";
            button.dataset.preparationId = String(preparation.id);
            button.disabled = transitioningBarPreparations.has(preparation.id);
            card.append(button);
        }
        container.append(card);
    }
    restoreListView(container, viewState);
}

async function loadBarPreparations(successMessage = "", silent = false) {
    const loading = document.getElementById("bar-preparations-loading");
    if (!silent) {
        loading.hidden = false;
        setBarPreparationMessage("");
    }
    try {
        const preparations = await fetchApi(API.preparaciones);
        renderBarPreparations(preparations);
        loading.hidden = true;
        if (successMessage) setBarPreparationMessage(successMessage);
        return true;
    } catch (error) {
        loading.hidden = true;
        if (!silent && !(error instanceof StaleApiReadError)) {
            setBarPreparationMessage(
                error.message || "No se pudieron consultar las preparaciones de Barra.",
                true,
            );
        }
        return false;
    }
}

async function transitionBarPreparation(button) {
    const preparationId = Number(button.dataset.preparationId);
    if (
        !Number.isSafeInteger(preparationId)
        || preparationId < 1
        || button.disabled
        || transitioningBarPreparations.has(preparationId)
    ) return;

    transitioningBarPreparations.add(preparationId);
    button.disabled = true;
    try {
        await fetchApi(API.estadoPreparacion(preparationId), {
            method: "PATCH",
            body: JSON.stringify({ estado: "LISTO" }),
        });
        transitioningBarPreparations.delete(preparationId);
        const [preparationsUpdated, retirementsUpdated] = await Promise.all([
            loadBarPreparations("Estado de preparación actualizado."),
            loadBarRetirements(),
        ]);
        if (!preparationsUpdated || !retirementsUpdated) {
            if (!preparationsUpdated && button.isConnected) {
                button.disabled = false;
            }
            showMessage(
                "Pedido marcado listo, pero no se pudo actualizar toda la pantalla. "
                    + "Actualizá los datos para consultar el estado actual.",
                true,
            );
        }
    } catch (error) {
        transitioningBarPreparations.delete(preparationId);
        if (button.isConnected) button.disabled = false;
        setBarPreparationMessage(
            error.message || "No se pudo actualizar la preparación.",
            true,
        );
    }
}

function renderBarRetirements(requests) {
    const container = document.getElementById("bar-retirements-list");
    const viewState = captureListView(container);
    container.replaceChildren();
    if (!requests.length) {
        container.append(makeElement(
            "p",
            "summary-empty",
            "No hay pedidos pendientes de Cocina.",
        ));
        restoreListView(container, viewState);
        return;
    }

    const sectorLabels = { PIZZA: "Pizza", PLATOS: "Platos" };
    for (const request of requests) {
        const card = makeElement("article", "cancellation-card");
        card.dataset.orderId = String(request.pedido);
        const header = makeElement("header", "cancellation-card-header");
        header.append(makeElement("h3", "", `Pedido #${request.pedido}`));
        card.append(header);
        card.append(makeElement("p", "", `${request.mesa === null ? "DELIVERY" : "SALÓN"} · ${request.identificacion}`));
        if (request.mesa !== null) card.append(makeElement("p", "", `Mozo: ${request.mozo_nombre}`));
        card.append(makeElement("p", "", "Pendiente de recepción"));
        card.append(makeElement("h4", "", "Productos de Cocina"));
        const products = makeElement("ul", "bar-retirement-products");
        for (const product of request.productos_cocina || []) {
            products.append(makeElement(
                "li",
                "",
                `${product.producto_nombre} · ${product.cantidad} unidad(es) · ${
                    sectorLabels[product.sector] || product.sector
                }`,
            ));
        }
        card.append(products);

        const button = makeElement(
            "button",
            "button button-primary",
            "Confirmar recepción y revisión",
        );
        button.type = "button";
        button.dataset.orderId = String(request.pedido);
        button.disabled = confirmingBarRetirements.has(request.pedido);
        card.append(button);
        container.append(card);
    }
    restoreListView(container, viewState);
}

async function loadBarRetirements(
    successMessage = "",
    silent = false,
    successMessageLifetimeMs = 0,
) {
    const loading = document.getElementById("bar-retirements-loading");
    if (!silent) {
        loading.hidden = false;
        setBarRetirementMessage("");
    }
    try {
        const requests = await fetchApi(API.retirosBarra);
        renderBarRetirements(requests);
        loading.hidden = true;
        if (successMessage) {
            setBarRetirementMessage(
                successMessage,
                false,
                successMessageLifetimeMs,
            );
        }
        return true;
    } catch (error) {
        loading.hidden = true;
        if (!silent && !(error instanceof StaleApiReadError)) {
            setBarRetirementMessage(
                error.message || "No se pudieron consultar los retiros pendientes.",
                true,
            );
        }
        return false;
    }
}

async function confirmBarRetirement(button) {
    const pedidoId = Number(button.dataset.orderId);
    if (
        !Number.isSafeInteger(pedidoId)
        || pedidoId < 1
        || button.disabled
        || confirmingBarRetirements.has(pedidoId)
    ) return;

    confirmingBarRetirements.add(pedidoId);
    button.disabled = true;
    try {
        await fetchApi(API.confirmarRetiroBarra(pedidoId), { method: "POST" });
        const [retirementsUpdated, preparationsUpdated] = await Promise.all([
            loadBarRetirements(
                "Recepción de Cocina confirmada.",
                false,
                10000,
            ),
            loadBarPreparations(),
        ]);
        if (!retirementsUpdated || !preparationsUpdated) {
            setBarRetirementMessage(
                "Cocina confirmada, pero no se pudo actualizar toda la pantalla. "
                    + "Actualizá los datos para consultar el estado.",
                true,
            );
            if (!retirementsUpdated && button.isConnected) {
                button.disabled = false;
            }
        }
    } catch (error) {
        setBarRetirementMessage(
            error.message || "No se pudo confirmar el retiro.",
            true,
        );
        if (button.isConnected) button.disabled = false;
    } finally {
        confirmingBarRetirements.delete(pedidoId);
    }
}

function isCurrentCancellationList(generation) {
    return cancellationsViewGeneration === generation
        && document.body.dataset.page === "cancelaciones";
}

function renderCancellationRequests(requests) {
    const container = document.getElementById("cancellation-list");
    const viewState = captureListView(container);
    container.replaceChildren();
    if (!requests.length) {
        container.append(makeElement(
            "p",
            "summary-empty",
            "No hay solicitudes pendientes.",
        ));
        restoreListView(container, viewState);
        return;
    }

    for (const request of requests) {
        const card = makeElement("article", "cancellation-card");
        card.dataset.requestId = String(request.id);
        const header = makeElement("header", "cancellation-card-header");
        header.append(makeElement("h2", "", request.producto_nombre));
        header.append(makeElement(
            "span",
            "cancellation-status cancellation-pendiente",
            cancellationStatusLabel(request.estado),
        ));
        card.append(header);
        card.append(makeElement(
            "p",
            "",
            `${request.zona} · Mesa ${request.mesa_numero}`,
        ));
        const requestedAt = new Date(request.fecha_solicitud);
        const requestedAtLabel = Number.isNaN(requestedAt.getTime())
            ? "Fecha no disponible"
            : new Intl.DateTimeFormat("es-AR", {
                dateStyle: "short",
                timeStyle: "short",
            }).format(requestedAt);
        card.append(makeElement("p", "", `Solicitada: ${requestedAtLabel}`));
        card.append(makeElement(
            "p",
            "",
            `${request.cantidad} unidad(es) · Solicita ${request.solicitante_nombre}`,
        ));
        if (request.motivo) {
            card.append(makeElement("p", "", `Motivo: ${request.motivo}`));
        }
        if (canReviewCancellationRequests()) {
            const actions = makeElement("div", "cancellation-review-actions");
            const button = makeElement("button", "button button-primary", "Aceptar");
            button.type = "button";
            button.dataset.requestId = String(request.id);
            button.dataset.accountId = String(request.cuenta_id);
            button.dataset.state = "ACEPTADA";
            button.disabled = (
                uncertainCancellationResolutions.has(request.id)
                || resolvingCancellationRequests.has(request.id)
            );
            actions.append(button);
            card.append(actions);
        }
        container.append(card);
    }
    restoreListView(container, viewState);
}

async function loadCancellationRequests(successMessage = "", silent = false) {
    const generation = ++cancellationsViewGeneration;
    const loading = document.getElementById("cancellations-loading");
    if (!silent) {
        loading.hidden = false;
        loading.textContent = "Cargando solicitudes…";
        showMessage("");
    }
    try {
        const requests = await fetchApi(API.cancelacionesPendientes);
        if (!isCurrentCancellationList(generation)) return;
        for (const request of requests) {
            cancellationNotificationStates.set(Number(request.id), {
                estado: request.estado,
                cuenta_id: request.cuenta_id,
            });
        }
        renderCancellationRequests(requests);
        loading.hidden = true;
        if (successMessage) showMessage(successMessage);
        return true;
    } catch (error) {
        if (!isCurrentCancellationList(generation)) return;
        loading.hidden = true;
        if (!silent && !(error instanceof StaleApiReadError)) {
            showMessage(
                successMessage
                    ? `${successMessage} La lista no se pudo actualizar. ${
                        error.message || ""
                    }`.trim()
                    : error.message || "No se pudieron consultar las solicitudes.",
                true,
            );
        }
        return false;
    }
}

async function resolveCancellation(button) {
    const requestId = Number(button.dataset.requestId);
    const state = button.dataset.state;
    if (
        !canReviewCancellationRequests()
        || !Number.isSafeInteger(requestId)
        || requestId < 1
        || state !== "ACEPTADA"
        || button.disabled
        || resolvingCancellationRequests.has(requestId)
        || uncertainCancellationResolutions.has(requestId)
    ) return;
    const card = button.closest(".cancellation-card, .notification-item");
    const actions = card.querySelectorAll("button");
    const notification = cancellationNotificationStates.get(requestId);
    const buttonAccountId = Number(button.dataset.accountId);
    const accountId = Number.isSafeInteger(buttonAccountId)
        ? buttonAccountId
        : notification
            ? Number(notification.cuenta_id)
            : null;
    resolvingCancellationRequests.add(requestId);
    actions.forEach((action) => {
        action.disabled = true;
    });
    let postFailed = false;
    let postError;
    try {
        await fetchApi(API.resolverCancelacion(requestId), {
            method: "POST",
            body: JSON.stringify({ estado: "ACEPTADA" }),
        });
    } catch (error) {
        postFailed = true;
        postError = error;
    }

    resolvingCancellationRequests.delete(requestId);
    if (postFailed) {
        uncertainCancellationResolutions.add(requestId);
        const refreshedOperationalData = await refreshOperationalData(
            true,
            accountId,
        );
        const stateVerified = (
            refreshedOperationalData
            && !uncertainCancellationResolutions.has(requestId)
        );
        if (document.body.dataset.page === "cancelaciones") {
            await loadCancellationRequests();
        }
        showNotificationError(
            stateVerified && refreshedOperationalData
                ? "No se pudo confirmar la aceptación. Se verificó el estado de la solicitud. "
                    + (postError.message || "")
                : notificationsFetched
                    ? "No se pudo verificar el estado de la solicitud; la aceptación permanece bloqueada. "
                        + (postError.message || "")
                    : "No se pudo confirmar la aceptación ni consultar su estado; "
                        + "la acción permanece bloqueada. "
                        + (postError.message || ""),
        );
        return;
    }

    const isCancellationPage = document.body.dataset.page === "cancelaciones";
    const operationalDataUpdated = await refreshOperationalData(
        true,
        accountId,
        isCancellationPage ? "Solicitud aceptada." : "",
    );
    if (!operationalDataUpdated) {
        showNotificationError(
            "Solicitud aceptada, pero no se pudo actualizar toda la información. "
                + "Actualizá la vista para consultar el estado actual.",
        );
    }
}

function canReviewCancellationRequests() {
    return Boolean(
        currentUser
        && currentUser.rol === "BARRA",
    );
}

function setNotificationError(text) {
    const element = document.getElementById("notification-error");
    if (!element) return;
    element.textContent = text;
    element.hidden = !text;
    const syncError = document.getElementById("notification-sync-error");
    if (syncError) {
        syncError.textContent = text ? "No se pudo actualizar" : "";
        syncError.hidden = !text;
    }
}

function showNotificationError(text) {
    const element = document.getElementById("notification-error");
    if (!element) return;
    element.textContent = text;
    element.hidden = false;
    const syncError = document.getElementById("notification-sync-error");
    if (syncError) {
        syncError.textContent = "No se pudo actualizar";
        syncError.hidden = false;
    }
}

function notificationDateLabel(value) {
    const date = new Date(value);
    return Number.isNaN(date.getTime())
        ? "Fecha no disponible"
        : new Intl.DateTimeFormat("es-AR", {
            dateStyle: "short",
            timeStyle: "short",
        }).format(date);
}

function notificationStatusText(request) {
    const statusLabel = cancellationStatusLabel(request.estado);
    if (request.estado === "PENDIENTE") {
        return currentUser.rol === "MOZO"
            ? "Pendiente de aprobación"
            : statusLabel;
    }
    return request.resuelto_por_nombre
        ? `${statusLabel} · ${request.resuelto_por_nombre}`
        : statusLabel;
}

function renderCancellationNotifications(requests, retirementNotices = []) {
    const list = document.getElementById("notification-list");
    const count = document.getElementById("notification-count");
    const viewState = captureListView(list);
    list.replaceChildren();
    if (!requests.length && !retirementNotices.length) {
        list.append(makeElement(
            "p",
            "notification-empty",
            "No hay notificaciones.",
        ));
    }

    const countValue = (
        retirementNotices.filter((notice) => !notice.leido).length
        + requests.filter((request) => !request.leido).length
    );
    count.textContent = String(countValue);
    count.hidden = countValue === 0;

    const notifications = [
        ...requests.map((request) => ({
            tipo: "cancelacion",
            fecha: request.fecha_solicitud,
            request,
        })),
        ...retirementNotices.map((notice) => ({
            tipo: "retiro",
            fecha: notice.fecha_creacion,
            notice,
        })),
    ].sort((left, right) => new Date(right.fecha) - new Date(left.fecha));

    for (const notification of notifications) {
        if (notification.tipo === "retiro") {
            const { notice } = notification;
            const item = makeElement(
                "article",
                `notification-item${notice.leido ? "" : " notification-item-not-read"}`,
            );
            item.dataset.noticeId = String(notice.id);
            item.append(makeElement(
                "p",
                "",
                notice.mensaje,
            ));
            item.append(makeElement(
                "span",
                "notification-status",
                notice.origen === "BARRA"
                    ? "Barra"
                    : notice.origen === "COCINA"
                        ? "Cocina"
                        : "Origen no identificado",
            ));
            item.append(makeElement(
                "span",
                "notification-status",
                notice.leido ? "Leída" : "Nueva",
            ));
            if (!notice.leido) {
                const button = makeElement(
                    "button",
                    "button button-secondary",
                    "Marcar leída",
                );
                button.type = "button";
                button.dataset.noticeId = String(notice.id);
                button.disabled = readingRetirementNotices.has(notice.id);
                item.append(button);
            }
            list.append(item);
            continue;
        }

        const { request } = notification;
        const item = makeElement(
            "article",
            `notification-item${request.leido ? "" : " notification-item-not-read"}`,
        );
        item.dataset.requestId = String(request.id);
        item.append(makeElement("strong", "", "Solicitud de cancelación"));
        const heading = makeElement("div", "notification-item-heading");
        heading.append(makeElement("strong", "", request.producto_nombre));
        heading.append(makeElement(
            "span",
            `notification-status notification-status-${request.estado.toLowerCase()}`,
            notificationStatusText(request),
        ));
        item.append(heading);
        item.append(makeElement(
            "span",
            "notification-status",
            request.leido ? "Leída" : "Nueva",
        ));
        item.append(makeElement(
            "p",
            "",
            `${request.cantidad} unidad(es) · Zona ${request.zona} · Mesa ${request.mesa_numero}`,
        ));
        item.append(makeElement(
            "p",
            "",
            `Mozo: ${request.solicitante_nombre} · ${notificationDateLabel(request.fecha_solicitud)}`,
        ));
        if (request.motivo) {
            item.append(makeElement("p", "", `Motivo: ${request.motivo}`));
        }
        if (
            canReviewCancellationRequests()
            && request.estado === "PENDIENTE"
        ) {
            const button = makeElement("button", "button button-primary", "Aceptar");
            button.type = "button";
            button.dataset.requestId = String(request.id);
            button.dataset.accountId = String(request.cuenta_id);
            button.dataset.state = "ACEPTADA";
            button.disabled = (
                uncertainCancellationResolutions.has(request.id)
                || resolvingCancellationRequests.has(request.id)
            );
            item.append(button);
        }
        list.append(item);
    }

    restoreListView(list, viewState);
}

async function refreshCancellationNotifications(
    force = false,
    forceAccountId = null,
    markAsRead = false,
    silent = false,
) {
    if (
        document.visibilityState !== "visible"
        || !currentUser
        || !["MOZO", "BARRA"].includes(currentUser.rol)
    ) return false;
    if (notificationRefreshPending) {
        const currentRefresh = notificationRefreshPromise;
        if (currentRefresh) await currentRefresh;
        if (force) {
            return refreshCancellationNotifications(
                true,
                forceAccountId,
                markAsRead,
                silent,
            );
        }
        return true;
    }

    notificationRefreshPending = true;
    notificationRefreshPromise = (async () => {
        try {
            let requests = await fetchApi(API.notificacionesCancelacion);
            let retirementNotices = currentUser.rol === "MOZO"
                ? await fetchApi(API.avisosRetiro)
                : [];
            if (
                markAsRead
                && requests.some((request) => !request.leido)
            ) {
                await fetchApi(API.marcarCancelacionesLeidas, {
                    method: "POST",
                });
                requests = await fetchApi(API.notificacionesCancelacion);
            }
            const changedAccountIds = new Set();
            for (const request of requests) {
                const requestId = Number(request.id);
                const previous = cancellationNotificationStates.get(requestId);
                if (
                    previous
                    && previous.estado !== request.estado
                    && Number.isSafeInteger(Number(request.cuenta_id))
                ) {
                    changedAccountIds.add(Number(request.cuenta_id));
                }
                cancellationNotificationStates.set(requestId, {
                    estado: request.estado,
                    cuenta_id: request.cuenta_id,
                });
            }
            if (Number.isSafeInteger(forceAccountId) && forceAccountId > 0) {
                changedAccountIds.add(forceAccountId);
            }
            const unverifiedRequestIds = [];
            for (const requestId of uncertainCancellationResolutions) {
                const request = requests.find(
                    (candidate) => Number(candidate.id) === requestId,
                );
                if (
                    request
                    && ["PENDIENTE", "ACEPTADA", "RECHAZADA"].includes(
                        request.estado,
                    )
                ) {
                    uncertainCancellationResolutions.delete(requestId);
                } else {
                    unverifiedRequestIds.push(requestId);
                }
            }
            renderCancellationNotifications(requests, retirementNotices);
            if (unverifiedRequestIds.length) {
                showNotificationError(
                    "No se pudo verificar el estado de una o más solicitudes; "
                        + "sus aceptaciones permanecen bloqueadas.",
                );
            } else {
                setNotificationError("");
            }
            for (const cuentaId of changedAccountIds) {
                await refreshAccountConsumption(cuentaId);
            }
            return true;
        } catch (error) {
            if (Number.isSafeInteger(forceAccountId) && forceAccountId > 0) {
                await refreshAccountConsumption(forceAccountId);
            }
            if (!silent) {
                showNotificationError(
                    `No se pudieron actualizar las notificaciones. ${
                        error.message || ""
                    }`.trim(),
                );
            }
            return false;
        } finally {
            notificationRefreshPending = false;
            notificationRefreshPromise = null;
        }
    })();
    return notificationRefreshPromise;
}

async function markRetirementNoticeRead(button) {
    const noticeId = Number(button.dataset.noticeId);
    if (
        !Number.isSafeInteger(noticeId)
        || noticeId < 1
        || button.disabled
        || readingRetirementNotices.has(noticeId)
    ) return;

    readingRetirementNotices.add(noticeId);
    button.disabled = true;
    try {
        await fetchApi(API.marcarAvisoRetiroLeido(noticeId), {
            method: "POST",
        });
        const updated = await refreshCancellationNotifications(true);
        if (!updated) {
            showNotificationError(
                "Aviso marcado como leído, pero no se pudo actualizar el panel.",
            );
        }
    } catch (error) {
        showNotificationError(
            `No se pudo marcar el aviso como leído. ${error.message || ""}`.trim(),
        );
        if (button.isConnected) button.disabled = false;
    } finally {
        readingRetirementNotices.delete(noticeId);
    }
}

function refreshOperationalData(immediate = false, forceAccountId = null, successMessage = "") {
    if (
        document.visibilityState !== "visible"
        || !currentUser
    ) return Promise.resolve(false);

    if (operationalRefreshPromise) {
        if (immediate) operationalRefreshAgain = true;
        return operationalRefreshPromise;
    }

    const request = (async () => {
        let allUpdated = true;
        try {
            do {
                operationalRefreshAgain = false;
                const tasks = [];
                const page = document.body.dataset.page;
                if (page === "mesas") {
                    if (document.getElementById("zones")) {
                        tasks.push(loadTables(true));
                    }
                    if (document.getElementById("shift-panel")) {
                        tasks.push(loadShiftStatus(true));
                    }
                    if (currentUser.rol === "BARRA") {
                        if (document.getElementById("bar-preparations")) {
                            tasks.push(loadBarPreparations("", true));
                            tasks.push(loadBarRetirements("", true));
                        }
                        if (typeof loadDeliveryAccounts === "function"
                            && document.getElementById("delivery-panel")) {
                            tasks.push(loadDeliveryAccounts());
                        }
                    }
                    const accountOverlay = document.getElementById(
                        "account-overlay",
                    );
                    if (
                        accountOverlay
                        && !accountOverlay.hidden
                        && document.getElementById("order-overlay").hidden
                        && document.getElementById("cancellation-overlay").hidden
                        && accountContext
                        && accountContext.cuenta
                        && canViewCurrentAccountConsumption(accountContext.cuenta)
                    ) {
                        tasks.push(
                            refreshAccountConsumption(
                                accountContext.cuenta.id,
                            ),
                        );
                    }
                } else if (
                    page === "cancelaciones"
                    && currentUser.rol === "BARRA"
                ) {
                    tasks.push(loadCancellationRequests(successMessage, true));
                }
                if (["MOZO", "BARRA"].includes(currentUser.rol)) {
                    tasks.push(
                        refreshCancellationNotifications(
                            false,
                            forceAccountId,
                            false,
                            true,
                        ),
                    );
                }
                const results = await Promise.all(tasks);
                allUpdated = results.every((result) => (
                    result !== false && result !== null
                ));
                successMessage = "";
                forceAccountId = null;
            } while (
                operationalRefreshAgain
                && document.visibilityState === "visible"
            );
            return allUpdated;
        } finally {
            if (operationalRefreshPromise === request) {
                operationalRefreshPromise = null;
            }
        }
    })();
    operationalRefreshPromise = request;
    return request;
}

function startOperationalRefresh() {
    if (operationalRefreshTimer !== null) return;
    operationalRefreshTimer = window.setInterval(
        () => {
            updateTableWaitTimes();
            refreshOperationalData();
        },
        5000,
    );
    document.addEventListener("visibilitychange", () => {
        if (document.visibilityState === "visible") {
            refreshOperationalData(true);
        }
    });
}

function initializeCancellationNotifications() {
    const bell = document.getElementById("notification-toggle");
    if (!bell) return;
    if (!["MOZO", "BARRA"].includes(currentUser.rol)) {
        bell.closest(".notification-bell").hidden = true;
        return;
    }
    const panel = document.getElementById("notification-panel");
    bell.addEventListener("click", () => {
        const expanded = bell.getAttribute("aria-expanded") === "true";
        if (expanded) {
            closeNotificationPanel();
            return;
        }
        panel.inert = false;
        panel.hidden = false;
        bell.setAttribute("aria-expanded", "true");
        refreshCancellationNotifications(true, null, true);
    });
    panel.addEventListener("click", (event) => {
        const button = event.target.closest("button[data-request-id]");
        if (button) resolveCancellation(button);
        const noticeButton = event.target.closest("button[data-notice-id]");
        if (noticeButton) markRetirementNoticeRead(noticeButton);
    });
    document.addEventListener("click", (event) => {
        if (panel.hidden) return;
        const target = event.target;
        if (
            !(target instanceof Node)
            || panel.contains(target)
            || bell.contains(target)
        ) return;
        closeNotificationPanel();
    });
    document.addEventListener("keydown", (event) => {
        if (event.key === "Escape" && !panel.hidden) {
            closeNotificationPanel();
        }
    });
    refreshCancellationNotifications();
}

function closeNotificationPanel() {
    const bell = document.getElementById("notification-toggle");
    const panel = document.getElementById("notification-panel");
    if (!bell || !panel) return;
    if (panel.contains(document.activeElement) && !bell.closest("[inert]")) {
        bell.focus();
    }
    panel.hidden = true;
    panel.inert = true;
    bell.setAttribute("aria-expanded", "false");
}

function formatRestaurantDateTime(value) {
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return "Fecha no disponible";
    const options = { dateStyle: "short", timeStyle: "short" };
    try {
        return new Intl.DateTimeFormat("es-AR", {
            ...options,
            timeZone: RESTAURANT_TIME_ZONE,
        }).format(date);
    } catch {
        // Sin soporte de zonas IANA: Argentina usa UTC-3 fijo, sin horario de verano.
        return new Intl.DateTimeFormat("es-AR", {
            ...options,
            timeZone: "UTC",
        }).format(new Date(date.getTime() - 3 * 60 * 60 * 1000));
    }
}

function setPanelMessageTimer(message, temporary) {
    const previous = panelMessageTimers.get(message);
    if (previous !== undefined) window.clearTimeout(previous);
    panelMessageTimers.delete(message);
    if (!temporary) return;
    const timer = window.setTimeout(() => {
        if (panelMessageTimers.get(message) !== timer) return;
        panelMessageTimers.delete(message);
        message.textContent = "";
        message.hidden = true;
    }, 5000);
    panelMessageTimers.set(message, timer);
}

function setShiftMessage(text, isError = false) {
    const message = document.getElementById("shift-message");
    if (!message) return;
    setPanelMessageTimer(message, Boolean(text) && !isError);
    message.textContent = text;
    message.classList.toggle("message-error", isError);
    message.hidden = !text;
    shiftMessageIsError = Boolean(text) && isError;
    shiftStatusError = false;
}

function renderShift(data) {
    const turno = data && data.abierto ? data.turno : null;
    const status = document.getElementById("shift-status");
    const form = document.getElementById("shift-open-form");
    const close = document.getElementById("shift-close");
    status.textContent = turno ? "Turno abierto" : "Sin turno abierto";
    status.classList.toggle("shift-badge-open", Boolean(turno));
    if (form) form.hidden = Boolean(turno);
    document.getElementById("shift-current").hidden = !turno;
    if (close) close.hidden = !turno;
    const newId = turno ? turno.id : null;
    if (newId !== shiftCloseTurnId) {
        shiftCloseTurnId = newId;
        shiftCloseSummary = null;
        shiftCloseError = false;
        shiftCloseGeneration += 1;
        if (newId && close) loadShiftClose();
    }
    if (!turno) return;
    document.getElementById("shift-current-type").textContent =
        turno.tipo_turno_display
        || SHIFT_TYPE_LABELS[turno.tipo_turno]
        || turno.tipo_turno;
    document.getElementById("shift-current-state").textContent = "ABIERTO";
    document.getElementById("shift-current-opened-at").textContent =
        formatRestaurantDateTime(turno.fecha_apertura);
    document.getElementById("shift-current-opened-by").textContent =
        turno.abierto_por_nombre || "No disponible";
    document.getElementById("shift-current-amount").textContent =
        formatMoney(turno.importe_inicial_caja);
}

function shiftTotalCents(value) {
    const match = String(value).match(/^(0|[1-9]\d*)(?:\.(\d{1,2}))?$/);
    if (!match) return null;
    return BigInt(match[1]) * 100n + BigInt((match[2] || "").padEnd(2, "0"));
}

function updateShiftClosePreview() {
    let valid = Boolean(shiftCloseSummary);
    let total = 0n;
    for (const medio of REVENUE_PAYMENT_METHODS) {
        const amount = shiftCloseSummary
            ? shiftTotalCents(shiftCloseSummary.declarados[medio]) : null;
        document.getElementById(`shift-total-${medio}`).textContent =
            amount === null ? "—" : formatRevenueCents(amount);
        if (amount === null) valid = false;
        else total += amount;
    }
    document.getElementById("shift-total-general").textContent =
        valid ? formatRevenueCents(total) : "—";
    document.getElementById("shift-close-submit").disabled =
        !valid || shiftCloseError || shiftClosePending
        || shiftCloseSummary.cuentas_pendientes.length > 0
        || shiftCloseSummary.mozos_pendientes.length > 0;
}

async function loadShiftClose() {
    const id = shiftCloseTurnId;
    if (!id) return;
    if (shiftCloseLoading) {
        shiftCloseRefreshAgain = true;
        return;
    }
    const generation = ++shiftCloseGeneration;
    shiftCloseLoading = true;
    const pending = document.getElementById("shift-close-pending");
    if (!shiftCloseSummary) {
        updateShiftClosePreview();
        pending.hidden = false;
        pending.textContent = "Consultando pendientes y recaudación…";
    }
    try {
        const data = await fetchApi(API.cierreGeneral(id));
        if (generation !== shiftCloseGeneration) return;
        if (data.turno.estado !== "ABIERTO") {
            await loadShiftStatus(true);
            return;
        }
        const summary = data.resumen;
        if (!summary || !Array.isArray(summary.cuentas_pendientes)
            || !Array.isArray(summary.mozos_pendientes) || !summary.declarados
            || typeof summary.revision !== "string"
            || !/^[0-9a-f]{64}$/.test(summary.revision)
            || REVENUE_PAYMENT_METHODS.some(
                (medio) => shiftTotalCents(summary.declarados[medio]) === null,
            )) {
            throw new Error("El servidor devolvió un resumen incompleto.");
        }
        shiftCloseSummary = summary;
        shiftCloseError = false;
        const messages = [];
        if (summary.mozos_pendientes.length) {
            messages.push(`Mozos pendientes de cierre: ${summary.mozos_pendientes.map(
                (mozo) => mozo.nombre,
            ).join(", ")}.`);
        }
        if (summary.cuentas_pendientes.length) {
            messages.push(`Cuentas sin cobrar o cerrar: ${summary.cuentas_pendientes.map(
                (cuenta) => `#${cuenta.id} ${cuenta.mesa} (${cuenta.mozo || "sin mozo asignado"}, ${cuenta.estado})`,
            ).join("; ")}.`);
        }
        pending.textContent = messages.length
            ? `${messages.join(" ")} Resolvé estos pendientes antes de cerrar.`
            : "";
        pending.hidden = messages.length === 0;
        pending.classList.toggle("message-error", messages.length > 0);
    } catch (error) {
        if (generation !== shiftCloseGeneration) return;
        if (error instanceof StaleApiReadError) {
            shiftCloseRefreshAgain = true;
            return;
        }
        shiftCloseError = true;
        pending.hidden = false;
        pending.textContent = error.message || "No se pudo consultar el cierre general.";
        pending.classList.add("message-error");
    } finally {
        shiftCloseLoading = false;
        if (generation === shiftCloseGeneration) {
            updateShiftClosePreview();
        }
        if (shiftCloseRefreshAgain) {
            shiftCloseRefreshAgain = false;
            if (shiftCloseTurnId) await loadShiftClose();
        }
    }
}

async function submitShiftClose() {
    if (shiftClosePending || !shiftCloseSummary) return;
    const id = shiftCloseTurnId;
    const revision = shiftCloseSummary.revision;
    if (!window.confirm("¿Confirmar definitivamente el cierre general del turno?")) return;
    shiftClosePending = true;
    updateShiftClosePreview();
    try {
        await fetchApi(API.cierreGeneral(id), {
            method: "POST",
            body: JSON.stringify({ revision }),
        });
        const updated = await loadShiftStatus(true);
        setShiftMessage(
            updated
                ? "Cierre general confirmado. El estado del turno está actualizado."
                : "Cierre general confirmado, pero no se pudo actualizar el estado. Actualizá la página.",
            !updated,
        );
        await loadRevenueCloseRoster();
    } catch (error) {
        if (error.status === undefined) {
            try {
                const data = await fetchApi(API.cierreGeneral(id));
                if (data.turno.estado === "CERRADO" && data.cierre) {
                    const updated = await loadShiftStatus(true);
                    setShiftMessage(
                        updated
                            ? "El turno está cerrado. El estado del turno está actualizado."
                            : "El turno está cerrado, pero no se pudo actualizar el estado. Actualizá la página.",
                        !updated,
                    );
                    await loadRevenueCloseRoster();
                    return;
                }
            } catch (verificationError) {
                setShiftMessage(
                    "No se pudo verificar el cierre. Actualizá el estado antes de reintentar.",
                    true,
                );
                return;
            }
        }
        setShiftMessage(error.message || "No se pudo confirmar el cierre general.", true);
        await loadShiftClose();
    } finally {
        shiftClosePending = false;
        if (shiftCloseTurnId) updateShiftClosePreview();
    }
}

async function loadShiftStatus(silent = false) {
    if (!document.getElementById("shift-panel")) return null;
    try {
        const data = await fetchApi(API.turnoActual);
        const previousId = shiftCloseTurnId;
        renderShift(data);
        if (document.getElementById("shift-close")
            && data.abierto && previousId === shiftCloseTurnId
            && !shiftClosePending && !shiftCloseLoading) {
            await loadShiftClose();
        }
        if (shiftStatusError) setShiftMessage("");
        return true;
    } catch (error) {
        if (error instanceof StaleApiReadError) return false;
        const status = document.getElementById("shift-status");
        if (!status.classList.contains("shift-badge-open")) {
            status.textContent = "Turno no disponible";
        }
        if (!silent || !shiftMessageIsError) {
            setShiftMessage(
                error.message || "No se pudo consultar el turno.",
                true,
            );
            shiftStatusError = true;
        }
        return false;
    }
}

function shiftOpenErrorMessage(error) {
    if (error.status === undefined) {
        return "No se pudo conectar con el servidor. Revisá la conexión y "
            + "tocá Abrir turno de nuevo: se reutilizará la misma solicitud.";
    }
    if (error.status === 401 || error.status === 403) {
        return "Tu sesión venció o no tenés permiso para abrir turnos.";
    }
    if (error.status === 409) {
        return error.message || "Ya hay un turno abierto.";
    }
    if (error.status === 400) {
        return `Los datos del turno no son válidos. ${error.message}`;
    }
    return "No se pudo abrir el turno. Intentá nuevamente.";
}

async function submitShiftOpen(event) {
    event.preventDefault();
    if (shiftOpenPending) return;
    const form = event.currentTarget;
    const button = document.getElementById("shift-open-button");
    const tipo = form.elements.tipo_turno.value;
    const rawAmount = form.elements.importe_inicial_caja.value.trim();
    const cents = rawAmount === "" ? 0 : moneyToCents(rawAmount);
    if (!SHIFT_TYPE_LABELS[tipo]) {
        setShiftMessage("Elegí el tipo de turno.", true);
        form.elements.tipo_turno.focus();
        return;
    }
    if (cents === null) {
        setShiftMessage(
            "Ingresá un importe inicial válido, por ejemplo 0 o 15000,50.",
            true,
        );
        form.elements.importe_inicial_caja.focus();
        return;
    }
    const importe = centsToMoney(cents);
    const signature = `${tipo}|${importe}`;
    if (!shiftOpenOperation || shiftOpenOperation.signature !== signature) {
        try {
            shiftOpenOperation = {
                signature,
                clave_idempotencia: generateIdempotencyKey(),
            };
        } catch (error) {
            setShiftMessage(error.message, true);
            return;
        }
    }

    shiftOpenPending = true;
    button.disabled = true;
    button.textContent = "Abriendo turno…";
    setShiftMessage("");
    try {
        const turno = await fetchApi(API.turnos, {
            method: "POST",
            body: JSON.stringify({
                tipo_turno: tipo,
                importe_inicial_caja: importe,
                clave_idempotencia: shiftOpenOperation.clave_idempotencia,
            }),
        });
        shiftOpenOperation = null;
        form.reset();
        if (turno.estado === "ABIERTO") {
            renderShift({ abierto: true, turno });
            setShiftMessage("Turno abierto correctamente.");
        } else {
            setShiftMessage("Esta apertura ya estaba registrada y el turno fue cerrado.");
        }
        await loadShiftStatus(true);
    } catch (error) {
        // Sin respuesta del servidor se conserva la clave para reintentar la misma operación.
        if (error.status !== undefined) shiftOpenOperation = null;
        if (error.status === 409) await loadShiftStatus(true);
        setShiftMessage(shiftOpenErrorMessage(error), true);
    } finally {
        shiftOpenPending = false;
        button.disabled = false;
        button.textContent = "Abrir turno";
    }
}

function initializeShiftPanel() {
    if (!document.getElementById("shift-panel")) return;
    const form = document.getElementById("shift-open-form");
    if (form) form.addEventListener("submit", submitShiftOpen);
    const close = document.getElementById("shift-close-submit");
    if (close) close.addEventListener("click", submitShiftClose);
    loadShiftStatus();
}

function revenueCloseStorageKey(userId) {
    return `restaurant:uncertain-revenue-close:${userId}`;
}

function setRevenueCloseMessage(text, kind = "info") {
    const message = document.getElementById("bar-revenue-message");
    setPanelMessageTimer(message, Boolean(text) && ["info", "success"].includes(kind));
    message.textContent = text;
    message.classList.toggle("message-error", kind === "error");
    message.classList.toggle("message-success", kind === "success");
    message.classList.toggle("message-warning", kind === "warning");
    message.hidden = !text;
    revenueCloseAmountError = false;
}

function restoreRevenueCloseOperation(userId) {
    revenueCloseOperation = null;
    try {
        const saved = JSON.parse(
            sessionStorage.getItem(revenueCloseStorageKey(userId)) || "null",
        );
        if (saved === null) return "";
        if (
            !saved
            || !Number.isSafeInteger(saved.mozo_id)
            || saved.mozo_id < 1
            || !Number.isSafeInteger(saved.turno_id)
            || saved.turno_id < 1
            || typeof saved.clave_idempotencia !== "string"
            || !/^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i
                .test(saved.clave_idempotencia)
            || !saved.importes_declarados
            || Object.keys(saved.importes_declarados).length
                !== REVENUE_PAYMENT_METHODS.length
            || REVENUE_PAYMENT_METHODS.some((medio) => (
                typeof saved.importes_declarados[medio] !== "string"
                || parseRevenueMoneyCents(saved.importes_declarados[medio]) === null
            ))
        ) {
            throw new Error("La operación de cierre pendiente tiene datos inválidos.");
        }
        revenueCloseOperation = saved;
        revenueCloseSelectedId = String(saved.mozo_id);
        revenueCloseUncertain = true;
        return "";
    } catch (error) {
        revenueCloseOperation = null;
        try {
            sessionStorage.removeItem(revenueCloseStorageKey(userId));
        } catch {
            // El error se informa y se evita enviar una solicitud con una clave desconocida.
        }
        return error.message || "No se pudo recuperar el cierre pendiente.";
    }
}

function persistRevenueCloseOperation() {
    try {
        sessionStorage.setItem(
            revenueCloseStorageKey(currentUser.id),
            JSON.stringify(revenueCloseOperation),
        );
        return true;
    } catch {
        return false;
    }
}

function clearRevenueCloseOperation() {
    revenueCloseOperation = null;
    revenueCloseUncertain = false;
    try {
        sessionStorage.removeItem(revenueCloseStorageKey(currentUser.id));
    } catch {
        // Si queda una copia anterior, al restaurarla se consultará el cierre definitivo.
    }
}

function revenueCloseWaiterId(summary) {
    return summary && summary.mozo ? String(summary.mozo.id) : "";
}

function revenueCloseDetailUrl(mozoId, turnoId) {
    const query = new URLSearchParams({
        mozo_id: String(mozoId),
        turno_id: String(turnoId),
    });
    return `${API.cierreRecaudacionMozo}?${query.toString()}`;
}

function validateRevenueCloseResponse(data, expectedMozoId = null) {
    const summary = data && data.mozo;
    if (
        !data
        || !data.turno
        || !Number.isSafeInteger(data.turno.id)
        || !summary
        || !summary.mozo
        || !Number.isSafeInteger(summary.mozo.id)
        || (expectedMozoId !== null && summary.mozo.id !== Number(expectedMozoId))
        || !Array.isArray(summary.importes)
        || summary.importes.length !== REVENUE_PAYMENT_METHODS.length
        || typeof summary.estado_cierre !== "string"
        || typeof summary.requiere_cierre !== "boolean"
        || typeof summary.tiene_cuentas_pendientes !== "boolean"
        || parseRevenueMoneyCents(summary.total_esperado) === null
        || (
            summary.estado_cierre === "CONFIRMADO"
            && (
                parseRevenueMoneyCents(summary.total_declarado) === null
                || parseRevenueMoneyCents(
                    summary.total_diferencia,
                    true,
                ) === null
                || !summary.cierre_id
            )
        )
    ) {
        throw new Error("El servidor devolvió datos incompletos para el cierre.");
    }
    const rows = new Map();
    for (const importe of summary.importes) {
        if (
            !importe
            || !REVENUE_PAYMENT_METHODS.includes(importe.medio)
            || rows.has(importe.medio)
            || parseRevenueMoneyCents(importe.importe_esperado) === null
            || (
                summary.estado_cierre === "CONFIRMADO"
                && (
                    parseRevenueMoneyCents(importe.importe_declarado) === null
                    || parseRevenueMoneyCents(importe.diferencia, true) === null
                )
            )
        ) {
            throw new Error("El servidor devolvió importes inválidos para el cierre.");
        }
        rows.set(importe.medio, importe);
    }
    if (REVENUE_PAYMENT_METHODS.some((medio) => !rows.has(medio))) {
        throw new Error("El servidor no devolvió los tres medios de pago.");
    }
    return summary;
}

function renderRevenueCloseShift(turno) {
    revenueCloseTurn = turno || null;
    const status = document.getElementById("bar-revenue-shift-status");
    const details = document.getElementById("bar-revenue-shift-details");
    status.textContent = turno ? "Turno abierto" : "Sin turno abierto";
    status.classList.toggle("shift-badge-open", Boolean(turno));
    details.hidden = !turno;
    if (!turno) return;
    document.getElementById("bar-revenue-shift-type").textContent =
        turno.tipo_turno_display
        || SHIFT_TYPE_LABELS[turno.tipo_turno]
        || turno.tipo_turno;
    document.getElementById("bar-revenue-shift-state").textContent = turno.estado;
    document.getElementById("bar-revenue-shift-opened-at").textContent =
        formatRestaurantDateTime(turno.fecha_apertura);
}

function renderRevenueCloseWaiters(mozos) {
    revenueCloseWaiters = mozos;
    const select = document.getElementById("bar-revenue-waiter");
    const previousId = revenueCloseSelectedId;
    select.replaceChildren();
    const placeholder = document.createElement("option");
    placeholder.value = "";
    placeholder.textContent = mozos.length ? "Elegí un mozo" : "No hay mozos relevantes";
    select.append(placeholder);

    for (const item of mozos) {
        const option = document.createElement("option");
        option.value = revenueCloseWaiterId(item);
        const state = REVENUE_CLOSE_STATUS_LABELS[item.estado_cierre]
            || item.estado_cierre;
        const pending = item.cuentas_pendientes
            ? ` · ${item.cuentas_pendientes} cuenta(s) pendiente(s)`
            : "";
        option.textContent =
            `${item.mozo.nombre} — ${state} · ${item.cantidad_cobros} cobro(s)${pending}`;
        select.append(option);
    }

    if (
        revenueCloseOperation
        && !mozos.some((item) => item.mozo.id === revenueCloseOperation.mozo_id)
    ) {
        const option = document.createElement("option");
        option.value = String(revenueCloseOperation.mozo_id);
        option.textContent = `Mozo #${revenueCloseOperation.mozo_id} — operación pendiente`;
        select.append(option);
    }
    const selectedExists = [...select.options].some(
        (option) => option.value === previousId,
    );
    select.value = selectedExists ? previousId : "";
    if (!selectedExists && !revenueCloseOperation) revenueCloseSelectedId = "";
    select.disabled = revenueClosePending || revenueCloseChecking
        || Boolean(revenueCloseOperation)
        || (!mozos.length && !revenueCloseOperation);
    const empty = document.getElementById("bar-revenue-empty");
    empty.hidden = Boolean(mozos.length || revenueCloseOperation);
    empty.textContent = "No hay mozos con cobros o cuentas pendientes en este turno. "
        + "No se requiere un cierre individual.";
}

function setRevenueDifference(element, cents) {
    element.textContent = cents === null ? "—" : formatRevenueCents(cents);
    element.classList.toggle(
        "bar-revenue-difference-positive",
        cents !== null && cents > 0n,
    );
    element.classList.toggle(
        "bar-revenue-difference-negative",
        cents !== null && cents < 0n,
    );
}

function declaredRevenueCents(value) {
    return String(value).trim() === "" ? 0n : parseRevenueMoneyCents(value);
}

function updateRevenueClosePreview() {
    if (!revenueCloseSummary) return;
    let totalDeclared = 0n;
    let valid = true;
    const expectedByMethod = new Map(
        revenueCloseSummary.importes.map((item) => [item.medio, item]),
    );

    for (const medio of REVENUE_PAYMENT_METHODS) {
        const input = document.getElementById(`bar-revenue-declared-${medio}`);
        const expected = parseRevenueMoneyCents(
            expectedByMethod.get(medio).importe_esperado,
        );
        const confirmed = revenueCloseSummary.estado_cierre === "CONFIRMADO";
        input.disabled = confirmed
            || !revenueCloseSummary.requiere_cierre
            || revenueCloseSummary.tiene_cuentas_pendientes
            || revenueClosePending
            || revenueCloseChecking
            || Boolean(revenueCloseOperation);
        const expectedNode = document.getElementById(`bar-revenue-expected-${medio}`);
        expectedNode.textContent = formatRevenueCents(expected);
        const declared = confirmed
            ? parseRevenueMoneyCents(
                expectedByMethod.get(medio).importe_declarado,
            )
            : declaredRevenueCents(input.value);
        if (confirmed) {
            input.value = centsToRevenueMoney(declared);
        }
        if (declared === null) {
            valid = false;
            setRevenueDifference(
                document.getElementById(`bar-revenue-difference-${medio}`),
                null,
            );
        } else {
            totalDeclared += declared;
            setRevenueDifference(
                document.getElementById(`bar-revenue-difference-${medio}`),
                declared - expected,
            );
        }
    }

    const expectedTotal = parseRevenueMoneyCents(revenueCloseSummary.total_esperado);
    document.getElementById("bar-revenue-total-expected").textContent =
        formatRevenueCents(expectedTotal);
    document.getElementById("bar-revenue-total-declared").textContent =
        valid ? formatRevenueCents(totalDeclared) : "—";
    const totalDifference = valid ? totalDeclared - expectedTotal : null;
    setRevenueDifference(
        document.getElementById("bar-revenue-total-difference"),
        totalDifference,
    );

    const confirmed = revenueCloseSummary.estado_cierre === "CONFIRMADO";
    const blocked = revenueCloseSummary.tiene_cuentas_pendientes;
    const canSubmit = revenueCloseSummary.requiere_cierre
        && !confirmed
        && !blocked
        && Boolean(revenueCloseTurn)
        && revenueCloseTurn.estado === "ABIERTO"
        && (!revenueCloseOperation
            || revenueCloseOperation.turno_id === revenueCloseTurn.id)
        && valid
        && !revenueClosePending
        && !revenueCloseChecking
        && !revenueCloseUncertain;
    const submit = document.getElementById("bar-revenue-submit");
    submit.hidden = confirmed || !revenueCloseSummary.requiere_cierre;
    submit.disabled = !canSubmit;
    submit.textContent = revenueClosePending
        ? "Confirmando…"
        : revenueCloseOperation
            ? "Reintentar con la misma clave"
            : "Confirmar cierre individual";
    document.getElementById("bar-revenue-check-status").hidden =
        !revenueCloseOperation || !revenueCloseUncertain || revenueClosePending;
    if (
        revenueCloseInputsTouched
        && !confirmed
        && !revenueCloseOperation
        && !valid
        && (revenueCloseAmountError
            || !document.getElementById("bar-revenue-message").classList
                .contains("message-error"))
    ) {
        setRevenueCloseMessage(
            "Ingresá los tres importes con hasta dos decimales. Podés declarar $0.",
            "error",
        );
        revenueCloseAmountError = true;
    } else if (
        revenueCloseInputsTouched
        && valid
        && !revenueCloseOperation
        && revenueCloseAmountError
    ) {
        setRevenueCloseMessage(
            "Importes válidos. Revisá las diferencias antes de confirmar.",
        );
    }
}

function renderRevenueCloseSummary(data, preserveValues = true) {
    const summary = validateRevenueCloseResponse(
        data,
        revenueCloseSelectedId || null,
    );
    revenueCloseWaiters = revenueCloseWaiters.map((item) => (
        item.mozo.id === summary.mozo.id ? summary : item
    ));
    const sameMozo = revenueCloseSummary
        && revenueCloseSummary.mozo.id === summary.mozo.id;
    revenueCloseSummary = summary;
    revenueCloseTurn = data.turno;
    document.getElementById("bar-revenue-detail").hidden = false;
    document.getElementById("bar-revenue-waiter-name").textContent =
        summary.mozo.nombre;
    document.getElementById("bar-revenue-waiter-context").textContent =
        `${summary.cantidad_cobros} cobro(s) en este turno`;
    const status = document.getElementById("bar-revenue-close-status");
    status.textContent = REVENUE_CLOSE_STATUS_LABELS[summary.estado_cierre]
        || summary.estado_cierre;
    status.classList.toggle(
        "shift-badge-open",
        summary.estado_cierre === "CONFIRMADO",
    );

    const operationMatches = revenueCloseOperation
        && revenueCloseOperation.mozo_id === summary.mozo.id
        && revenueCloseOperation.turno_id === data.turno.id;
    for (const medio of REVENUE_PAYMENT_METHODS) {
        const input = document.getElementById(`bar-revenue-declared-${medio}`);
        const payment = summary.importes.find((item) => item.medio === medio);
        if (summary.estado_cierre === "CONFIRMADO") {
            input.value = payment.importe_declarado;
        } else if (operationMatches) {
            input.value = revenueCloseOperation.importes_declarados[medio];
        } else if (!preserveValues || !sameMozo) {
            input.value = "";
        }
        input.disabled = summary.estado_cierre === "CONFIRMADO"
            || !summary.requiere_cierre
            || summary.tiene_cuentas_pendientes
            || revenueClosePending
            || Boolean(revenueCloseOperation);
    }

    const pendingWarning = document.getElementById("bar-revenue-pending-warning");
    pendingWarning.hidden = !summary.tiene_cuentas_pendientes;
    pendingWarning.textContent = summary.tiene_cuentas_pendientes
        ? `Hay ${summary.cuentas_pendientes} cuenta(s) pendiente(s). Resolvelas antes de confirmar el cierre.`
        : "";
    const confirmationDetails = document.getElementById(
        "bar-revenue-confirmation-details",
    );
    confirmationDetails.hidden = summary.estado_cierre !== "CONFIRMADO"
        || !summary.fecha_confirmacion;
    document.getElementById("bar-revenue-confirmed-at").textContent =
        summary.fecha_confirmacion
            ? formatRestaurantDateTime(summary.fecha_confirmacion)
            : "Fecha no disponible";

    if (summary.estado_cierre === "CONFIRMADO") clearRevenueCloseOperation();
    const state = document.getElementById("bar-revenue-state");
    state.textContent = summary.estado_cierre === "CONFIRMADO" ? ""
        : !summary.requiere_cierre && !summary.tiene_cuentas_pendientes
            ? "Este mozo no tiene cobros en el turno y no requiere cierre individual."
            : operationMatches
                ? "La operación conserva sus importes y clave de idempotencia. "
                    + "Podés reintentar o verificar su estado."
                : "";
    state.hidden = !state.textContent;
    updateRevenueClosePreview();
    renderRevenueCloseWaiters(revenueCloseWaiters);
}

function renderRevenueCloseResponseMessage(error) {
    if (error.status === 400) {
        return `Datos inválidos. Revisá los importes declarados. ${error.message}`;
    }
    if (error.status === 409) {
        return error.message || "El cierre no se puede confirmar con el estado actual.";
    }
    if (error.status === 401 || error.status === 403) {
        return "Tu sesión venció o no tenés permiso para confirmar cierres de recaudación.";
    }
    if (error.status === undefined) {
        return "No se recibió respuesta del servidor. Se verificará el estado del cierre.";
    }
    return `No se pudo confirmar el cierre (HTTP ${error.status}). Se verificará su estado.`;
}

async function loadRevenueCloseDetail(mozoId, turnoId = null) {
    const generation = ++revenueCloseDetailGeneration;
    const turnoIdToUse = turnoId || (revenueCloseTurn && revenueCloseTurn.id);
    if (!turnoIdToUse) return false;
    try {
        const data = await fetchApi(
            revenueCloseDetailUrl(mozoId, turnoIdToUse),
        );
        if (generation !== revenueCloseDetailGeneration) return false;
        renderRevenueCloseSummary(data);
        return true;
    } catch (error) {
        if (generation !== revenueCloseDetailGeneration) return false;
        if (error instanceof StaleApiReadError) return false;
        document.getElementById("bar-revenue-detail").hidden = true;
        setRevenueCloseMessage(
            error.status === 404
                ? "No hay un cierre confirmado para ese mozo y turno."
                : error.message || "No se pudo consultar la recaudación del mozo.",
            "error",
        );
        return false;
    }
}

async function verifyRevenueCloseOperation() {
    if (!revenueCloseOperation || revenueClosePending || revenueCloseChecking) return;
    revenueCloseChecking = true;
    renderRevenueCloseWaiters(revenueCloseWaiters);
    updateRevenueClosePreview();
    setRevenueCloseMessage("Verificando si el cierre quedó confirmado…", "status");
    try {
        const data = await fetchApi(
            revenueCloseDetailUrl(
                revenueCloseOperation.mozo_id,
                revenueCloseOperation.turno_id,
            ),
        );
        renderRevenueCloseSummary(data);
        if (data.mozo.estado_cierre === "CONFIRMADO") {
            setRevenueCloseMessage(
                "El cierre ya estaba confirmado. Se muestran sus importes definitivos.",
                "success",
            );
        } else {
            revenueCloseUncertain = false;
            setRevenueCloseMessage(
                "El servidor informa que todavía no hay un cierre confirmado. "
                    + "Podés reintentar usando la misma clave.",
                "warning",
            );
        }
    } catch (error) {
        if (error.status === 404) {
            revenueCloseUncertain = false;
            setRevenueCloseMessage(
                "No existe un cierre confirmado para esta operación. "
                    + "Si el turno sigue abierto, el reintento conservará la misma clave.",
                "warning",
            );
        } else {
            revenueCloseUncertain = true;
            setRevenueCloseMessage(
                "No se pudo verificar el estado. No envíes otra operación; "
                    + "volvé a verificar cuando se restablezca la conexión.",
                "error",
            );
        }
    } finally {
        revenueCloseChecking = false;
        renderRevenueCloseWaiters(revenueCloseWaiters);
        if (revenueCloseSummary) updateRevenueClosePreview();
    }
}

async function loadRevenueCloseRoster() {
    if (revenueClosePending || revenueCloseChecking) return false;
    const refresh = document.getElementById("bar-revenue-refresh");
    refresh.disabled = true;
    setRevenueCloseMessage("Consultando el turno y los mozos…", "status");
    try {
        const data = await fetchApi(API.cierreRecaudacionMozo);
        if (!data || !data.turno || !Array.isArray(data.mozos)) {
            throw new Error("El servidor devolvió un listado de recaudación incompleto.");
        }
        renderRevenueCloseShift(data.turno);
        renderRevenueCloseWaiters(data.mozos);
        if (revenueCloseOperation) {
            revenueCloseSelectedId = String(revenueCloseOperation.mozo_id);
            document.getElementById("bar-revenue-waiter").value =
                revenueCloseSelectedId;
            await verifyRevenueCloseOperation();
        } else {
            setRevenueCloseMessage("");
            const selectedId = document.getElementById("bar-revenue-waiter").value;
            if (selectedId) await loadRevenueCloseDetail(selectedId, data.turno.id);
        }
        return true;
    } catch (error) {
        if (error instanceof StaleApiReadError) return false;
        renderRevenueCloseShift(null);
        renderRevenueCloseWaiters([]);
        document.getElementById("bar-revenue-detail").hidden = true;
        setRevenueCloseMessage(
            error.status === 409
                ? "No hay un turno abierto. Abrí el turno general para consultar cierres."
                : error.message || "No se pudo consultar la recaudación del turno.",
            error.status === 409 ? "warning" : "error",
        );
        if (revenueCloseOperation) {
            await verifyRevenueCloseOperation();
        }
        return false;
    } finally {
        refresh.disabled = false;
    }
}

async function submitRevenueClose() {
    if (
        revenueClosePending
        || revenueCloseChecking
        || revenueCloseUncertain
        || !revenueCloseSummary
        || !revenueCloseSummary.requiere_cierre
        || revenueCloseSummary.tiene_cuentas_pendientes
        || !revenueCloseTurn
        || revenueCloseTurn.estado !== "ABIERTO"
    ) return;

    const importes = {};
    for (const medio of REVENUE_PAYMENT_METHODS) {
        const input = document.getElementById(`bar-revenue-declared-${medio}`);
        const cents = declaredRevenueCents(input.value);
        if (cents === null) {
            setRevenueCloseMessage(
                "Ingresá un importe válido entre 0 y 9.999.999.999,99, con hasta dos decimales.",
                "error",
            );
            input.focus();
            return;
        }
        importes[medio] = centsToRevenueMoney(cents);
    }

    const signature = JSON.stringify({
        turno_id: revenueCloseTurn.id,
        mozo_id: revenueCloseSummary.mozo.id,
        importes_declarados: importes,
    });
    if (revenueCloseOperation) {
        const existingSignature = JSON.stringify({
            turno_id: revenueCloseOperation.turno_id,
            mozo_id: revenueCloseOperation.mozo_id,
            importes_declarados: revenueCloseOperation.importes_declarados,
        });
        if (signature !== existingSignature) {
            setRevenueCloseMessage(
                "La operación pendiente no puede cambiar sus importes. Verificá su estado antes de continuar.",
                "error",
            );
            return;
        }
    }

    const totalEsperado = parseRevenueMoneyCents(
        revenueCloseSummary.total_esperado,
    );
    const totalDeclarado = REVENUE_PAYMENT_METHODS.reduce(
        (total, medio) => total + parseRevenueMoneyCents(importes[medio]),
        0n,
    );
    if (totalDeclarado > 999999999999n) {
        setRevenueCloseMessage(
            "La suma declarada excede el máximo admitido. Revisá los importes.",
            "error",
        );
        return;
    }
    const diferencia = totalDeclarado - totalEsperado;
    const confirmation = window.confirm(
        `Confirmar el cierre definitivo de ${revenueCloseSummary.mozo.nombre}?\n\n`
            + `Esperado: ${formatRevenueCents(totalEsperado)}\n`
            + `Declarado: ${formatRevenueCents(totalDeclarado)}\n`
            + `Diferencia (declarado - esperado): ${formatRevenueCents(diferencia)}\n\n`
            + "El cierre confirmado no se puede modificar ni eliminar.",
    );
    if (!confirmation) return;

    if (!revenueCloseOperation) {
        try {
            revenueCloseOperation = {
                mozo_id: revenueCloseSummary.mozo.id,
                turno_id: revenueCloseTurn.id,
                clave_idempotencia: generateIdempotencyKey(),
                importes_declarados: importes,
            };
        } catch (error) {
            setRevenueCloseMessage(error.message, "error");
            return;
        }
        if (!persistRevenueCloseOperation()) {
            revenueCloseOperation = null;
            setRevenueCloseMessage(
                "El navegador no pudo guardar la clave de la operación. "
                    + "No se envió el cierre; revisá el almacenamiento y reintentá.",
                "error",
            );
            return;
        }
    }

    revenueClosePending = true;
    renderRevenueCloseWaiters(revenueCloseWaiters);
    updateRevenueClosePreview();
    try {
        const data = await fetchApi(API.cierreRecaudacionMozo, {
            method: "POST",
            body: JSON.stringify({
                mozo_id: revenueCloseOperation.mozo_id,
                clave_idempotencia: revenueCloseOperation.clave_idempotencia,
                importes_declarados: revenueCloseOperation.importes_declarados,
            }),
        });
        validateRevenueCloseResponse(data, revenueCloseOperation.mozo_id);
        clearRevenueCloseOperation();
        renderRevenueCloseSummary(data, false);
        setRevenueCloseMessage(
            "Cierre confirmado correctamente. Los importes definitivos son de solo lectura.",
            "success",
        );
        if (shiftCloseTurnId) await loadShiftClose();
    } catch (error) {
        if (error.status === 400 || error.status === 409) {
            clearRevenueCloseOperation();
            await loadRevenueCloseDetail(
                revenueCloseSelectedId,
                revenueCloseTurn.id,
            );
            setRevenueCloseMessage(
                renderRevenueCloseResponseMessage(error),
                "error",
            );
        } else {
            revenueCloseUncertain = true;
            setRevenueCloseMessage(renderRevenueCloseResponseMessage(error), "warning");
        }
    } finally {
        revenueClosePending = false;
        renderRevenueCloseWaiters(revenueCloseWaiters);
        if (revenueCloseSummary) updateRevenueClosePreview();
        if (revenueCloseUncertain && revenueCloseOperation) {
            await verifyRevenueCloseOperation();
        }
    }
}

function initializeRevenueClosePanel() {
    const section = document.getElementById("bar-revenue-close");
    if (!section) return;
    section.hidden = currentUser.rol !== "BARRA";
    if (currentUser.rol !== "BARRA") return;

    document.getElementById("bar-revenue-refresh").addEventListener(
        "click",
        loadRevenueCloseRoster,
    );
    document.getElementById("bar-revenue-waiter").addEventListener(
        "change",
        async (event) => {
            if (revenueCloseOperation) return;
            revenueCloseSelectedId = event.currentTarget.value;
            revenueCloseInputsTouched = false;
            revenueCloseSummary = null;
            setRevenueCloseMessage("");
            document.getElementById("bar-revenue-detail").hidden = true;
            if (revenueCloseSelectedId) {
                await loadRevenueCloseDetail(revenueCloseSelectedId);
            } else {
                setRevenueCloseMessage("");
            }
        },
    );
    for (const medio of REVENUE_PAYMENT_METHODS) {
        document.getElementById(`bar-revenue-declared-${medio}`).addEventListener(
            "input",
            () => {
                if (!revenueCloseOperation) {
                    revenueCloseInputsTouched = true;
                    updateRevenueClosePreview();
                }
            },
        );
    }
    document.getElementById("bar-revenue-submit").addEventListener(
        "click",
        submitRevenueClose,
    );
    document.getElementById("bar-revenue-check-status").addEventListener(
        "click",
        verifyRevenueCloseOperation,
    );

    const restoreError = restoreRevenueCloseOperation(currentUser.id);
    if (restoreError) {
        setRevenueCloseMessage(restoreError, "error");
    }
    loadRevenueCloseRoster();
}

function initializeLogin() {
    const form = document.getElementById("login-form");
    form.addEventListener("submit", submitLogin);
}

async function initializeOperationalPage() {
    document.getElementById("logout-button").addEventListener("click", logout);
    window.addEventListener("resize", resizeFloorPlan);
    const user = await loadCurrentUser();
    if (!user) return;
    if (document.body.dataset.page === "admin" && user.rol === "ADMINISTRADOR") {
        initializeHistorial();
    }
    const uncertainRestoreError = restoreUncertainOrderMesas(user.id);
    const cancellationRestoreError =
        restoreUncertainCancellationRequests(user.id);
    const paymentRestoreError = restoreUncertainAccountPayments(user.id);
    initializeCancellationNotifications();

    if (document.body.dataset.page === "mesas") {
        const barRetirements = document.getElementById("bar-retirements");
        if (barRetirements) barRetirements.hidden = user.rol !== "BARRA";
        const barPreparations = document.getElementById("bar-preparations");
        if (barPreparations) barPreparations.hidden = user.rol !== "BARRA";
        const barRevenueClose = document.getElementById("bar-revenue-close");
        if (barRevenueClose) barRevenueClose.hidden = user.rol !== "BARRA";
        if (user.rol === "BARRA") {
            if (barPreparations) document.getElementById("bar-preparations-list").addEventListener(
                "click",
                (event) => {
                    const button = event.target.closest(
                        "button[data-preparation-id]",
                    );
                    if (button) transitionBarPreparation(button);
                },
            );
            if (barRetirements) document.getElementById("bar-retirements-list").addEventListener(
                "click",
                (event) => {
                    const button = event.target.closest("button[data-order-id]");
                    if (button) confirmBarRetirement(button);
                },
            );
            if (barRevenueClose) initializeRevenueClosePanel();
            if (document.getElementById("delivery-panel")) {
                if (typeof initializeDelivery === "function") {
                    initializeDelivery();
                } else {
                    showMessage("No se pudo cargar la interfaz de DELIVERY. Actualizá la página.", true);
                }
            }
        }
        if (document.getElementById("account-overlay")) initializeOrderForm();
        initializeShiftPanel();

        if (document.getElementById("zones")) await loadTables();
        if (user.rol === "BARRA" && barPreparations && barRetirements) {
            await Promise.all([loadBarPreparations(), loadBarRetirements()]);
        }
    }
    if (document.body.dataset.page === "cancelaciones") {
        const tablesNav = document.getElementById("tables-nav");
        tablesNav.hidden = user.rol !== "BARRA";
        document.getElementById("cancellations-refresh").addEventListener(
            "click",
            () => refreshOperationalData(true),
        );
        document.getElementById("cancellation-list").addEventListener(
            "click",
            (event) => {
                const button = event.target.closest("button[data-request-id]");
                if (button) resolveCancellation(button);
            },
        );
        await loadCancellationRequests();
    }
    startOperationalRefresh();
    if (uncertainRestoreError) showMessage(uncertainRestoreError, true);
    if (cancellationRestoreError) showMessage(cancellationRestoreError, true);
    if (paymentRestoreError) showMessage(paymentRestoreError, true);
}

function initializeCancellationForm() {
    document.getElementById("cancellation-close").addEventListener(
        "click",
        () => closeCancellationForm(),
    );
    document.getElementById("cancellation-cancel").addEventListener(
        "click",
        () => closeCancellationForm(),
    );
    document.getElementById("cancellation-form").addEventListener(
        "submit",
        submitCancellation,
    );
    document.getElementById("cancellation-overlay").addEventListener(
        "click",
        (event) => {
            if (event.target === event.currentTarget) closeCancellationForm();
        },
    );
}

function initializeOrderForm() {
    document.getElementById("order-close").addEventListener("click", closeOrderForm);
    document.getElementById("order-cancel").addEventListener("click", closeOrderForm);
    document.getElementById("new-order-open").addEventListener("click", openOrderForm);
    document.getElementById("account-close").addEventListener("click", closeAccountForm);
    document.getElementById("account-payment").addEventListener(
        "submit",
        submitAccountPayment,
    );
    document.querySelectorAll("#payment-methods input").forEach((input) => {
        input.addEventListener("input", () => {
            setAccountPaymentMessage("");
            updateAccountPayment();
        });
    });
    document.getElementById("account-consumption").addEventListener(
        "click",
        (event) => {
            const button = event.target.closest(".cancellation-request-open");
            if (button) openCancellationForm(button);
        },
    );
    initializeCancellationForm();
    document.getElementById("order-form").addEventListener("submit", (event) => {
        event.preventDefault();
        submitOrder();
    });
    // Enter dentro de un campo no debe enviar el pedido ni el cobro por accidente.
    for (const formId of ["order-form", "account-payment"]) {
        document.getElementById(formId).addEventListener("keydown", (event) => {
            if (event.key === "Enter" && event.target.tagName === "INPUT") {
                event.preventDefault();
            }
        });
    }
    document.getElementById("product-search").addEventListener("input", renderProductCatalog);
    document.getElementById("account-overlay").addEventListener("click", (event) => {
        if (event.target === event.currentTarget) closeAccountForm();
    });
    document.getElementById("order-overlay").addEventListener("click", (event) => {
        if (event.target === event.currentTarget) closeOrderForm();
    });
    document.addEventListener("keydown", (event) => {
        const orderOverlay = document.getElementById("order-overlay");
        const cancellationOverlay = document.getElementById("cancellation-overlay");
        const accountOverlay = document.getElementById("account-overlay");
        if (event.key === "Escape") {
            if (!orderOverlay.hidden) {
                event.preventDefault();
                closeOrderForm();
            } else if (!cancellationOverlay.hidden) {
                event.preventDefault();
                closeCancellationForm();
            } else if (!accountOverlay.hidden) {
                event.preventDefault();
                closeAccountForm();
            }
            return;
        }
        if (event.key !== "Tab") return;
        const activeOverlay = !orderOverlay.hidden
            ? orderOverlay
            : !cancellationOverlay.hidden
                ? cancellationOverlay
                : !accountOverlay.hidden
                    ? accountOverlay
                    : null;
        if (!activeOverlay) return;
        const focusable = [...activeOverlay.querySelectorAll(
            'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
        )].filter((element) => !element.hidden && element.getClientRects().length);
        if (!focusable.length) {
            event.preventDefault();
            return;
        }
        const first = focusable[0];
        const last = focusable[focusable.length - 1];
        if (event.shiftKey && (document.activeElement === first
            || !activeOverlay.contains(document.activeElement))) {
            event.preventDefault();
            last.focus();
        } else if (!event.shiftKey && (document.activeElement === last
            || !activeOverlay.contains(document.activeElement))) {
            event.preventDefault();
            first.focus();
        }
    });
}

document.addEventListener("DOMContentLoaded", () => {
    if (document.body.dataset.page === "login") {
        initializeLogin();
    } else {
        initializeOperationalPage();
    }
});
