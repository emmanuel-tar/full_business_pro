(() => {
  const form = document.getElementById('reservation-form');
  if (!form) return;

  const button = document.getElementById('check-availability');
  const message = document.getElementById('availability-message');
  const roomSelect = document.getElementById('id_room');
  const read = (name) => {
    const field = form.querySelector(`[name="${name}"]`);
    return field ? field.value : '';
  };

  button.addEventListener('click', async () => {
    const params = new URLSearchParams({
      property: read('property'),
      check_in: read('check_in'),
      check_out: read('check_out'),
      adults: read('adults') || '1',
      children: read('children') || '0',
      room_type: read('room_type'),
      floor: read('floor'),
    });
    if (!params.get('property') || !params.get('check_in') || !params.get('check_out')) {
      message.textContent = 'Select a property and valid stay dates first.';
      message.className = 'ms-2 small text-danger';
      return;
    }

    button.disabled = true;
    message.textContent = 'Checking live availability…';
    message.className = 'ms-2 small text-muted';
    try {
      const response = await fetch(`${form.dataset.availabilityUrl}?${params}`, {
        headers: { 'X-Requested-With': 'XMLHttpRequest' },
      });
      const result = await response.json();
      if (!response.ok || !result.ok) throw new Error(result.message || 'Availability check failed.');
      const selected = roomSelect.value;
      roomSelect.replaceChildren(new Option('Select an available room', ''));
      result.rooms.forEach((room) => {
        const label = `${room.number} · ${room.room_type} · ${room.floor} · ${room.currency} ${room.rate}/night`;
        roomSelect.add(new Option(label, room.id, false, String(room.id) === selected));
      });
      message.textContent = `${result.rooms.length} available room${result.rooms.length === 1 ? '' : 's'} found.`;
      message.className = 'ms-2 small text-success';
    } catch (error) {
      message.textContent = error.message;
      message.className = 'ms-2 small text-danger';
    } finally {
      button.disabled = false;
    }
  });

  const status = form.querySelector('[name="status"]');
  const roomType = form.querySelector('[name="room_type"]');
  if (status && roomType) {
    const updateWaitlistHint = () => {
      const waitlisted = status.value === 'waitlisted';
      roomType.required = waitlisted && !roomSelect.value;
      roomType.parentElement.classList.toggle('waitlist-room-type', waitlisted);
    };
    status.addEventListener('change', updateWaitlistHint);
    updateWaitlistHint();
  }
})();
