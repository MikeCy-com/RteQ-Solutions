const params = new URLSearchParams(window.location.search);
const message = params.get('message');
if (message) document.getElementById('message').textContent = message;

document.getElementById('retry').addEventListener('click', async () => {
  const button = document.getElementById('retry');
  const status = document.getElementById('status');
  button.disabled = true;
  status.textContent = 'Checking connection…';
  try {
    const loaded = await window.rteqPosDesktop.retryConnection();
    status.textContent = loaded ? 'Connecting…' : 'Server configuration is missing or not approved.';
  } catch {
    status.textContent = 'The server is still unavailable. Try again when connected.';
  } finally {
    button.disabled = false;
  }
});
