document.addEventListener('DOMContentLoaded', () => {
  const modeRadios = document.querySelectorAll('input[name="activation_mode"]');
  const passwordGroup = document.getElementById('initial-password-group');

  if (modeRadios.length && passwordGroup) {
    const togglePasswordField = () => {
      const selected = document.querySelector('input[name="activation_mode"]:checked');
      if (selected && selected.value === 'PASSWORD') {
        passwordGroup.classList.remove('d-none');
      } else {
        passwordGroup.classList.add('d-none');
      }
    };
    modeRadios.forEach((radio) => radio.addEventListener('change', togglePasswordField));
    togglePasswordField();
  }

  const copyBtn = document.getElementById('copy-activation-link-btn');
  const linkInput = document.getElementById('activation-link-input');
  if (copyBtn && linkInput) {
    copyBtn.addEventListener('click', async () => {
      try {
        await navigator.clipboard.writeText(linkInput.value);
        copyBtn.textContent = 'Copied';
      } catch {
        linkInput.select();
        document.execCommand('copy');
        copyBtn.textContent = 'Copied';
      }
    });
  }
});
