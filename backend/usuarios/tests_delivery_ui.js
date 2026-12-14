"use strict";

const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

function createStorage() {
    const values = new Map();
    return {
        getItem: (key) => values.has(key) ? values.get(key) : null,
        setItem: (key, value) => values.set(key, value),
    };
}

function createApp(storage = createStorage()) {
    class Node {
        constructor() {
            this.children = [];
            this.dataset = {};
            this.value = "";
            this.textContent = "";
            this.hidden = false;
            this.disabled = false;
            this.scrollTop = 0;
            this.classList = { toggle() {} };
        }
        append(...nodes) { this.children.push(...nodes); }
        replaceChildren(...nodes) { this.children = nodes; }
        get childElementCount() { return this.children.length; }
        setAttribute() {}
        addEventListener() {}
        contains() { return false; }
        querySelectorAll() { return []; }
        focus() {}
    }
    const nodes = new Map();
    const document = {
        addEventListener() {},
        createElement() { return new Node(); },
        getElementById(id) {
            if (!nodes.has(id)) nodes.set(id, new Node());
            return nodes.get(id);
        },
    };
    const context = vm.createContext({
        document, sessionStorage: storage, Intl, console,
        window: { confirm: () => true, scrollY: 0, scrollX: 0, scrollTo() {} },
    });
    for (const file of ["app.js", "delivery.js"]) {
        vm.runInContext(readFileSync(path.join(__dirname, "static", "usuarios", file), "utf8"), context);
    }
    document.getElementById("delivery-order").hidden = true;
    document.getElementById("delivery-detail").hidden = true;
    const run = (code) => vm.runInContext(code, context);
    run(`currentUser = { id: 7, rol: "BARRA" };
        generateIdempotencyKey = () => "12345678-1234-4234-8234-123456789abc";`);
    return { context, document, storage, run };
}

function account(status = "RETIRO_HABILITADO") {
    return {
        id: 9, identificacion: "Delivery #9", total: "30.00",
        pedidos: [{
            id: 42, detalles: [{
                producto_nombre: "Pizza", cantidad_vigente: 3, cantidad_pendiente: 0,
                estado_entrega: status, subtotal: "30.00",
            }],
        }],
    };
}

test("crea un delivery con catálogo y evita envíos simultáneos", async () => {
    const app = createApp();
    const requests = [];
    let finish;
    app.context.fetchMock = (url, options) => {
        if (url === "/api/productos/") return Promise.resolve([{ id: 1, nombre: "Pizza", precio: "10.00" }]);
        if (options) {
            requests.push({ url, body: JSON.parse(options.body) });
            return new Promise((resolve) => { finish = resolve; });
        }
        return Promise.resolve([account()]);
    };
    app.run("fetchApi = fetchMock");
    await app.run("openDeliveryOrder()");
    app.document.getElementById("delivery-product").value = "1";
    app.document.getElementById("delivery-quantity").value = "3";
    app.run("addDeliveryProduct()");
    const first = app.run("submitDeliveryOrder()");
    await app.run("submitDeliveryOrder()");
    assert.equal(requests.length, 1);
    assert.equal(requests[0].url, "/api/pedidos/delivery/cuentas/");
    assert.deepEqual(requests[0].body.detalles, [{ producto: 1, cantidad: 3 }]);
    finish({ id: 42, cuenta: 9 });
    await first;
    assert.equal(app.run("deliveryState.selectedId"), 9);
    assert.match(app.document.getElementById("delivery-message").textContent, /Pedido #42/);
    assert.equal(app.document.getElementById("delivery-order").hidden, true);
});

test("reintenta un pedido incierto tras recargar con la misma clave y datos", async () => {
    const storage = createStorage();
    const first = createApp(storage);
    const requests = [];
    first.context.fetchMock = async (url, options) => {
        if (url === "/api/productos/") return [{ id: 1, nombre: "Pizza", precio: "10.00" }];
        requests.push({ url, body: JSON.parse(options.body) });
        throw new Error("Sin conexión");
    };
    first.context.accountData = account();
    first.run("fetchApi = fetchMock; deliveryState.accounts = [accountData]; deliveryState.accountsFresh = true");
    await first.run("openDeliveryOrder(9)");
    first.document.getElementById("delivery-product").value = "1";
    first.document.getElementById("delivery-quantity").value = "2";
    first.run("addDeliveryProduct()");
    await first.run("submitDeliveryOrder()");
    assert.match(first.document.getElementById("delivery-message").textContent, /Reintentá/);

    const resumed = createApp(storage);
    resumed.context.fetchMock = async (url, options) => {
        if (!options) return [account()];
        requests.push({ url, body: JSON.parse(options.body) });
        return { id: 43, cuenta: 9 };
    };
    resumed.run("fetchApi = fetchMock; restoreDeliveryOperations()");
    await resumed.run("submitDeliveryOrder()");
    assert.deepEqual(requests[1], requests[0]);
    assert.equal(requests[0].url, "/api/pedidos/delivery/cuentas/9/pedidos/");
    assert.equal(resumed.run("deliveryState.pendingOrder"), null);
});

test("bloquea pendientes y reintenta cobro dividido incluso si la cuenta desapareció", async () => {
    const storage = createStorage();
    const first = createApp(storage);
    const requests = [];
    first.context.accountData = account("PENDIENTE");
    first.context.fetchMock = async (url, options) => {
        requests.push({ url, body: JSON.parse(options.body) });
        throw new Error("Sin conexión");
    };
    first.run(`fetchApi = fetchMock; deliveryState.accounts = [accountData];
        deliveryState.accountsFresh = true; selectDeliveryAccount(9)`);
    first.document.getElementById("delivery-payment-efectivo").value = "10";
    first.document.getElementById("delivery-payment-transferencia").value = "5";
    first.document.getElementById("delivery-payment-tarjeta").value = "15";
    first.run("updateDeliveryControls()");
    assert.equal(first.document.getElementById("delivery-payment-submit").disabled, true);
    first.context.event = { preventDefault() {} };
    await first.run("submitDeliveryPayment(event)");
    assert.equal(requests.length, 0);

    first.context.accountData.pedidos[0].detalles[0].estado_entrega = "RETIRO_HABILITADO";
    first.run("updateDeliveryControls()");
    assert.equal(first.document.getElementById("delivery-payment-submit").disabled, false);
    await first.run("submitDeliveryPayment(event)");
    assert.equal(requests.length, 1);
    assert.deepEqual(requests[0].body.importes, [
        { medio: "EFECTIVO", importe: "10.00" },
        { medio: "TRANSFERENCIA", importe: "5.00" },
        { medio: "TARJETA", importe: "15.00" },
    ]);

    const resumed = createApp(storage);
    resumed.context.event = { preventDefault() {} };
    resumed.context.fetchMock = async (url, options) => {
        if (!options) return [];
        requests.push({ url, body: JSON.parse(options.body) });
        return { cuenta: 9, total_cobrado: "30.00" };
    };
    resumed.run("fetchApi = fetchMock; restoreDeliveryOperations()");
    await resumed.run("loadDeliveryAccounts()");
    resumed.run("selectDeliveryAccount(9)");
    assert.equal(resumed.document.getElementById("delivery-payment-submit").disabled, false);
    await resumed.run("submitDeliveryPayment(event)");
    assert.deepEqual(requests[1], requests[0]);
    assert.equal(resumed.run("deliveryState.pendingPayments.size"), 0);
    assert.equal(resumed.document.getElementById("delivery-detail").hidden, true);
    assert.match(resumed.document.getElementById("delivery-message").textContent, /cobrado y cerrado/);
});

test("rechazo del servidor conserva cuenta abierta y exige actualizar el consumo", async () => {
    const app = createApp();
    app.context.accountData = account();
    app.context.event = { preventDefault() {} };
    app.context.fetchMock = async () => {
        const error = new Error("Retiro pendiente en el servidor.");
        error.status = 409;
        throw error;
    };
    app.run(`fetchApi = fetchMock; deliveryState.accounts = [accountData];
        deliveryState.accountsFresh = true; selectDeliveryAccount(9)`);
    app.document.getElementById("delivery-payment-efectivo").value = "30";
    await app.run("submitDeliveryPayment(event)");
    assert.equal(app.run("deliveryState.pendingPayments.size"), 0);
    assert.equal(app.run("deliveryState.accountsFresh"), false);
    assert.equal(app.document.getElementById("delivery-payment-submit").disabled, true);
    assert.match(app.document.getElementById("delivery-message").textContent, /Retiro pendiente/);
});

test("no envía operaciones si no puede guardarlas para reintento", async () => {
    const storage = { getItem: () => null, setItem() { throw new Error("Sin almacenamiento"); } };
    const app = createApp(storage);
    app.context.accountData = account();
    app.context.event = { preventDefault() {} };
    app.context.fetchMock = () => { throw new Error("No debe enviar"); };
    app.run(`fetchApi = fetchMock; deliveryState.accounts = [accountData];
        deliveryState.accountsFresh = true; selectDeliveryAccount(9)`);
    app.document.getElementById("delivery-payment-efectivo").value = "30";
    await app.run("submitDeliveryPayment(event)");
    assert.equal(app.run("deliveryState.pendingPayments.size"), 0);
    assert.match(app.document.getElementById("delivery-message").textContent, /no se envió/);
});

test("no duplica un cobro mientras está en curso ni cobra con un pedido en edición", async () => {
    const app = createApp();
    app.context.accountData = account();
    app.context.event = { preventDefault() {} };
    let finish;
    let calls = 0;
    app.context.fetchMock = (url, options) => {
        if (!options) return Promise.resolve([]);
        calls += 1;
        return new Promise((resolve) => { finish = resolve; });
    };
    app.run(`fetchApi = fetchMock; deliveryState.accounts = [accountData];
        deliveryState.accountsFresh = true; selectDeliveryAccount(9)`);
    app.document.getElementById("delivery-payment-efectivo").value = "30";
    app.document.getElementById("delivery-order").hidden = false;
    app.run("updateDeliveryControls()");
    assert.equal(app.document.getElementById("delivery-payment-submit").disabled, true);
    await app.run("submitDeliveryPayment(event)");
    assert.equal(calls, 0);
    app.document.getElementById("delivery-order").hidden = true;
    const first = app.run("submitDeliveryPayment(event)");
    await app.run("submitDeliveryPayment(event)");
    assert.equal(calls, 1);
    assert.equal(app.document.getElementById("delivery-payment-submit").disabled, true);
    finish({ cuenta: 9, total_cobrado: "30.00" });
    await first;
    assert.equal(app.run("deliveryState.pendingPayments.size"), 0);
});

test("no inicializa DELIVERY para otros roles y bloquea un registro local corrupto", () => {
    const app = createApp();
    app.run("currentUser.rol = 'MOZO'; initializeDelivery()");
    assert.equal(app.run("deliveryState.storageValid"), true);
    const storage = createStorage();
    storage.setItem("restaurant:delivery-operations:7", "{incorrecto");
    const blocked = createApp(storage);
    blocked.run("initializeDelivery()");
    assert.equal(blocked.run("deliveryState.storageValid"), false);
    assert.equal(blocked.document.getElementById("delivery-new").disabled, true);
    assert.match(blocked.document.getElementById("delivery-message").textContent, /No se pudo recuperar/);
});
