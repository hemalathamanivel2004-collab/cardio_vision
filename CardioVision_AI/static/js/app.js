/* Shared helpers */
const $ = (s, r = document) => r.querySelector(s);
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmtDate = (iso) => iso ? new Date(iso).toLocaleString([], { dateStyle: "medium", timeStyle: "short" }) : "-";

function toast(msg, type = "info") {
  const el = document.createElement("div");
  el.className = `toast-msg ${type}`; el.textContent = msg;
  $("#toasts").appendChild(el);
  setTimeout(() => el.remove(), 5000);
}

async function api(path, opts = {}) {
  let res;
  try { res = await fetch("/api" + path, opts); }
  catch (e) { throw new Error("Cannot reach the server. Check your connection and try again."); }
  let data = null;
  try { data = await res.json(); } catch (e) { /* non-JSON */ }
  if (!res.ok || (data && data.success === false)) {
    const detail = data && data.details ? " " + data.details.join(" ") : "";
    const err = new Error(((data && data.error) || `Request failed (${res.status})`) + detail);
    err.data = data; err.status = res.status; throw err;
  }
  return data;
}
const jsonOpts = (method, body) => ({ method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

function statusBadge(s) { return `<span class="badge-status badge-${esc(s)}">${esc(s)}</span>`; }
function emptyRow(cols, text) { return `<tr><td colspan="${cols}" class="empty">${esc(text)}</td></tr>`; }

document.addEventListener("DOMContentLoaded", () => {
  const btn = $("#menuBtn"), sb = $("#sidebar");
  if (btn) btn.addEventListener("click", () => sb.classList.toggle("open"));
  document.addEventListener("click", (e) => {
    if (sb.classList.contains("open") && !sb.contains(e.target) && e.target !== btn) sb.classList.remove("open");
  });
});
