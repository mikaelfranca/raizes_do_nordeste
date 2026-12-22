const $ = id => document.getElementById(id);
const money = cents => new Intl.NumberFormat("pt-BR",{style:"currency",currency:"BRL"}).format(cents/100);
const esc = str => String(str).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
let token = sessionStorage.getItem("raizes.admin");
async function api(path, options={}){
  const response=await fetch(path,{...options,headers:{"Content-Type":"application/json",...(token?{Authorization:"Bearer "+token}:{}),...(options.headers||{})}});
  const data=await response.json();
  if(!response.ok){const error=new Error(typeof data.detail==="string"?data.detail:data.message||"Não foi possível concluir a operação.");error.status=response.status;throw error;}
  return data;
}
function showLogin(){
  token=null;
  sessionStorage.removeItem("raizes.admin");
  $("login-section").hidden=false;
  $("dashboard").hidden=true;
}
async function openDashboard(){
  try{
    const data=await api("/api/operator/payment");
    $("scenario").value=data.scenario;
    $("login-section").hidden=true;
    $("dashboard").hidden=false;
    await loadOrders();
  }catch(error){showLogin();$("login-error").textContent=error.message;}
}
async function loadOrders(){
  try{
    const orders=await api("/api/operator/orders");
    $("orders").innerHTML=orders.length?orders.map(order=>`<article class="order-card"><strong>${esc(order.status)}</strong><p>Protocolo: ${esc(order.id)}</p><p>${order.items.map(i=>esc(i.quantity+" x "+i.name)).join(", ")}</p><p>Total: <strong>${money(order.total)}</strong></p>${order.status==="CONFIRMADO"?'<button class="outline" data-pickup="'+esc(order.id)+'">Registrar retirada</button>':""}</article>`).join(""):"<p>Nenhum pedido registrado.</p>";
  }catch(error){$("order-feedback").textContent=error.message;if(error.status===401)showLogin();}
}
$("login-form").addEventListener("submit",async event=>{
  event.preventDefault();
  const form=new FormData(event.target);
  $("login-error").textContent="";
  try{
    const data=await api("/api/operator/login",{method:"POST",body:JSON.stringify({username:form.get("username"),password:form.get("password")})});
    token=data.token;sessionStorage.setItem("raizes.admin",token);
    await openDashboard();
  }catch(error){$("login-error").textContent=error.message;}
});
$("payment-form").addEventListener("submit",async event=>{
  event.preventDefault();
  try{
    await api("/api/operator/payment",{method:"PUT",body:JSON.stringify({scenario:$("scenario").value})});
    $("payment-feedback").textContent="Configuração salva.";
  }catch(error){$("payment-feedback").textContent=error.message;if(error.status===401)showLogin();}
});
$("refresh").addEventListener("click",loadOrders);
$("orders").addEventListener("click",async event=>{
  const button=event.target.closest("[data-pickup]");
  if(!button)return;
  button.disabled=true;
  try{await api("/api/operator/orders/"+button.dataset.pickup+"/pickup",{method:"POST"});$("order-feedback").textContent="Retirada registrada.";await loadOrders();}
  catch(error){$("order-feedback").textContent=error.message;button.disabled=false;}
});
$("logout").addEventListener("click",async ()=>{
  try{await api("/api/operator/logout",{method:"POST"});}catch{}
  showLogin();
});
if(token)openDashboard();
