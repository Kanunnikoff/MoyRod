(()=>{
  const panel=one("#press-tools");
  if(!panel)return;
  const rows=all(".press-row"),who=one("#press-who"),topic=one("#press-topic"),field=one("#press-find");
  const normalize=s=>s.toLocaleLowerCase("ru").replace(/[ёѣ]/g,"е").replace(/і/g,"и");
  function update(){
    const q=normalize(field.value.trim());
    let count=0;
    for(const row of rows){
      const people=row.dataset.people.split(" ");
      row.hidden=Boolean((who.value&&!people.includes(who.value))||(topic.value&&topic.value!==row.dataset.topic)||!normalize(row.textContent).includes(q));
      if(!row.hidden)count++;
    }
    one("#press-count").textContent="Показано "+count+" из "+rows.length;
  }
  function clear(){who.value=topic.value=field.value="";update()}
  panel.addEventListener("input",update);
  one("#press-clear").onclick=clear;
  // Ссылка из биографии или библиографии должна открыться и при включённом фильтре.
  document.addEventListener("click",e=>{
    const link=e.target.closest('a[href^="#press-"]');
    if(link&&document.getElementById(link.hash.slice(1))?.hidden)clear();
  });
  window.addEventListener("hashchange",()=>{
    const target=document.getElementById(location.hash.slice(1));
    if(target?.classList.contains("press-row")&&target.hidden){clear();target.scrollIntoView()}
  });
  update();
})();
