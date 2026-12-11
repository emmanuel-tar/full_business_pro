(function () {
  const search = document.querySelector('.permission-search');
  if (!search) return;
  search.addEventListener('input', function () {
    const term = this.value.toLowerCase();
    document.querySelectorAll('.permission-grid label').forEach(function (label) {
      label.classList.toggle('d-none', !label.textContent.toLowerCase().includes(term));
    });
  });
})();
