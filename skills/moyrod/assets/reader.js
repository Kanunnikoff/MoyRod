for(const reader of all(".reader")){
  const pane=reader.querySelector(".pan"), sheet=pane.firstElementChild;
  const spots=[...sheet.querySelectorAll(".spot")], rows=[...reader.querySelectorAll(".reading")];
  const filters=["none","contrast(1.75)","grayscale(1)","invert(1)"];
  reader.querySelector(".open-sheet").onclick=()=>sheet.querySelector("img").click();
  const viewer=reader.querySelector(".viewer"), bar=one("aside");
  const narrow=matchMedia("(max-width:780px)");
  // Высота меню меняется при переносе ссылок и увеличении шрифта.
  const place=()=>viewer.style.top=(bar.offsetHeight+6)+"px";
  place();
  new ResizeObserver(place).observe(bar);
  let index=0;
  function select(i,scroll){
    index=i;
    rows.forEach((r,j)=>{
      r.classList.toggle("active",i===j);
      spots[j].setAttribute("aria-pressed",String(i===j));
      r.querySelector(".jump").setAttribute("aria-pressed",String(i===j));
    });
    const spot=spots[i];
    pane.scrollLeft=spot.offsetLeft+(spot.offsetWidth-pane.clientWidth)/2;
    pane.scrollTop=spot.offsetTop+(spot.offsetHeight-pane.clientHeight)/2;
    if(scroll){
      if(narrow.matches){
        const reserved=getComputedStyle(viewer).position==="sticky"?viewer.offsetHeight:0;
        window.scrollBy(0,rows[i].getBoundingClientRect().top-reserved-bar.offsetHeight-14);
      }else rows[i].scrollIntoView({block:"center"});
    }
  }
  spots.forEach((s,i)=>{
    s.onclick=()=>select(i,true);
    rows[i].querySelector(".jump").onclick=()=>select(i,false);
  });
  reader.querySelector("select").onchange=e=>sheet.querySelector("img").style.filter=filters[e.target.selectedIndex];
  reader.querySelector("input").oninput=e=>{
    sheet.style.width=(100*Number(e.target.value))+"%";
    select(index,false);
  };
  select(0,false);
}
