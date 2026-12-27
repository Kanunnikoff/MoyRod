(()=>{
  for(const target of document.querySelectorAll("[data-preview]")){
    const original=document.getElementById(target.dataset.preview)?.querySelector('img');
    if(original) target.append(original.cloneNode());
  }
  // Связь может повторяться на нескольких листах. Обходим весь граф один раз
  // при выборе человека, включая все поколения, но не боковые линии.
  const nodes=Array.from(document.querySelectorAll('.tree .card[data-pid]'));
  const links=Array.from(document.querySelectorAll('.tree [data-parent]'));
  const children=new Map();
  for(const line of links){
    const {parent,child}=line.dataset;
    if(!children.has(parent))children.set(parent,new Set());
    children.get(parent).add(child);
  }
  function choose(pid){
    const seen=new Set(pid?[pid]:[]);
    for(const id of seen)for(const child of children.get(id)||[])seen.add(child);
    for(const line of links)line.classList.toggle('mr-line',seen.has(line.dataset.parent));
    for(const node of nodes)node.classList.toggle('mr-child',node.dataset.pid!==pid&&seen.has(node.dataset.pid));
  }
  for(const node of nodes){
    node.addEventListener('pointerenter',()=>choose(node.dataset.pid));
    node.addEventListener('pointerleave',()=>choose(null));
    node.addEventListener('focus',()=>choose(node.dataset.pid));
    node.addEventListener('blur',()=>choose(null));
  }
  window.addEventListener("blur",()=>choose(null));
})();
