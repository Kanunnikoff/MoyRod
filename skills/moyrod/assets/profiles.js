(()=>{
  for(const target of document.querySelectorAll("[data-preview]")){
    const original=document.getElementById(target.dataset.preview)?.querySelector('img');
    if(original) target.append(original.cloneNode());
  }
  // Связь может повторяться на нескольких листах. Обходим весь граф один раз
  // при выборе человека, включая все поколения, но не боковые линии.
  const nodes=Array.from(document.querySelectorAll('.tree .card[data-pid]'));
  const links=Array.from(document.querySelectorAll('.tree [data-parent]'));
  const parents=new Map();
  for(const line of links){
    const {parent,child}=line.dataset;
    if(!parents.has(child))parents.set(child,new Set());
    parents.get(child).add(parent);
  }
  function choose(pid){
    const seen=new Set(pid?[pid]:[]);
    for(const id of seen)for(const parent of parents.get(id)||[])seen.add(parent);
    // Проверяем именно ребёнка. У общего предка могут быть другие дети,
    // линии к которым не входят в родословную выбранного человека.
    for(const line of links)line.classList.toggle('mr-line',seen.has(line.dataset.child));
    for(const node of nodes)node.classList.toggle('mr-ancestor',node.dataset.pid!==pid&&seen.has(node.dataset.pid));
  }
  for(const node of nodes){
    node.addEventListener('pointerenter',()=>choose(node.dataset.pid));
    node.addEventListener('pointerleave',()=>choose(null));
    node.addEventListener('pointercancel',()=>choose(null));
    node.addEventListener('focus',()=>choose(node.dataset.pid));
    node.addEventListener('blur',()=>choose(null));
  }
  window.addEventListener("blur",()=>choose(null));
})();
