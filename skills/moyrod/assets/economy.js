(() => {
  const holder = document.querySelector('#holder');
  if (!holder) return;
  holder.addEventListener('change', () => {
    for (const card of document.querySelectorAll('#economy .property')) {
      const relevant = card.dataset.owners.split(' ').includes(holder.value);
      card.classList.toggle('selected', !!holder.value && relevant);
      card.classList.toggle('dimmed', !!holder.value && !relevant);
    }
  });
})();
