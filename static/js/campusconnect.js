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

  // Keep semester aligned with selected current_year on student form
  const yearSelect = document.getElementById('id_current_year');
  const semesterSelect = document.getElementById('id_semester');
  if (yearSelect && semesterSelect) {
    const syncSemesterToYear = () => {
      const year = parseInt(yearSelect.value, 10);
      if (!year) return;
      const validSem1 = year * 2 - 1;
      const validSem2 = year * 2;
      const currentSem = parseInt(semesterSelect.value, 10);
      if (currentSem !== validSem1 && currentSem !== validSem2) {
        semesterSelect.value = String(validSem1);
      }
    };
    yearSelect.addEventListener('change', syncSemesterToYear);
  }

  // Attendance bulk mark controls and live summary
  const presentBtn = document.getElementById('mark-all-present-btn');
  const absentBtn = document.getElementById('mark-all-absent-btn');
  const summaryEl = document.getElementById('attendance-live-summary');
  const presentRadios = document.querySelectorAll('.attendance-radio-present');
  const absentRadios = document.querySelectorAll('.attendance-radio-absent');

  const updateAttendanceSummary = () => {
    if (!summaryEl || (!presentRadios.length && !absentRadios.length)) return;
    let presentCount = 0;
    let absentCount = 0;
    presentRadios.forEach((r) => {
      if (r.checked) presentCount += 1;
    });
    absentRadios.forEach((r) => {
      if (r.checked) absentCount += 1;
    });
    summaryEl.textContent = `Present: ${presentCount} | Absent: ${absentCount} | Total: ${presentCount + absentCount}`;
  };

  if (presentBtn && absentBtn) {
    presentBtn.addEventListener('click', () => {
      presentRadios.forEach((r) => { r.checked = true; });
      updateAttendanceSummary();
    });
    absentBtn.addEventListener('click', () => {
      absentRadios.forEach((r) => { r.checked = true; });
      updateAttendanceSummary();
    });
  }

  if (presentRadios.length || absentRadios.length) {
    presentRadios.forEach((r) => r.addEventListener('change', updateAttendanceSummary));
    absentRadios.forEach((r) => r.addEventListener('change', updateAttendanceSummary));
    updateAttendanceSummary();
  }

  // Results bulk Pass/Fail controls
  const passBtn = document.getElementById('mark-all-pass-btn');
  const failBtn = document.getElementById('mark-all-fail-btn');
  const passRadios = document.querySelectorAll('.result-radio-pass');
  const failRadios = document.querySelectorAll('.result-radio-fail');
  if (passBtn && failBtn) {
    passBtn.addEventListener('click', () => {
      passRadios.forEach((r) => { r.checked = true; });
    });
    failBtn.addEventListener('click', () => {
      failRadios.forEach((r) => { r.checked = true; });
    });
  }
});
