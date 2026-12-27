const atlasPanel=one(".maptools");
if(atlasPanel){
  const data=JSON.parse(atlasPanel.dataset.atlas);
  const year=one("#map-year"), who=one("#places-filter");
  const selectors=[who,one("#map-branch"),one("#map-name")].filter(Boolean);
  const kind=one("#map-kind");
  const list=one("#map-list");
  function updateMap(){
    const date=Number(year.value);
    const filters=selectors.filter(x=>x.value);
    // Совпасть должен один и тот же участник, а не два разных свидетеля.
    const fits=pid=>filters.every(x=>x.value.split(" ").includes(pid));
    const between=(a,b)=>!date||a<=date&&date<=b;
    const show=Boolean(filters.length||kind?.value||date);
    const chosen=new Set();
    list.replaceChildren();
    const results=[];
    for(const e of data.events){
      if(!e.people.some(fits)||!between(e.a,e.b)||kind?.value&&kind.value!==e.kind)continue;
      chosen.add(e.site);
      const link=document.createElement("a");
      link.href="#event-"+e.id;
      link.textContent=e.kind+" · "+e.text;
      results.push(link);
    }
    if(filters.length&&!date&&!kind?.value&&who?.value&&fits(who.value)){
      for(const id of who.selectedOptions[0].dataset.sites.split(" "))chosen.add(id);
    }
    data.routes.forEach((r,i)=>{
      const ok=!kind?.value&&fits(r.person)&&between(r.from,r.to);
      if(ok){chosen.add(r.a);chosen.add(r.b)}
      all('[data-trip="'+i+'"]').forEach(el=>el.classList.toggle("off",!ok));
    });
    for(const link of all("#geography .diagram a[href^='#place-']")){
      const key=link.getAttribute("href").slice(7), site=data.sites[key];
      const names=[...new Set(site.history.filter(s=>between(s.from,s.to)).map(s=>s.name))];
      const label=date?(names.length?names.join(" / ")+(names.length>1?" (?)":""):site.name+" · название на год неизвестно"):site.name;
      link.classList.toggle("muted",show&&!chosen.has(key));
      if(link.closest(".keys"))link.textContent=link.textContent.split("　")[0]+"　"+label;
      else link.setAttribute("aria-label",label);
    }
    if(show){
      const summary=document.createElement("details");
      const caption=document.createElement("summary");
      caption.textContent="Событий и упоминаний · "+results.length+"　Мест · "+chosen.size;
      summary.append(caption,...results);
      list.append(summary);
    }
  }
  for(const el of [...selectors,year,kind].filter(Boolean))el.onchange=updateMap;
  year.oninput=updateMap;
  one("#map-reset").onclick=()=>{
    for(const el of [...selectors,year,kind].filter(Boolean))el.value="";
    updateMap();
  };
}
