(function () {
  const input = document.querySelector('input[type="file"][name="image"]');
  const preview = document.getElementById('roomImagePreview');
  if (!input || !preview) return;

  input.addEventListener('change', function () {
    const file = this.files && this.files[0];
    if (!file) {
      preview.classList.add('d-none');
      return;
    }
    const reader = new FileReader();
    reader.addEventListener('load', function () {
      preview.querySelector('img').src = reader.result;
      preview.classList.remove('d-none');
    });
    reader.readAsDataURL(file);
  });
})();
