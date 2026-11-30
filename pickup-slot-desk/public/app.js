const elements = Object.fromEntries(
  ["schedule-date", "schedule-status", "booking-form", "window-inputs", "slot-list", "availability",
    "order", "items", "current", "selected", "refresh", "save", "release", "retry", "action-status"]
    .map((id) => [id, document.getElementById(id)]),
);

const recoveryKey = "pickup-desk.pending";
const dateFormat = new Intl.DateTimeFormat("en", { dateStyle: "full", timeZone: "UTC" });
const conflicts = {
  stale_order: "This order changed in another tab. Review its current booking and choose a window again.",
  slot_full: "That window just filled up. Choose another window and try again.",
  key_reused: "This request ID was already used. Review the schedule and try again.",
  unknown_order: "The order is unavailable. Choose another order.",
  unknown_slot: "The window is unavailable. Choose another window.",
};

let board;
let orderId;
let slotId = null;
let pending = readPending();
let loading = false;
let sending = false;

function readPending() {
  try {
    const saved = JSON.parse(sessionStorage.getItem(recoveryKey));
    if (/^PK-\d{4}$/.test(saved?.orderId) && typeof saved.key === "string" &&
        Number.isSafeInteger(saved.version) && (saved.slotId === null || typeof saved.slotId === "string")) {
      return saved;
    }
  } catch {
    // Some browser settings disable session storage. Retries still work within the page.
  }
  return null;
}

function setPending(change) {
  pending = change;
  try {
    if (change) sessionStorage.setItem(recoveryKey, JSON.stringify(change));
    else sessionStorage.removeItem(recoveryKey);
  } catch {
    // Keep the in-memory request for retries in this tab.
  }
}

function currentOrder() {
  return board?.orders.find((order) => order.id === orderId);
}

function findSlot(id) {
  return board?.slots.find((slot) => slot.id === id);
}

function windowLabel(slot) {
  return `${slot.start}–${slot.end}`;
}

function canSelect(slot, order) {
  return slot && order && (slot.booked < slot.capacity || order.slotId === slot.id);
}

function notice(element, message, tone = "") {
  element.className = `notice ${tone}`;
  element.textContent = message;
  element.hidden = message.length === 0;
}

function drawControls() {
  const order = currentOrder();
  const current = findSlot(order?.slotId);
  const selected = findSlot(slotId);
  const locked = loading || sending || pending !== null;

  elements.refresh.disabled = loading || sending;
  elements.order.disabled = locked || !order;
  elements["window-inputs"].disabled = locked || !order;
  elements.items.textContent = order?.items ?? "—";
  elements.current.textContent = current ? windowLabel(current) : order ? "Unscheduled" : "—";
  elements.selected.textContent = selected ? windowLabel(selected) : "—";
  elements.save.textContent = current ? "Move booking" : "Reserve window";
  elements.save.disabled = locked || !canSelect(selected, order) || current?.id === selected.id;
  elements.release.hidden = !current || Boolean(pending);
  elements.release.disabled = locked;
  elements.retry.hidden = !pending;
  elements.retry.disabled = loading || sending;
}

function drawWindows() {
  const order = currentOrder();
  const rows = board.slots.map((slot) => {
    const row = document.createElement("li");
    const label = document.createElement("label");
    label.className = "slot";

    const input = document.createElement("input");
    input.type = "radio";
    input.name = "pickup-window";
    input.value = slot.id;
    input.checked = slot.id === slotId;
    input.disabled = !canSelect(slot, order);

    const time = document.createElement("span");
    time.className = "slot-time";
    time.textContent = windowLabel(slot);

    const occupancy = document.createElement("span");
    occupancy.className = "occupancy";
    const count = document.createElement("span");
    count.textContent = `${slot.booked} of ${slot.capacity} booked`;
    const meter = document.createElement("meter");
    meter.max = slot.capacity;
    meter.value = slot.booked;
    meter.setAttribute("aria-hidden", "true");
    occupancy.append(count, meter);

    const status = document.createElement("span");
    status.className = "slot-status";
    const left = slot.capacity - slot.booked;
    status.textContent = order?.slotId === slot.id ? "Current" : left === 0 ? "Full" : `${left} left`;

    label.append(input, time, occupancy, status);
    row.append(label);
    return row;
  });
  elements["slot-list"].replaceChildren(...rows);
}

function showBoard(next, { resetChoice = false } = {}) {
  const previous = currentOrder();
  board = next;
  orderId = pending?.orderId ?? orderId;
  if (!currentOrder()) orderId = board.orders[0]?.id;
  const order = currentOrder();
  if (pending && pending.orderId === order?.id) {
    slotId = pending.slotId;
  } else if (resetChoice || previous?.id !== order?.id || previous?.version !== order?.version ||
      (slotId !== null && !canSelect(findSlot(slotId), order))) {
    slotId = order?.slotId ?? null;
  }

  elements["schedule-date"].dateTime = board.date;
  elements["schedule-date"].textContent = dateFormat.format(new Date(`${board.date}T00:00:00Z`));
  elements["schedule-date"].hidden = false;
  const capacity = board.slots.reduce((total, slot) => total + slot.capacity, 0);
  const booked = board.slots.reduce((total, slot) => total + slot.booked, 0);
  elements.availability.textContent = `${booked} booked · ${capacity - booked} available`;
  elements.availability.hidden = false;

  const options = board.orders.map((order) => new Option(`${order.id} · ${order.customer}`, order.id));
  elements.order.replaceChildren(...options);
  elements.order.value = orderId ?? "";
  drawWindows();
  drawControls();
}

function isBoard(value) {
  return typeof value?.date === "string" && /^\d{4}-\d{2}-\d{2}$/.test(value.date) &&
    Number.isFinite(Date.parse(value.date)) &&
    Array.isArray(value.slots) && value.slots.every((slot) =>
      typeof slot?.id === "string" && typeof slot.start === "string" && typeof slot.end === "string" &&
      Number.isSafeInteger(slot.capacity) && slot.capacity > 0 &&
      Number.isSafeInteger(slot.booked) && slot.booked >= 0 && slot.booked <= slot.capacity) &&
    Array.isArray(value.orders) && value.orders.every((order) =>
      typeof order?.id === "string" && typeof order.customer === "string" &&
      (order.slotId === null || typeof order.slotId === "string") &&
      Number.isSafeInteger(order.version) && Number.isSafeInteger(order.items));
}

async function request(path, options = {}) {
  const response = await fetch(path, { signal: AbortSignal.timeout(5000), ...options });
  return { status: response.status, data: await response.json() };
}

async function loadBoard() {
  loading = true;
  notice(elements["schedule-status"], "Loading schedule…");
  drawControls();
  try {
    const { status, data } = await request("/api/board");
    if (status !== 200 || !isBoard(data)) throw new Error("Could not load schedule");
    showBoard(data);
    notice(elements["schedule-status"], board.slots.length ? "" : "There are no pickup windows for this day.");
  } catch {
    const message = board ? "Could not refresh. The last loaded schedule is shown." :
      "Could not load the schedule. Use Refresh schedule to try again.";
    notice(elements["schedule-status"], message, "error");
  } finally {
    loading = false;
    drawControls();
  }
}

function startChange(nextSlotId) {
  const order = currentOrder();
  if (loading || pending || !order || order.slotId === nextSlotId) return;
  setPending({ orderId: order.id, slotId: nextSlotId, version: order.version, key: crypto.randomUUID() });
  sendChange();
}

async function sendChange() {
  if (!pending || loading || sending) return;
  const change = pending;
  sending = true;
  notice(elements["action-status"], "Saving change…");
  drawControls();
  try {
    const { status, data } = await request(`/api/orders/${change.orderId}/pickup`, {
      method: "PUT",
      headers: { "Content-Type": "application/json", "Idempotency-Key": change.key },
      body: JSON.stringify({ slotId: change.slotId, version: change.version }),
    });

    if ([400, 411, 413, 415].includes(status) && data?.error === "invalid_request") {
      setPending(null);
      notice(elements["action-status"], "The request was rejected. Check the selection and try again.", "error");
      return;
    }

    const saved = status === 200 && data?.outcome === "saved" && Number.isSafeInteger(data.appliedVersion);
    const conflict = [404, 409].includes(status) && Object.hasOwn(conflicts, data?.outcome);
    if ((!saved && !conflict) || !isBoard(data.board)) throw new Error("Unconfirmed change");

    setPending(null);
    orderId = change.orderId;
    showBoard(data.board, { resetChoice: true });
    if (conflict) {
      notice(elements["action-status"], conflicts[data.outcome], "error");
    } else {
      const message = currentOrder()?.version !== data.appliedVersion
        ? "The earlier change was saved. This order has since changed."
        : change.slotId === null ? "Booking released." : "Pickup window saved.";
      notice(elements["action-status"], message, "success");
    }
  } catch {
    notice(elements["action-status"], "Could not confirm the change. Use Retry change to check or save it safely.", "error");
  } finally {
    sending = false;
    drawControls();
  }
}

elements.refresh.addEventListener("click", loadBoard);
elements.order.addEventListener("change", () => {
  orderId = elements.order.value;
  slotId = currentOrder()?.slotId ?? null;
  notice(elements["action-status"], "");
  drawWindows();
  drawControls();
});
elements["slot-list"].addEventListener("change", (event) => {
  slotId = event.target.value;
  notice(elements["action-status"], "");
  drawControls();
});
elements["booking-form"].addEventListener("submit", (event) => {
  event.preventDefault();
  if (canSelect(findSlot(slotId), currentOrder())) startChange(slotId);
});
elements.release.addEventListener("click", () => startChange(null));
elements.retry.addEventListener("click", sendChange);

if (pending) notice(elements["action-status"], "An earlier change needs confirmation. Use Retry change to check it.");
loadBoard();
