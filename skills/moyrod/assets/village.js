(() => {
  const panel = document.querySelector('#village');
  if (!panel) return;
  const year = panel.querySelector('#vYear');
  const access = panel.querySelector('#vAccess');
  const cards = [...panel.querySelectorAll('.vcard')];
  function filter() {
    cards.forEach(card => card.classList.toggle('vHidden', !!year.value && card.dataset.period !== year.value));
    panel.querySelector('#vCount').textContent = 'Записей на экране · ' + cards.filter(c => !c.classList.contains('vHidden')).length;
  }
  year.onchange = filter;
  filter();
  if (access) access.onchange = () => {
    for (const item of panel.querySelectorAll('[data-access]'))
      item.classList.toggle('vDim', !!access.value && access.value !== item.dataset.access);
  };
  for (const button of panel.querySelectorAll('[data-neighbor]')) {
    button.onclick = () => {
      const key = button.dataset.neighbor;
      for (const row of panel.querySelectorAll('.vlink')) row.classList.toggle('vDim', !!key && !row.dataset.keys.split(' ').includes(key));
    };
  }
  // Ссылка в биографии или таблице открывает даже временно скрытую карточку.
  function reveal() {
    const target = document.getElementById(location.hash.slice(1));
    if (target?.classList.contains('vHidden')) { year.value = ''; filter(); target.scrollIntoView(); }
  }
  window.addEventListener('hashchange', reveal);
  document.addEventListener('click', event => {
    if (event.target.closest('a[href^="#vrow-"]')) { year.value = ''; filter(); }
  });
  reveal();
})();
