(async () => {
  try {
    const s = await api("/stats");
    $("#sPatients").textContent = s.total_patients; $("#sTotal").textContent = s.total_analyses;
    $("#sDone").textContent = s.completed; $("#sFail").textContent = s.failed;
    $("#recent").innerHTML = s.recent.length ? s.recent.map(a => `<tr>
      <td>#${a.analysis_id}</td><td><a href="/patients/${encodeURIComponent(a.patient_id)}">${esc(a.patient_id)}</a></td>
      <td>${fmtDate(a.analysis_date)}</td><td>${statusBadge(a.status)}</td>
      <td class="text-end"><a class="btn btn-sm btn-outline-primary" href="/reports/${a.analysis_id}">Open</a></td></tr>`).join("")
      : emptyRow(5, "No analyses yet. Start by adding a patient and uploading a CT series.");
  } catch (e) { $("#recent").innerHTML = emptyRow(5, e.message); toast(e.message, "error"); }
  try {
    const h = await api("/health");
    $("#sys").innerHTML = `Database: <strong>${esc(h.database)}</strong><br>Model: <strong>${esc(h.model)}</strong>`;
  } catch (e) { $("#sys").textContent = "System status unavailable."; }
})();
