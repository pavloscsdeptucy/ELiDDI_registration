/* Account page: request a link, update details, request a new code */
const message = document.getElementById('formMessage');
const networkError = 'We could not reach the server. Please try again.';

const linkForm = document.getElementById('linkForm');
if (linkForm) {
  linkForm.addEventListener('submit', async (e) => {
    e.preventDefault();
    if (!linkForm.reportValidity()) return;
    const btn = linkForm.querySelector('button[type=submit]');
    btn.disabled = true;
    try {
      const res = await postJSON('/api/account/link', { email: linkForm.email.value.trim() });
      if (res.ok) {
        showMessage(message, 'success', 'If this email address is registered, we have sent a secure link to it. The link is valid for 30 minutes.');
      } else {
        btn.disabled = false;
        showMessage(message, 'danger', errorText(res));
      }
    } catch (err) {
      btn.disabled = false;
      showMessage(message, 'danger', networkError);
    }
  });
}

const detailsForm = document.getElementById('detailsForm');
if (detailsForm) {
  detailsForm.addEventListener('submit', async (e) => {
    e.preventDefault();
    if (!detailsForm.reportValidity()) return;
    try {
      const res = await postJSON('/api/account/update', {
        firstName: detailsForm.firstName.value.trim(),
        surname: detailsForm.surname.value.trim(),
        email: detailsForm.email.value.trim()
      });
      if (res.status === 401) { window.location.reload(); return; }
      showMessage(message, res.ok ? 'success' : 'danger',
        res.ok ? 'Your details have been updated. We have sent you a confirmation email.' : errorText(res));
    } catch (err) {
      showMessage(message, 'danger', networkError);
    }
  });

  document.getElementById('reissueButton').addEventListener('click', async (e) => {
    if (!confirm('Your old login code will stop working. Send a new code to your registered email address?')) return;
    e.target.disabled = true;
    try {
      const res = await postJSON('/api/account/reissue', {});
      if (res.status === 401) { window.location.reload(); return; }
      showMessage(message, res.ok ? 'success' : 'danger',
        res.ok ? 'A new login code has been sent to your email. Your previous code no longer works.' : errorText(res));
    } catch (err) {
      showMessage(message, 'danger', networkError);
    }
    e.target.disabled = false;
  });

  document.getElementById('logoutButton').addEventListener('click', async () => {
    await postJSON('/api/account/logout', {});
    window.location.reload();
  });
}
