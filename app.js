const $ = (id) => document.getElementById(id);
const money = (cents) => new Intl.NumberFormat("pt-BR",{style:"currency",currency:"BRL"}).format(cents/100);
const esc = (str) => String(str).replace(/[&<>"']/g, c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const uuid = () => crypto.randomUUID();
const readLocal = (key, fallback) => { try { return JSON.parse(localStorage.getItem(key)) ?? fallback; } catch { return fallback; } };
const saveLocal = (key,value) => { try { localStorage.setItem(key,JSON.stringify(value)); } catch {} };
let products=[], category="Todos", cart=new Map(), loading=false, submitting=false;
let currentRequest=null, confirmedIds=readLocal("raizes.orders",[]), member=readLocal("raizes.member",null);
let menuVersion=0;
function show(text, error=false){
  const el=$("feedback"); el.hidden=false;el.textContent=text;el.classList.toggle("error",error);
}
function clearMessage(){ $("feedback").hidden=true; }
async function api(path, options={}){
  const res=await fetch(path,{...options,headers:{"Content-Type":"application/json",...(options.headers||{})}});
  let data;try{data=await res.json()}catch{data={message:"Resposta inválida do servidor."}}
  if(!res.ok){const detail=typeof data.detail==="string"?data.detail:null;const err=new Error(data.message||detail||"Não foi possível concluir a operação.");err.status=res.status;throw err;}
  return data;
}
function setBusy(busy){
  submitting=busy;
  $("consent").disabled=busy;
  renderCart();renderProducts();
}
async function loadMenu(){
  const version=++menuVersion;loading=true;renderProducts();renderCart();
  try{
    const result=await api("/api/products");
    if(version!==menuVersion)return;
    products=result;
    for(const [id,qty] of cart){const p=products.find(p=>p.id===id);if(!p||p.stock===0)cart.delete(id);else if(qty>p.stock)cart.set(id,p.stock);}
    renderCategories();
  }catch(e){ if(version===menuVersion){products=[];show(e.message,true);} }
  finally{if(version===menuVersion){loading=false;renderProducts();renderCart();}}
}
function renderCategories(){
  const cats=["Todos",...new Set(products.map(p=>p.category))];
  if(!cats.includes(category))category="Todos";
  $("categories").innerHTML=cats.map(c=>'<button class="category '+(category===c?'active':'')+'" data-cat="'+esc(c)+'" aria-pressed="'+(category===c)+'">'+esc(c)+'</button>').join("");
}
function renderProducts(){
  if(loading){$("products").innerHTML="<p>Carregando cardápio...</p>";return;}
  const visible=products.filter(p=>category==="Todos"||p.category===category);
  $("products").innerHTML=visible.length?visible.map(p=>{
    const available=p.stock-(cart.get(p.id)||0);
    return `<article class="product"><div class="food food-${p.id}" role="img" aria-label="${esc(p.name)}"></div><div class="product-details"><h3>${esc(p.name)}</h3><p class="description">${esc(p.description)}</p><span class="stock">${p.stock} disponíveis</span><div class="price">${money(p.price)}</div><button class="add-btn" data-add="${p.id}" ${available<=0||submitting?"disabled":""}>${p.stock===0?"Indisponível":available<=0?"Limite atingido":"+ Adicionar"}</button></div></article>`;
  }).join(""):"<p>Nenhum produto disponível.</p>";
}
function renderCart(){
  const entries=[...cart].map(([id,qty])=>({p:products.find(p=>p.id===id),qty})).filter(i=>i.p);
  const subtotal=entries.reduce((a,i)=>a+i.p.price*i.qty,0),discount=subtotal>=10000?Math.floor(subtotal/10):0,count=entries.reduce((a,i)=>a+i.qty,0);
  $("cart-count").textContent=count+" itens";
  $("cart").innerHTML=entries.length?entries.map(({p,qty})=>`<div class="cart-row"><div class="food food-${p.id}" aria-hidden="true"></div><div><h3>${esc(p.name)}</h3><p>${money(p.price)} / un.</p><button class="remove" data-remove="${p.id}" ${submitting?"disabled":""}>Remover</button></div><div class="qty"><button aria-label="Diminuir ${esc(p.name)}" data-delta="-1" data-id="${p.id}" ${submitting?"disabled":""}>−</button><span>${qty}</span><button aria-label="Aumentar ${esc(p.name)}" data-delta="1" data-id="${p.id}" ${qty>=p.stock||qty>=50||submitting?"disabled":""}>+</button></div></div>`).join(""):'<p class="empty">Seu carrinho está vazio. Escolha os pratos do cardápio.</p>';
  $("totals").innerHTML=`<div class="total-line"><span>Subtotal (${count} itens)</span><strong>${money(subtotal)}</strong></div>${discount?'<div class="total-line discount"><span>Desconto (10%)</span><strong>− '+money(discount)+'</strong></div>':""}<div class="total-line total-final"><span>Total</span><span>${money(subtotal-discount)}</span></div>`;
  $("confirm").disabled=!count||submitting||loading;$("confirm").textContent=submitting?"Confirmando…":"Confirmar pedido";
}
function change(id,delta){
  if(submitting||loading)return;
  const p=products.find(p=>p.id===id);if(!p)return;
  const next=(cart.get(id)||0)+delta;
  if(next<1)cart.delete(id);else if(next<=p.stock&&next<=50)cart.set(id,next);else return;
  currentRequest=null;clearMessage();renderProducts();renderCart();
}
$("categories").addEventListener("click",e=>{const b=e.target.closest("[data-cat]");if(b){category=b.dataset.cat;renderCategories();renderProducts();}});
$("products").addEventListener("click",e=>{const b=e.target.closest("[data-add]");if(b)change(Number(b.dataset.add),1);});
$("cart").addEventListener("click",e=>{const b=e.target.closest("button");if(!b||submitting)return;if(b.dataset.remove){cart.delete(Number(b.dataset.remove));currentRequest=null;clearMessage();renderProducts();renderCart();}else if(b.dataset.delta)change(Number(b.dataset.id),Number(b.dataset.delta));});
for(const id of ["consent"]){$(id).addEventListener("change",()=>{currentRequest=null;clearMessage();});}
$("confirm").addEventListener("click",async()=>{
  if(!cart.size||submitting||loading)return;
  const consent=$("consent").checked;
  if(!currentRequest){
    let chosenMember=null;
    if(consent){chosenMember=member||uuid();member=chosenMember;saveLocal("raizes.member",member);}
    currentRequest={key:uuid(),unit:"F01",channel:"WEB",items:[...cart].map(([product_id,quantity])=>({product_id,quantity})),consent,member:chosenMember};
  }
  setBusy(true);clearMessage();
  try{
    const data=await api("/api/orders",{method:"POST",body:JSON.stringify(currentRequest)});
    confirmedIds=[data.order.id,...confirmedIds.filter(id=>id!==data.order.id)].slice(0,50);saveLocal("raizes.orders",confirmedIds);
    cart.clear();currentRequest=null;$("consent").checked=false;
    show("Pedido confirmado! Protocolo: "+data.order.id+" | Total: "+money(data.order.total)+(data.order.points?" | "+data.order.points+" pontos creditados.":""));
    await loadMenu();

  }catch(e){
    show(e.message,true);
    if(e.status){currentRequest=null;if(e.status===409)await loadMenu();}
  }finally{setBusy(false);}
});
function modal(title,html){$("modal-title").textContent=title;$("modal-body").innerHTML=html;if(!$("modal").open)$("modal").showModal();}
$("close-modal").addEventListener("click",()=>$("modal").close());
$("privacy").addEventListener("click",()=>modal("Aviso de privacidade",'<p>Este é um protótipo acadêmico. Não informe dados pessoais ou bancários. São registrados somente unidade, canal, itens, valores, protocolo e status para realizar o pedido simulado.</p><p>A fidelidade é opcional. Se você aceitar, será criado um identificador aleatório e um saldo de pontos. Você poderá excluir o saldo e retirar a adesão na tela Fidelidade. O histórico deste navegador pode ser apagado.</p><p>O pagamento é totalmente fictício.</p><button class="outline" id="clear-history">Limpar histórico deste navegador</button>'));
async function history(){
  modal("Meus pedidos","<p>Carregando pedidos…</p>");

  if(!confirmedIds.length){modal("Meus pedidos","<p>Nenhum pedido confirmado neste navegador.</p>");return;}
  const results=await Promise.allSettled(confirmedIds.map(id=>api("/api/orders/"+encodeURIComponent(id))));
  const cards=results.filter(r=>r.status==="fulfilled").map(r=>orderCard(r.value)).join("");
  if($("modal").open&&$("modal-title").textContent==="Meus pedidos")modal("Meus pedidos",cards||"<p>Não foi possível recuperar o histórico.</p>");
}
function orderCard(order){
  return `<article class="order-card"><strong>${esc(order.status)}</strong><br><small>Protocolo: ${esc(order.id)}</small><p>${order.items.map(i=>esc(i.quantity+" × "+i.name)).join(", ")}</p><b>${money(order.total)}</b></article>`;
}
async function loyalty(){

  if(!member){modal("Fidelidade","<p>Você ainda não aderiu à fidelidade. A cada item de um pedido confirmado, participantes recebem 20 pontos. Marque a opção no checkout se desejar participar.</p>");return;}
  modal("Fidelidade","<p>Carregando saldo…</p>");
  try{const data=await api("/api/loyalty/"+encodeURIComponent(member));if($("modal").open&&$("modal-title").textContent==="Fidelidade")modal("Fidelidade",`<h2>${data.points} pontos</h2><p>20 pontos por item confirmado.</p><button id="revoke" class="outline">Cancelar adesão e excluir saldo</button>`);}catch(e){modal("Fidelidade","<p>"+esc(e.message)+"</p>");}
}
document.querySelectorAll("[data-nav]").forEach(btn=>btn.addEventListener("click",()=>{
  if(btn.dataset.nav==="history")history();else if(btn.dataset.nav==="loyalty")loyalty();else $("modal").close();
}));
$("modal-body").addEventListener("click",async e=>{
  const b=e.target.closest("button");if(!b)return;
  if(b.id==="clear-history"){confirmedIds=[];saveLocal("raizes.orders",[]);b.textContent="Histórico removido";b.disabled=true;}
  if(b.id==="revoke"&&member){b.disabled=true;try{await api("/api/loyalty/"+encodeURIComponent(member),{method:"DELETE"});member=null;saveLocal("raizes.member",null);$("consent").checked=false;currentRequest=null;modal("Fidelidade","<p>Adesão cancelada e saldo removido.</p>");}catch(err){modal("Fidelidade","<p>"+esc(err.message)+"</p>");}}

});
loadMenu();
