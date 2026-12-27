const fatePanel=one("#fate-controls");
if(fatePanel){
  const selectors=Array.from(fatePanel.querySelectorAll("select"));
  const records=all("#memorial .trace");
  function filterFates(){
    const sites=new Set(), shown=new Set();
    for(const item of records){
      const ok=selectors.every(s=>!s.value||item.dataset[s.id.slice(5)]===s.value);
      item.classList.toggle("off",!ok);
      if(ok){sites.add(item.dataset.site);shown.add(item.id.slice(6))}
    }
    for(const line of all("#memorial [data-start]")){
      line.classList.toggle("off",!shown.has(line.dataset.start)||!shown.has(line.dataset.end));
    }
    for(const point of all('#memorial .diagram a[href^="#place-"]')){
      point.classList.toggle("muted",!sites.has(point.getAttribute("href").slice(7)));
    }
    for(const item of all("#memorial [data-dossier]")){
      item.classList.toggle("off",selectors[0].value!==""&&selectors[0].value!==item.dataset.dossier);
    }
    one("#fate-controls output").textContent="Событий · "+shown.size+" из "+records.length;
  }
  function resetFates(){for(const s of selectors)s.value="";filterFates()}
  for(const s of selectors)s.onchange=filterFates;
  fatePanel.querySelector("button").onclick=resetFates;
  // Переход из карточки или таблицы сравнений должен открывать даже скрытый фильтром документ.
  document.addEventListener("click",e=>{
    const a=e.target.closest('a[href^="#"]');
    if(a&&document.getElementById(a.getAttribute("href").slice(1))?.matches("#memorial .off"))resetFates();
  });
  window.addEventListener("hashchange",()=>{
    const item=document.getElementById(location.hash.slice(1));
    if(item?.matches("#memorial .off")){resetFates();item.scrollIntoView()}
  });
  filterFates();
}
