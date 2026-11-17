const body = document.getElementById("users-body");
const emptyMsg = document.getElementById("users-empty");
const tabs = document.querySelectorAll("#status-tabs .tab");
const myId = Number(document.getElementById("users-table").dataset.me);
let currentStatus = "";

function statusBadge(status) {
  return el("span", { class: `badge badge-${status}`, text: status });
}

function resetButton(user) {
  return el("button", { class: "btn btn-sm", type: "button", text: "Reset password", onclick: () => openReset(user) });
}

function actionButtons(user) {
  if (user.id === myId) return el("span", { class: "muted small", text: "You" });
  if (user.is_admin) {
    return el("div", { class: "actions" }, el("span", { class: "muted small", text: "Administrator" }), resetButton(user));
  }
  const wrap = el("div", { class: "actions" });
  if (user.status !== "approved") {
    wrap.append(el("button", { class: "btn btn-sm btn-primary", type: "button", text: "Approve", onclick: () => setStatus(user, "approve") }));
  }
  if (user.status !== "rejected") {
    wrap.append(el("button", { class: "btn btn-sm btn-danger", type: "button", text: "Reject", onclick: () => setStatus(user, "reject") }));
  }
  if (user.status === "approved") wrap.append(resetButton(user));
  return wrap;
}

async function setStatus(user, action) {
  if (action === "reject" && user.status === "approved"
      && !confirm(`Revoke access for ${user.email}? They will be signed out immediately.`)) return;
  try {
    await api(`/api/admin/users/${user.id}/${action}`, { method: "POST" });
    toast(`${user.email} ${action === "approve" ? "approved" : "rejected"}`, "success");
    refresh();
  } catch (err) {
    toast(err.message, "error");
  }
}

async function loadCounts() {
  const users = await api("/api/admin/users");
  for (const s of ["pending", "approved", "rejected"]) {
    const n = users.filter((u) => u.status === s).length;
    document.querySelector(`[data-count="${s}"]`).textContent = n ? `(${n})` : "";
  }
}

function nameCell(u) {
  const cell = [u.full_name || el("span", { class: "muted", text: "Not set up yet" })];
  if (u.full_name && u.needs_setup) cell.push(" ", el("span", { class: "badge badge-pending", text: "temporary password" }));
  if (u.reset_requested_at) {
    const badge = el("span", { class: "badge badge-rejected", text: "reset requested" });
    badge.title = `Asked for a password reset on ${new Date(u.reset_requested_at).toLocaleString()}`;
    cell.push(" ", badge);
  }
  return el("span", {}, ...cell);
}

async function loadUsers() {
  const qs = currentStatus ? `?status=${currentStatus}` : "";
  const users = await api(`/api/admin/users${qs}`);
  body.replaceChildren(...users.map((u) => el("tr", {},
    el("td", {}, nameCell(u)),
    el("td", { text: u.email }),
    el("td", {}, statusBadge(u.status)),
    el("td", { class: "small time-cell" }, timeEl(u.created_at)),
    el("td", { class: "small time-cell" }, timeEl(u.reviewed_at)),
    el("td", { class: "right" }, actionButtons(u)),
  )));
  emptyMsg.hidden = users.length > 0;
}

function refresh() {
  Promise.all([loadUsers(), loadCounts()]).catch((err) => toast(err.message, "error"));
}

tabs.forEach((t) => t.addEventListener("click", () => {
  currentStatus = t.dataset.status;
  tabs.forEach((x) => x.classList.toggle("active", x === t));
  refresh();
}));

refresh();

// ---------- add user ----------
const addModal = document.getElementById("add-user-modal");
const addForm = document.getElementById("add-user-form");

document.getElementById("add-user-btn").addEventListener("click", () => {
  addForm.reset();
  showFormMessage(addForm, ".form-error", "");
  addModal.showModal();
});
addModal.querySelectorAll("[data-close]").forEach((b) => b.addEventListener("click", () => addModal.close()));

addForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  showFormMessage(addForm, ".form-error", "");
  const fd = new FormData(addForm);
  if (fd.get("password") !== fd.get("confirm")) {
    showFormMessage(addForm, ".form-error", "Passwords do not match.");
    return;
  }
  const btn = addForm.querySelector("button[type=submit]");
  btn.disabled = true;
  try {
    const user = await api("/api/admin/users", { method: "POST", body: { email: fd.get("email"), password: fd.get("password") } });
    addModal.close();
    toast(`Added ${user.email}. They can sign in now with the password you set.`, "success");
    refresh();
  } catch (err) {
    showFormMessage(addForm, ".form-error", err.message);
  } finally {
    btn.disabled = false;
  }
});

// ---------- reset password ----------
const resetModal = document.getElementById("reset-modal");
const resetForm = document.getElementById("reset-form");
let resetTarget = null;

function openReset(user) {
  resetTarget = user;
  resetForm.reset();
  showFormMessage(resetForm, ".form-error", "");
  document.getElementById("reset-email").textContent = user.email;
  resetModal.showModal();
}
resetModal.querySelectorAll("[data-close]").forEach((b) => b.addEventListener("click", () => resetModal.close()));

resetForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  showFormMessage(resetForm, ".form-error", "");
  const fd = new FormData(resetForm);
  if (fd.get("password") !== fd.get("confirm")) {
    showFormMessage(resetForm, ".form-error", "Passwords do not match.");
    return;
  }
  const btn = resetForm.querySelector("button[type=submit]");
  btn.disabled = true;
  try {
    await api(`/api/admin/users/${resetTarget.id}/password`, { method: "POST", body: { password: fd.get("password") } });
    resetModal.close();
    toast(`Password reset for ${resetTarget.email}. Give them the temporary password.`, "success");
    refresh();
  } catch (err) {
    showFormMessage(resetForm, ".form-error", err.message);
  } finally {
    btn.disabled = false;
  }
});
