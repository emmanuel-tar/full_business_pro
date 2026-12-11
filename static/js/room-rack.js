(function () {
  const root = document.getElementById('roomRackRoot');
  const detailPanel = document.getElementById('roomDetailPanel');
  const detailContent = document.getElementById('roomDetailContent');
  const toastElement = document.getElementById('roomRackToast');
  const toast = new bootstrap.Toast(toastElement);

  function showToast(message, success) {
    toastElement.querySelector('.toast-body').textContent = message;
    toastElement.classList.toggle('text-bg-danger', !success);
    toastElement.classList.toggle('text-bg-success', success);
    toast.show();
  }

  async function loadDetails(url) {
    detailContent.innerHTML = '<div class="text-center py-5"><div class="spinner-border text-primary"></div></div>';
    bootstrap.Offcanvas.getOrCreateInstance(detailPanel).show();
    try {
      const response = await fetch(url, {headers: {'X-Requested-With': 'XMLHttpRequest'}});
      if (!response.ok) throw new Error('Unable to load room details.');
      detailContent.innerHTML = await response.text();
      bindDetailActions();
    } catch (error) {
      detailContent.innerHTML = '<div class="alert alert-danger">Unable to load room details.</div>';
    }
  }

  async function submitAction(formOrButton) {
    const form = formOrButton.tagName === 'FORM' ? formOrButton : null;
    const url = form ? form.action : formOrButton.dataset.ajaxAction;
    const body = form ? new FormData(form) : new FormData();
    if (!form && formOrButton.dataset.formField) {
      body.append(formOrButton.dataset.formField, formOrButton.dataset.formValue);
    }
    const response = await fetch(url, {
      method: 'POST',
      headers: {
        'X-CSRFToken': root.dataset.csrf,
        'X-Requested-With': 'XMLHttpRequest'
      },
      body
    });
    const payload = await response.json();
    if (!response.ok || !payload.ok) throw new Error(payload.message || 'Operation failed.');
    showToast(payload.message, true);
    setTimeout(() => window.location.reload(), 700);
  }

  function bindDetailActions() {
    detailContent.querySelectorAll('[data-toggle-extension]').forEach(button => {
      button.addEventListener('click', () => {
        detailContent.querySelector('[data-extension-form]').classList.toggle('d-none');
      });
    });
    detailContent.querySelectorAll('[data-toggle-maintenance]').forEach(button => {
      button.addEventListener('click', () => {
        detailContent.querySelector('[data-maintenance-form]').classList.toggle('d-none');
      });
    });
    detailContent.querySelectorAll('[data-ajax-action]').forEach(button => {
      button.addEventListener('click', async () => {
        if (button.dataset.confirm && !window.confirm(button.dataset.confirm)) return;
        try {
          await submitAction(button);
        } catch (error) {
          showToast(error.message, false);
        }
      });
    });
    detailContent.querySelectorAll('[data-extension-form], [data-maintenance-form], [data-maintenance-update-form]').forEach(form => {
      form.addEventListener('submit', async event => {
        event.preventDefault();
        try {
          await submitAction(form);
        } catch (error) {
          showToast(error.message, false);
        }
      });
    });
  }

  document.querySelectorAll('[data-room-detail]').forEach(card => {
    card.addEventListener('click', () => loadDetails(card.dataset.roomDetail));
  });

  const savedView = localStorage.getItem('roomRackView') || 'grid';
  function setView(view) {
    document.querySelectorAll('.room-grid').forEach(grid => grid.classList.toggle('list-view', view === 'list'));
    document.querySelectorAll('[data-view]').forEach(button => button.classList.toggle('active', button.dataset.view === view));
    localStorage.setItem('roomRackView', view);
  }
  document.querySelectorAll('[data-view]').forEach(button => {
    button.addEventListener('click', () => setView(button.dataset.view));
  });
  setView(savedView);
})();
