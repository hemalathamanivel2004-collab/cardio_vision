let patients = [], delId = null;
const pModal = new bootstrap.Modal("#pModal"), dModal = new bootstrap.Modal("#dModal");

async function load() {
  try {
    const d = await api("/patients?q=" + encodeURIComponent($("#q").value.trim()));
    patients = d.patients;
    $("#rows").innerHTML = patients.length ? patients.map(p => `<tr>
      <td><a href="/patients/${encodeURIComponent(p.patient_id)}">${esc(p.patient_id)}</a></td><td>${esc(p.name)}</td><td>${p.age}</td>
      <td>${esc(p.gender)}</td><td>${p.analysis_count}</td><td>${fmtDate(p.created_at)}</td>
      <td class="text-end text-nowrap">
        <a class="btn btn-sm btn-outline-teal btn-teal" href="/analysis?patient=${encodeURIComponent(p.patient_id)}">Analyse</a>
        <button class="btn btn-sm btn-outline-primary" data-edit="${esc(p.patient_id)}">Edit</button>
        <button class="btn btn-sm btn-outline-danger" data-del="${esc(p.patient_id)}">Delete</button></td></tr>`).join("")
      : emptyRow(7, $("#q").value ? "No patients match your search." : "No patients yet. Select Add patient to register one.");
  } catch (e) { $("#rows").innerHTML = emptyRow(7, e.message); }
}
function openForm(p) {
  $("#pErr").classList.add("d-none");
  $("#pTitle").textContent = p ? "Edit patient" : "Add patient";
  $("#editId").value = p ? p.patient_id : "";
  $("#pName").value = p ? p.name : ""; $("#pAge").value = p ? p.age : ""; $("#pGender").value = p ? p.gender : "";
  $("#pPid").value = ""; $("#pidWrap").classList.toggle("d-none", !!p);
  pModal.show();
}
$("#addBtn").onclick = () => openForm(null);
let t; $("#q").addEventListener("input", () => { clearTimeout(t); t = setTimeout(load, 250); });
$("#rows").addEventListener("click", (e) => {
  const ed = e.target.closest("[data-edit]"), dl = e.target.closest("[data-del]");
  if (ed) openForm(patients.find(p => p.patient_id === ed.dataset.edit));
  if (dl) { delId = dl.dataset.del; const p = patients.find(x => x.patient_id === delId);
    $("#dText").textContent = `Delete ${p.name} (${p.patient_id})?`; dModal.show(); }
});
$("#saveBtn").onclick = async () => {
  const body = { name: $("#pName").value.trim(), age: $("#pAge").value, gender: $("#pGender").value, patient_id: $("#pPid").value.trim() };
  const id = $("#editId").value;
  try {
    await api(id ? `/patients/${encodeURIComponent(id)}` : "/patients", jsonOpts(id ? "PUT" : "POST", body));
    pModal.hide(); toast(id ? "Patient updated." : "Patient added.", "success"); load();
  } catch (e) { const b = $("#pErr"); b.textContent = e.message; b.classList.remove("d-none"); }
};
$("#confirmDel").onclick = async () => {
  try { await api(`/patients/${encodeURIComponent(delId)}`, { method: "DELETE" }); dModal.hide(); toast("Patient deleted.", "success"); load(); }
  catch (e) { toast(e.message, "error"); }
};
load();
