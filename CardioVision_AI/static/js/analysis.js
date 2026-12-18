let files = [];
const MAX = window.MAX_MB * 1024 * 1024;
const err = (m) => { const b = $("#err"); b.textContent = m; b.classList.toggle("d-none", !m); if (m) b.scrollIntoView({ block: "nearest" }); };

function setFiles(list) {
  files = Array.from(list).filter(f => !f.name.startsWith(".") && f.name !== "DICOMDIR");
  const bytes = files.reduce((s, f) => s + f.size, 0);
  $("#fileSummary").textContent = files.length ? `${files.length} file(s), ${(bytes / 1048576).toFixed(1)} MB` : "No files selected.";
  $("#fileList").innerHTML = files.slice(0, 40).map(f => esc(f.webkitRelativePath || f.name)).join("<br>") + (files.length > 40 ? `<br>... and ${files.length - 40} more` : "");
}
const drop = $("#drop");
drop.onclick = () => $("#fileIn").click();
drop.onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); $("#fileIn").click(); } };
$("#fileIn").onchange = (e) => setFiles(e.target.files);
$("#pickDir").onclick = () => $("#dirIn").click();
$("#dirIn").onchange = (e) => setFiles(e.target.files);
$("#clearBtn").onclick = () => { $("#fileIn").value = ""; $("#dirIn").value = ""; setFiles([]); };
["dragenter", "dragover"].forEach(ev => drop.addEventListener(ev, e => { e.preventDefault(); drop.classList.add("drag"); }));
["dragleave", "drop"].forEach(ev => drop.addEventListener(ev, e => { e.preventDefault(); drop.classList.remove("drag"); }));
drop.addEventListener("drop", e => setFiles(e.dataTransfer.files));

(async () => {
  try {
    const d = await api("/patients"), pre = new URLSearchParams(location.search).get("patient");
    $("#patient").innerHTML = '<option value="">Select a patient</option>' +
      d.patients.map(p => `<option value="${esc(p.patient_id)}" ${p.patient_id === pre ? "selected" : ""}>${esc(p.patient_id)} - ${esc(p.name)}</option>`).join("");
  } catch (e) { err(e.message); }
})();

$("#runBtn").onclick = async () => {
  err("");
  const pid = $("#patient").value, thr = parseFloat($("#thr").value);
  if (!pid) return err("Select a patient.");
  if (!files.length) return err("Select a ZIP archive, DICOM files or a DICOM folder.");
  if (isNaN(thr) || thr < 0 || thr > 1) return err("Threshold must be between 0 and 1.");
  if (files.reduce((s, f) => s + f.size, 0) > MAX) return err(`Upload exceeds the ${window.MAX_MB} MB limit. Compress or reduce the series.`);

  const fd = new FormData(); fd.append("patient_id", pid); fd.append("threshold", thr);
  files.forEach((f, i) => fd.append("files", f, f.name || `slice_${i}`));
  $("#overlay").classList.add("show"); $("#runBtn").disabled = true;
  $("#status").innerHTML = '<span class="badge-status badge-processing">processing</span> Uploading and analysing...';
  $("#result").innerHTML = "";
  try {
    const d = await api("/predict", { method: "POST", body: fd }), a = d.analysis, s = a.result_stats || {}, i = a.image_info || {};
    $("#status").innerHTML = `<span class="badge-status badge-completed">completed</span> Analysis #${a.analysis_id} finished.`;
    $("#result").innerHTML = `
      <dl class="kv"><dt>Slices</dt><dd>${i.number_of_slices}</dd><dt>Dimensions (x, y, z)</dt><dd>${esc((i.dimensions_xyz || []).join(" x "))}</dd>
      <dt>Spacing (mm)</dt><dd>${esc((i.spacing_mm_xyz || []).join(" x "))}</dd><dt>Intensity range</dt><dd>${i.intensity_min} to ${i.intensity_max}</dd>
      <dt>Processing time</dt><dd>${s.processing_seconds} s</dd></dl>
      <div class="d-flex gap-2 mt-3"><a class="btn btn-primary" href="/reports/${a.analysis_id}">View results</a>
      <a class="btn btn-outline-primary" href="/api/analysis-history/${a.analysis_id}/download">Download NIfTI</a></div>`;
    toast("Segmentation completed.", "success");
  } catch (e) {
    $("#status").innerHTML = '<span class="badge-status badge-failed">failed</span> The analysis did not complete.';
    err(e.message);
    if (e.data && e.data.analysis) $("#result").innerHTML = `<p class="small text-muted">Saved as failed analysis #${e.data.analysis.analysis_id}.</p>`;
  } finally { $("#overlay").classList.remove("show"); $("#runBtn").disabled = false; }
};
