/* Dashboard logic: poll the JSON API every 5 s and re-render the tables.
 * Plain fetch() + DOM — no framework needed for a dashboard this small. */

const REFRESH_MS = 5000;

/* Prevent HTML injection when rendering user-provided host names. */
function esc(text) {
  const div = document.createElement("div");
  div.textContent = text ?? "";
  return div.innerHTML;
}

function fmtTime(iso) {
  return iso ? new Date(iso).toLocaleTimeString() : "—";
}

async function refreshHosts() {
  const hosts = await (await fetch("/api/hosts")).json();

  const online = hosts.filter((h) => h.status === "online").length;
  document.getElementById("summary").textContent =
    `${online}/${hosts.length} hosts online`;

  const rows = hosts.map((h) => `
    <tr>
      <td><span class="badge ${h.status}">${h.status}</span></td>
      <td>${esc(h.name)}</td>
      <td><code>${esc(h.address)}</code></td>
      <td>${h.latency_ms != null ? h.latency_ms.toFixed(1) + " ms" : "—"}</td>
      <td>${fmtTime(h.last_checked)}</td>
      <td><button class="delete" data-id="${h.id}" title="Remove">✕</button></td>
    </tr>`);
  document.querySelector("#hosts-table tbody").innerHTML = rows.join("");
}

async function refreshAlerts() {
  const alerts = await (await fetch("/api/alerts")).json();
  const list = document.getElementById("alerts-list");
  if (alerts.length === 0) {
    list.innerHTML = '<li class="muted">No alerts yet.</li>';
    return;
  }
  list.innerHTML = alerts
    .map((a) => `<li><time>${fmtTime(a.created_at)}</time>${esc(a.message)}</li>`)
    .join("");
}

async function refresh() {
  try {
    await Promise.all([refreshHosts(), refreshAlerts()]);
  } catch (err) {
    console.error("Refresh failed:", err);
  }
}

/* Add-host form -> POST /api/hosts */
document.getElementById("add-host-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const errorEl = document.getElementById("form-error");
  errorEl.hidden = true;

  const resp = await fetch("/api/hosts", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      name: document.getElementById("host-name").value,
      address: document.getElementById("host-address").value,
    }),
  });

  if (!resp.ok) {
    errorEl.textContent = (await resp.json()).error ?? "Failed to add host";
    errorEl.hidden = false;
    return;
  }
  ev.target.reset();
  refresh();
});

/* Delete buttons (event delegation, rows are re-rendered constantly) */
document.querySelector("#hosts-table tbody").addEventListener("click", async (ev) => {
  const btn = ev.target.closest("button.delete");
  if (!btn) return;
  if (!confirm("Remove this host and all its history?")) return;
  await fetch(`/api/hosts/${btn.dataset.id}`, { method: "DELETE" });
  refresh();
});

refresh();
setInterval(refresh, REFRESH_MS);
