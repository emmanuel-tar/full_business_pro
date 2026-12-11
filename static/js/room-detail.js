(function () {
  const page = document.getElementById('roomDetailPage');
  const toastElement = document.getElementById('roomDetailToast');
  if (!page || !toastElement) return;

  const toast = new bootstrap.Toast(toastElement);

  function showToast(message, success) {
    toastElement.querySelector('.toast-body').textContent = message;
    toastElement.classList.toggle('text-bg-danger', !success);
    toastElement.classList.toggle('text-bg-success', success);
    toast.show();
  }

  async function submitAction(formOrButton) {
    const form = formOrButton.tagName === 'FORM' ? formOrButton : null;
    const body = form ? new FormData(form) : new FormData();
    const url = form ? form.action : formOrButton.dataset.ajaxAction;

    if (!form && formOrButton.dataset.formField) {
      body.append(formOrButton.dataset.formField, formOrButton.dataset.formValue);
    }

    const response = await fetch(url, {
      method: 'POST',
      headers: {
        'X-CSRFToken': page.dataset.csrf,
        'X-Requested-With': 'XMLHttpRequest'
      },
      body
    });
    const payload = await response.json();
    if (!response.ok || !payload.ok) {
      throw new Error(payload.message || 'Operation failed.');
    }
    showToast(payload.message, true);
    setTimeout(() => window.location.reload(), 700);
  }

  page.querySelectorAll('[data-toggle-extension]').forEach(function (button) {
    button.addEventListener('click', function () {
      page.querySelector('[data-extension-form]').classList.toggle('d-none');
    });
  });

  page.querySelectorAll('[data-toggle-maintenance]').forEach(function (button) {
    button.addEventListener('click', function () {
      page.querySelector('[data-maintenance-form]').classList.toggle('d-none');
    });
  });

  page.querySelectorAll('[data-ajax-action]').forEach(function (button) {
    button.addEventListener('click', async function () {
      if (button.dataset.confirm && !window.confirm(button.dataset.confirm)) return;
      try {
        await submitAction(button);
      } catch (error) {
        showToast(error.message, false);
      }
    });
  });

  page.querySelectorAll(
    '[data-extension-form], [data-maintenance-form], [data-maintenance-update-form]'
  ).forEach(function (form) {
    form.addEventListener('submit', async function (event) {
      event.preventDefault();
      try {
        await submitAction(form);
      } catch (error) {
        showToast(error.message, false);
      }
    });
  });
})();
