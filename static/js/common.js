/* Shared helpers */
async function postJSON(url, data) {
  const token = document.querySelector('meta[name="csrf-token"]').content;
  const res = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-CSRFToken': token },
    body: JSON.stringify(data)
  });
  let body = {};
  try { body = await res.json(); } catch (e) { /* non-JSON error page */ }
  return { ok: res.ok, status: res.status, body };
}

function showMessage(el, kind, text) {
  el.className = 'alert alert-' + kind + ' mt-4';
  el.textContent = text;
  el.classList.remove('d-none');
  el.scrollIntoView({ behavior: 'smooth', block: 'center' });
  el.focus();
}

function errorText(res) {
  if (res.status === 429) return 'Too many attempts. Please wait a while and try again.';
  if (res.body && res.body.message) return res.body.message;
  return 'Something went wrong. Please try again, or contact the research team.';
}
