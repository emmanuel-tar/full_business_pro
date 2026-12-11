(function () {
  const search = document.querySelector('.permission-search');
  if (search) {
    search.addEventListener('input', function () {
      const term = this.value.toLowerCase();
      document.querySelectorAll('.permission-grid label').forEach(function (label) {
        label.classList.toggle('d-none', !label.textContent.toLowerCase().includes(term));
      });
    });
  }
  document.querySelectorAll('.permission-module-toggle').forEach(function (button) {
    button.addEventListener('click', function () {
      const boxes = this.closest('.permission-module').querySelectorAll('input[type="checkbox"]');
      const select = Array.from(boxes).some(function (box) { return !box.checked; });
      boxes.forEach(function (box) { box.checked = select; });
      this.textContent = select ? 'Deselect all' : 'Select all';
    });
  });
})();
