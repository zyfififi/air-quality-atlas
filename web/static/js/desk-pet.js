/* Move the local desk pet without changing the guide's click or keyboard activation. */
(function () {
  const pet = document.getElementById('mascotLaunch');
  const space = document.getElementById('mascotSpace');
  if (!pet || !space) return;

  const key = 'aq-atlas-pet-position-v1';
  const bound = (value, max) => Math.max(0, Math.min(max, value));
  let position = null, drag = null, suppressClick = false;
  try {
    const saved = JSON.parse(sessionStorage.getItem(key));
    if (saved && Number.isFinite(saved.x) && Number.isFinite(saved.y)) {
      position = {x: bound(saved.x, 1), y: bound(saved.y, 1)};
    }
  } catch (_) { /* Still movable if browser storage is disabled. */ }

  const limits = () => ({x: Math.max(0, space.clientWidth - pet.offsetWidth), y: Math.max(0, space.clientHeight - pet.offsetHeight)});
  function place() {
    if (!position) {
      pet.style.removeProperty('inset');
    } else {
      const edge = limits();
      pet.style.inset = `${position.y * edge.y}px auto auto ${position.x * edge.x}px`;
    }
    pet.dispatchEvent(new Event('atlas:pet-position'));
  }
  function move(x, y) {
    const edge = limits();
    position = {x: edge.x ? bound(x, edge.x) / edge.x : 1, y: edge.y ? bound(y, edge.y) / edge.y : 1};
    place();
  }
  function save() {
    try {
      if (position) sessionStorage.setItem(key, JSON.stringify(position));
      else sessionStorage.removeItem(key);
    } catch (_) { /* Position remains available in the current page. */ }
  }

  pet.addEventListener('pointerdown', event => {
    if (!event.isPrimary || event.button !== 0 || drag) return;
    drag = {id: event.pointerId, x: event.clientX, y: event.clientY, left: pet.offsetLeft, top: pet.offsetTop, moved: false};
    suppressClick = false;
    pet.setPointerCapture(event.pointerId);
  });
  pet.addEventListener('pointermove', event => {
    if (drag?.id !== event.pointerId) return;
    const dx = event.clientX - drag.x, dy = event.clientY - drag.y;
    if (!drag.moved && Math.hypot(dx, dy) < (event.pointerType === 'touch' ? 10 : 6)) return;
    if (!drag.moved) {
      drag.moved = true;
      pet.classList.add('is-dragging');
    }
    move(drag.left + dx, drag.top + dy);
  });
  function finish(event) {
    if (drag?.id !== event.pointerId) return;
    suppressClick = drag.moved;
    if (drag.moved) save();
    drag = null;
    pet.classList.remove('is-dragging');
  }
  ['pointerup', 'pointercancel', 'lostpointercapture'].forEach(type => pet.addEventListener(type, finish));
  pet.addEventListener('click', event => {
    if (!suppressClick || (!event.pointerType && event.detail === 0)) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    suppressClick = false;
  }, true);
  pet.addEventListener('keydown', event => {
    if (drag || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
    const steps = {ArrowLeft: [-24, 0], ArrowRight: [24, 0], ArrowUp: [0, -24], ArrowDown: [0, 24]};
    if (event.key === 'Home') {
      event.preventDefault();
      position = null;
      place();
    } else if (Object.hasOwn(steps, event.key)) {
      event.preventDefault();
      const [dx, dy] = steps[event.key];
      move(pet.offsetLeft + dx, pet.offsetTop + dy);
    } else return;
    save();
  });
  window.addEventListener('resize', place);
  place();
})();
