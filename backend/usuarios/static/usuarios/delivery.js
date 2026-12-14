"use strict";

const deliveryState = {
    accounts: [],
    selectedId: null,
    catalog: [],
    items: new Map(),
    orderAccountId: null,
    pendingOrder: null,
    pendingPayments: new Map(),
    orderBusy: false,
    paymentBusy: false,
    storageValid: true,
    accountsFresh: false,
    loadGeneration: 0,
};

const deliveryApi = {
    accounts: "/api/pedidos/delivery/cuentas/",
    order: (id) => `/api/pedidos/delivery/cuentas/${id}/pedidos/`,
    payment: (id) => `/api/pedidos/delivery/cuentas/${id}/cobrar/`,
};

function deliveryStorageKey() {
    return `restaurant:delivery-operations:${currentUser.id}`;
}

function saveDeliveryOperations() {
    try {
        sessionStorage.setItem(deliveryStorageKey(), JSON.stringify({
            order: deliveryState.pendingOrder,
            payments: [...deliveryState.pendingPayments.entries()],
        }));
        return true;
    } catch {
        return false;
    }
}

function restoreDeliveryOperations() {
    const raw = sessionStorage.getItem(deliveryStorageKey());
    if (raw === null) return;
    const data = JSON.parse(raw);
    const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
    const validId = (id) => Number.isSafeInteger(id) && id > 0;
    if (!data || !Array.isArray(data.payments)) throw new Error("Registro inválido.");
    if (data.order !== null) {
        const order = data.order;
        if (!order || !(order.cuenta_id === null || validId(order.cuenta_id))
            || !order.body || !uuid.test(order.body.clave_idempotencia)
            || !Array.isArray(order.body.detalles) || !order.body.detalles.length
            || order.body.detalles.some((item) => !item || !validId(item.producto)
                || !validId(item.cantidad))) {
            throw new Error("Pedido pendiente inválido.");
        }
    }
    const payments = new Map();
    for (const entry of data.payments) {
        const operation = Array.isArray(entry) && entry[1];
        if (!Array.isArray(entry) || entry.length !== 2 || !validId(entry[0])
            || payments.has(entry[0]) || !operation || !uuid.test(operation.clave_idempotencia)
            || moneyToCents(operation.total_esperado) === null
            || !Array.isArray(operation.importes)) {
            throw new Error("Cobro pendiente inválido.");
        }
        const methods = new Set();
        let total = 0;
        for (const item of operation.importes) {
            const cents = item && moneyToCents(item.importe);
            if (!item || !REVENUE_PAYMENT_METHODS.includes(item.medio)
                || methods.has(item.medio) || cents === null || cents <= 0) {
                throw new Error("Importes pendientes inválidos.");
            }
            methods.add(item.medio);
            total += cents;
        }
        if (total !== moneyToCents(operation.total_esperado)) {
            throw new Error("El total del cobro pendiente es inválido.");
        }
        payments.set(entry[0], operation);
    }
    deliveryState.pendingOrder = data.order;
    deliveryState.pendingPayments = payments;
}

function deliveryMessage(text, isError = false) {
    const node = document.getElementById("delivery-message");
    node.textContent = text;
    node.classList.toggle("message-error", isError);
    node.hidden = !text;
}

function selectedDeliveryAccount() {
    return deliveryState.accounts.find((account) => account.id === deliveryState.selectedId);
}

function deliveryReady(account) {
    return account.pedidos.every((pedido) => pedido.detalles.every((detail) => (
        Number(detail.cantidad_pendiente) === 0
        && (Number(detail.cantidad_vigente) === 0 || detail.estado_entrega === "RETIRO_HABILITADO")
    )));
}

function renderDeliveryAccounts() {
    const container = document.getElementById("delivery-accounts");
    const viewState = captureListView(container);
    container.replaceChildren();
    const knownIds = new Set();
    for (const account of deliveryState.accounts) {
        knownIds.add(account.id);
        const pending = deliveryState.pendingPayments.has(account.id);
        const button = makeElement("button", "button button-secondary",
            `${account.identificacion} · ${formatMoney(account.total)}${pending ? " · Cobro sin confirmar" : ""}`);
        button.type = "button";
        button.dataset.deliveryId = String(account.id);
        button.setAttribute("aria-pressed", String(account.id === deliveryState.selectedId));
        button.addEventListener("click", () => selectDeliveryAccount(account.id));
        container.append(button);
    }
    for (const [id] of deliveryState.pendingPayments) {
        if (knownIds.has(id)) continue;
        const button = makeElement("button", "button button-secondary",
            `Delivery #${id} · Cobro sin confirmar`);
        button.type = "button";
        button.dataset.deliveryId = String(id);
        button.setAttribute("aria-pressed", String(id === deliveryState.selectedId));
        button.addEventListener("click", () => selectDeliveryAccount(id));
        container.append(button);
    }
    if (!container.childElementCount) {
        container.append(makeElement("p", "summary-empty", "No hay cuentas DELIVERY abiertas."));
    }
    restoreListView(container, viewState);
}

function renderDeliveryDetail(resetInputs = false) {
    const id = deliveryState.selectedId;
    const account = selectedDeliveryAccount();
    const pending = deliveryState.pendingPayments.get(id);
    const section = document.getElementById("delivery-detail");
    section.hidden = !id || (!account && !pending);
    if (section.hidden) return;
    document.getElementById("delivery-detail-title").textContent =
        account ? account.identificacion : `Delivery #${id} · Cobro sin confirmar`;
    const consumption = document.getElementById("delivery-consumption");
    consumption.replaceChildren();
    if (account) {
        for (const pedido of account.pedidos) {
            const order = makeElement("section", "consumption-order");
            order.append(makeElement("strong", "", `Pedido #${pedido.id}`));
            for (const detail of pedido.detalles) {
                const row = makeElement("div", "consumption-item");
                const status = deliveryStatusDisplay(detail.estado_entrega);
                row.append(makeElement("span", "", `${detail.producto_nombre} · ${detail.cantidad_vigente} u.`));
                row.append(makeElement("span", `consumption-delivery-status ${status.className}`, status.label));
                row.append(makeElement("strong", "", formatMoney(detail.subtotal)));
                order.append(row);
            }
            consumption.append(order);
        }
    } else {
        consumption.append(makeElement("p", "summary-empty",
            "La cuenta ya no aparece abierta. Reintentá el cobro guardado para confirmar su resultado."));
    }
    document.getElementById("delivery-total").textContent =
        `Total: ${formatMoney(account ? account.total : pending.total_esperado)}`;
    if (resetInputs) {
        for (const method of REVENUE_PAYMENT_METHODS) {
            const input = document.getElementById(`delivery-payment-${method.toLowerCase()}`);
            const payment = pending && pending.importes.find((item) => item.medio === method);
            input.value = payment ? payment.importe : "";
        }
    }
    updateDeliveryControls();
}

function selectDeliveryAccount(id) {
    if (deliveryState.paymentBusy) return;
    deliveryState.selectedId = id;
    renderDeliveryAccounts();
    renderDeliveryDetail(true);
}

function updateDeliveryControls() {
    const account = selectedDeliveryAccount();
    const pending = deliveryState.pendingPayments.get(deliveryState.selectedId);
    const busy = deliveryState.orderBusy || deliveryState.paymentBusy;
    const hasOrder = Boolean(deliveryState.pendingOrder);
    const orderOpen = !document.getElementById("delivery-order").hidden;
    document.getElementById("delivery-new").disabled = busy || orderOpen || hasOrder || !deliveryState.storageValid;
    document.getElementById("delivery-add").disabled = busy || orderOpen || hasOrder || !account
        || !deliveryState.accountsFresh || Boolean(pending) || !deliveryState.storageValid;
    const retry = Boolean(pending);
    let total = 0;
    let valid = true;
    for (const method of REVENUE_PAYMENT_METHODS) {
        const input = document.getElementById(`delivery-payment-${method.toLowerCase()}`);
        input.disabled = busy || retry || !account || !deliveryState.storageValid;
        if (!input.value.trim()) continue;
        const amount = moneyToCents(input.value);
        if (amount === null || amount <= 0) valid = false;
        else total += amount;
    }
    const expected = account ? moneyToCents(account.total) : null;
    const ready = Boolean(account && deliveryReady(account));
    const status = document.getElementById("delivery-payment-status");
    if (retry) status.textContent = "Cobro sin confirmar: reintentá la misma operación.";
    else if (!deliveryState.accountsFresh) status.textContent = "Actualizá el consumo antes de cobrar.";
    else if (!ready) status.textContent = "Hay productos o cancelaciones pendientes de preparación o recepción.";
    else if (expected === null || !valid) status.textContent = "Ingresá importes válidos.";
    else if (total !== expected) status.textContent = "La suma debe coincidir exactamente con el total.";
    else status.textContent = "Importes completos. El servidor verificará el retiro antes de cerrar.";
    const button = document.getElementById("delivery-payment-submit");
    button.textContent = deliveryState.paymentBusy ? "Procesando…" : retry ? "Reintentar cobro" : "Cobrar y cerrar";
    button.disabled = busy || orderOpen || !deliveryState.storageValid || (!retry && (
        hasOrder || !deliveryState.accountsFresh || !ready || expected === null || !valid || total !== expected
    ));
}

async function loadDeliveryAccounts() {
    if (!currentUser || currentUser.rol !== "BARRA" || !deliveryState.storageValid
        || !document.getElementById("delivery-panel")) return false;
    const generation = ++deliveryState.loadGeneration;
    try {
        const accounts = await fetchApi(deliveryApi.accounts);
        if (generation !== deliveryState.loadGeneration) return false;
        if (!Array.isArray(accounts)) throw new Error("La respuesta de cuentas DELIVERY es inválida.");
        deliveryState.accounts = accounts;
        deliveryState.accountsFresh = true;
        renderDeliveryAccounts();
        renderDeliveryDetail();
        updateDeliveryControls();
        return true;
    } catch (error) {
        if (generation !== deliveryState.loadGeneration) return false;
        deliveryState.accountsFresh = false;
        updateDeliveryControls();
        if (!(error instanceof StaleApiReadError)) {
            deliveryMessage(error.message || "No se pudieron consultar las cuentas DELIVERY.", true);
        }
        return false;
    }
}

function renderDeliveryOrder() {
    const pending = deliveryState.pendingOrder;
    const locked = Boolean(pending) || deliveryState.orderBusy;
    document.getElementById("delivery-order-title").textContent = pending
        ? `Pedido sin confirmar · ${pending.cuenta_id ? `Delivery #${pending.cuenta_id}` : "Nuevo delivery"}`
        : deliveryState.orderAccountId
            ? `Agregar productos · Delivery #${deliveryState.orderAccountId}`
            : "Nuevo delivery";
    document.getElementById("delivery-product").disabled = locked;
    document.getElementById("delivery-quantity").disabled = locked;
    document.getElementById("delivery-product-add").disabled = locked || !deliveryState.catalog.length;
    document.getElementById("delivery-order-cancel").disabled = locked;
    const items = document.getElementById("delivery-order-items");
    items.replaceChildren();
    let total = 0;
    if (pending) {
        items.append(makeElement("p", "summary-empty",
            "El envío no está confirmado. Reintentá el pedido guardado sin modificarlo."));
    } else {
        for (const [id, item] of deliveryState.items) {
            total += Number(item.product.precio) * item.quantity;
            const row = makeElement("div", "summary-item");
            row.append(makeElement("span", "", `${item.product.nombre} · ${item.quantity} u.`));
            const remove = makeElement("button", "button button-quiet", "Quitar");
            remove.type = "button";
            remove.addEventListener("click", () => {
                deliveryState.items.delete(id);
                renderDeliveryOrder();
            });
            row.append(remove);
            items.append(row);
        }
    }
    document.getElementById("delivery-order-total").textContent = pending ? "" : `Total estimado: ${formatMoney(total)}`;
    const submit = document.getElementById("delivery-order-submit");
    submit.textContent = deliveryState.orderBusy ? "Enviando…" : pending ? "Reintentar pedido" : "Enviar pedido";
    submit.disabled = deliveryState.orderBusy || !deliveryState.storageValid
        || (!pending && deliveryState.items.size === 0);
    updateDeliveryControls();
}

async function openDeliveryOrder(accountId = null) {
    if (!deliveryState.storageValid || deliveryState.orderBusy || deliveryState.paymentBusy
        || deliveryState.pendingOrder || !document.getElementById("delivery-order").hidden || (accountId && (
            !deliveryState.accountsFresh || deliveryState.pendingPayments.has(accountId)
            || !deliveryState.accounts.some((account) => account.id === accountId)
        ))) return;
    deliveryState.orderAccountId = accountId;
    deliveryState.items.clear();
    deliveryState.catalog = [];
    document.getElementById("delivery-product").replaceChildren();
    document.getElementById("delivery-order").hidden = false;
    renderDeliveryOrder();
    try {
        const products = await fetchApi(API.productos);
        if (!Array.isArray(products)) throw new Error("El catálogo no es válido.");
        deliveryState.catalog = products;
        const select = document.getElementById("delivery-product");
        select.replaceChildren();
        for (const product of products) {
            const option = makeElement("option", "", `${product.nombre} · ${formatMoney(product.precio)}`);
            option.value = String(product.id);
            select.append(option);
        }
        document.getElementById("delivery-product-add").disabled = !products.length;
    } catch (error) {
        deliveryMessage(error.message || "No se pudo cargar el catálogo.", true);
    }
}

function addDeliveryProduct() {
    if (deliveryState.pendingOrder || deliveryState.orderBusy) return;
    const id = Number(document.getElementById("delivery-product").value);
    const quantity = document.getElementById("delivery-quantity").value;
    const product = deliveryState.catalog.find((item) => item.id === id);
    if (!product || !isValidQuantity(quantity)) {
        deliveryMessage("Elegí un producto e ingresá una cantidad entera positiva.", true);
        return;
    }
    const existing = deliveryState.items.get(id);
    const amount = Number(quantity) + (existing ? existing.quantity : 0);
    if (!Number.isSafeInteger(amount)) {
        deliveryMessage("La cantidad ingresada es demasiado grande.", true);
        return;
    }
    deliveryState.items.set(id, { product, quantity: amount });
    deliveryMessage("");
    renderDeliveryOrder();
}

async function submitDeliveryOrder() {
    if (!deliveryState.storageValid || deliveryState.orderBusy || deliveryState.paymentBusy) return;
    let operation = deliveryState.pendingOrder;
    const retry = Boolean(operation);
    if (!operation) {
        if (!deliveryState.items.size) return;
        if (deliveryState.orderAccountId && (
            !deliveryState.accountsFresh
            || deliveryState.pendingPayments.has(deliveryState.orderAccountId)
            || !deliveryState.accounts.some((account) => account.id === deliveryState.orderAccountId)
        )) {
            deliveryMessage("Actualizá la cuenta antes de agregar productos.", true);
            return;
        }
        try {
            operation = {
                cuenta_id: deliveryState.orderAccountId,
                body: {
                    clave_idempotencia: generateIdempotencyKey(),
                    detalles: [...deliveryState.items.values()].map(({ product, quantity }) => ({
                        producto: product.id, cantidad: quantity,
                    })),
                },
            };
        } catch (error) {
            deliveryMessage(error.message, true);
            return;
        }
        deliveryState.pendingOrder = operation;
        if (!saveDeliveryOperations()) {
            deliveryState.pendingOrder = null;
            deliveryMessage("No se pudo guardar la operación; el pedido no fue enviado.", true);
            return;
        }
    }
    deliveryState.orderBusy = true;
    renderDeliveryOrder();
    try {
        const result = await fetchApi(operation.cuenta_id ? deliveryApi.order(operation.cuenta_id) : deliveryApi.accounts, {
            method: "POST", body: JSON.stringify(operation.body),
        });
        if (!result || !Number.isSafeInteger(result.id) || !Number.isSafeInteger(result.cuenta)
            || (operation.cuenta_id && result.cuenta !== operation.cuenta_id)) {
            throw new Error("La respuesta no confirmó el pedido.");
        }
        deliveryState.pendingOrder = null;
        if (!saveDeliveryOperations()) {
            deliveryState.pendingOrder = operation;
            throw new Error("El pedido se confirmó, pero no se pudo limpiar el estado local. Reintentá la misma operación.");
        }
        deliveryState.items.clear();
        document.getElementById("delivery-order").hidden = true;
        deliveryState.selectedId = result.cuenta;
        deliveryMessage(`Pedido #${result.id} registrado en Delivery #${result.cuenta}.`);
        await loadDeliveryAccounts();
        renderDeliveryDetail(true);
    } catch (error) {
        const rejected = Number.isInteger(error.status) && error.status >= 400 && error.status < 500;
        if (rejected && !retry) {
            deliveryState.pendingOrder = null;
            if (!saveDeliveryOperations()) deliveryState.pendingOrder = operation;
        }
        deliveryMessage(rejected
            ? `${error.message || "El pedido fue rechazado."}${retry ? " Verificá el resultado antes de otra operación." : ""}`
            : `${error.message || "No se pudo confirmar el pedido."} Reintentá la misma operación.`, true);
    } finally {
        deliveryState.orderBusy = false;
        renderDeliveryOrder();
    }
}

async function submitDeliveryPayment(event) {
    event.preventDefault();
    if (!deliveryState.storageValid || deliveryState.paymentBusy || deliveryState.orderBusy
        || !document.getElementById("delivery-order").hidden) return;
    const id = deliveryState.selectedId;
    const account = selectedDeliveryAccount();
    let operation = deliveryState.pendingPayments.get(id);
    const retry = Boolean(operation);
    if (!operation) {
        if (!account || !deliveryState.accountsFresh || deliveryState.pendingOrder || !deliveryReady(account)) {
            deliveryMessage("Actualizá el consumo y resolvé los pendientes antes de cobrar.", true);
            return;
        }
        const expected = moneyToCents(account.total);
        let total = 0;
        const importes = [];
        for (const method of REVENUE_PAYMENT_METHODS) {
            const input = document.getElementById(`delivery-payment-${method.toLowerCase()}`);
            if (!input.value.trim()) continue;
            const cents = moneyToCents(input.value);
            if (cents === null || cents <= 0) {
                deliveryMessage("Ingresá importes positivos con hasta dos decimales.", true);
                return;
            }
            total += cents;
            importes.push({ medio: method, importe: centsToMoney(cents) });
        }
        if (expected === null || total !== expected) {
            deliveryMessage("La suma de los pagos debe coincidir con el total.", true);
            return;
        }
        try {
            operation = { clave_idempotencia: generateIdempotencyKey(), total_esperado: centsToMoney(expected), importes };
        } catch (error) {
            deliveryMessage(error.message, true);
            return;
        }
    }
    const lines = operation.importes.map((item) => `${item.medio}: ${formatMoney(item.importe)}`).join("\n");
    if (!window.confirm(`${retry ? "Reintentar" : "Confirmar"} el cobro de Delivery #${id} por ${formatMoney(operation.total_esperado)}?\n${lines}`)) return;
    if (!retry) {
        deliveryState.pendingPayments.set(id, operation);
        if (!saveDeliveryOperations()) {
            deliveryState.pendingPayments.delete(id);
            deliveryMessage("No se pudo guardar el cobro; no se envió la operación.", true);
            return;
        }
    }
    deliveryState.paymentBusy = true;
    updateDeliveryControls();
    try {
        const result = await fetchApi(deliveryApi.payment(id), { method: "POST", body: JSON.stringify(operation) });
        if (!result || result.cuenta !== id || moneyToCents(result.total_cobrado) !== moneyToCents(operation.total_esperado)) {
            throw new Error("La respuesta no confirmó el cobro.");
        }
        deliveryState.pendingPayments.delete(id);
        if (!saveDeliveryOperations()) {
            deliveryState.pendingPayments.set(id, operation);
            throw new Error("El cobro se confirmó, pero no se pudo limpiar el estado local. Reintentá la misma operación.");
        }
        if (deliveryState.selectedId === id) deliveryState.selectedId = null;
        document.getElementById("delivery-detail").hidden = true;
        deliveryMessage(`Delivery #${id} cobrado y cerrado.`);
        await loadDeliveryAccounts();
    } catch (error) {
        const rejected = Number.isInteger(error.status) && error.status >= 400 && error.status < 500;
        if (rejected && !retry) {
            deliveryState.pendingPayments.delete(id);
            if (!saveDeliveryOperations()) deliveryState.pendingPayments.set(id, operation);
        }
        deliveryState.accountsFresh = false;
        deliveryMessage(rejected
            ? `${error.message || "El cobro fue rechazado."}${retry ? " Verificá el resultado antes de otra operación." : ""}`
            : `${error.message || "No se pudo confirmar el cobro."} Reintentá la misma operación.`, true);
        renderDeliveryAccounts();
    } finally {
        deliveryState.paymentBusy = false;
        updateDeliveryControls();
    }
}

function initializeDelivery() {
    if (!currentUser || currentUser.rol !== "BARRA" || !document.getElementById("delivery-panel")) return;
    try {
        restoreDeliveryOperations();
    } catch {
        deliveryState.storageValid = false;
        deliveryMessage("No se pudo recuperar el registro local de operaciones DELIVERY. No envíes nuevos pedidos ni cobros; consultá con el responsable.", true);
        updateDeliveryControls();
        return;
    }
    document.getElementById("delivery-refresh").addEventListener("click", () => loadDeliveryAccounts());
    document.getElementById("delivery-new").addEventListener("click", () => openDeliveryOrder());
    document.getElementById("delivery-add").addEventListener("click", () => openDeliveryOrder(deliveryState.selectedId));
    document.getElementById("delivery-product-add").addEventListener("click", addDeliveryProduct);
    document.getElementById("delivery-order-cancel").addEventListener("click", () => {
        if (!deliveryState.pendingOrder && !deliveryState.orderBusy) {
            document.getElementById("delivery-order").hidden = true;
            updateDeliveryControls();
        }
    });
    document.getElementById("delivery-order-submit").addEventListener("click", submitDeliveryOrder);
    document.getElementById("delivery-payment").addEventListener("submit", submitDeliveryPayment);
    document.getElementById("delivery-payment").addEventListener("keydown", (event) => {
        if (event.key === "Enter" && event.target.tagName === "INPUT") event.preventDefault();
    });
    for (const method of REVENUE_PAYMENT_METHODS) {
        document.getElementById(`delivery-payment-${method.toLowerCase()}`).addEventListener("input", updateDeliveryControls);
    }
    if (deliveryState.pendingOrder) {
        document.getElementById("delivery-order").hidden = false;
        renderDeliveryOrder();
    }
    updateDeliveryControls();
    loadDeliveryAccounts();
}
