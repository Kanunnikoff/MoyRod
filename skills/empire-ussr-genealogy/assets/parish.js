(() => {
  const section = document.querySelector('#parish');
  const bar = section?.querySelector('.p-filter');
  if (!bar) return;
  const input = bar.querySelector('input');
  const role = bar.querySelector('select');
  const cards = [...section.querySelectorAll('[data-p-entry]')];
  const norm = value => value.toLowerCase().replaceAll('ё', 'е').replaceAll('ѣ', 'е').replaceAll('і', 'и');
  function update() {
    const query = norm(input.value.trim());
    const links = bar.querySelector('.p-jump');
    links.replaceChildren();
    for (const card of cards) {
      const rows = [...card.querySelectorAll('[data-p-role]')];
      let found = false;
      for (const row of rows) {
        const match = (!role.value || role.value === row.dataset.pRole) && norm(row.textContent).includes(query);
        row.classList.toggle('p-match', match && !!(query || role.value));
        found ||= match;
      }
      if (!role.value && norm(card.textContent).includes(query)) found = true;
      if (found) {
        const a = document.createElement('a');
        a.href = '#' + card.id;
        a.textContent = card.id.slice(4);
        links.append(a);
      }
    }
    bar.querySelector('output').textContent = 'Выписок · ' + links.children.length;
  }
  for (const card of cards) if (card.offsetHeight > 600) card.classList.add('large');
  bar.addEventListener('input', update);
  bar.querySelector('button').addEventListener('click', () => { input.value = ''; role.value = ''; update(); });
  update();
})();
