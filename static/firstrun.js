(function(){
  var ids=["units","minimum","tolling","ingredients","packaging","fixed","freight","price","sell","shelf"];
  var LABEL={units:"Units in the first run",minimum:"Plant's minimum",tolling:"Co-packer price per unit",ingredients:"Ingredients per unit",packaging:"Packaging per unit",fixed:"One-time costs",freight:"Freight and storage",price:"Selling price",sell:"Units sold per month",shelf:"Shelf life"};
  var INT={units:1,minimum:1,sell:1,shelf:1};
  var REQ_MIN1={units:1,sell:1,shelf:1};
  var OPTIONAL={minimum:1};
  var PLURAL={units:1,ingredients:1,fixed:1,freight:1,sell:1};
  function esc(s){return String(s).replace(/[&<>"]/g,function(c){return {"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c];});}
  function money(n,dp){dp=dp||0;var s=Math.abs(n).toLocaleString(undefined,{minimumFractionDigits:dp,maximumFractionDigits:dp});return (n<0?"-$":"$")+s;}
  function num(n,dp){return n.toLocaleString(undefined,{minimumFractionDigits:dp||0,maximumFractionDigits:dp||0});}
  function months(m){return m<10?num(m,1):num(Math.round(m),0);}
  function read(){
    var vals={},errs=[];
    ids.forEach(function(id){
      var el=document.getElementById(id); if(!el) return;
      var raw=el.value.trim(), ok=true;
      if(raw===""){
        if(OPTIONAL[id]){vals[id]=null;el.removeAttribute("aria-invalid");return;}
        errs.push(LABEL[id]+(PLURAL[id]?" are required.":" is required.")); ok=false;
      } else {
        var x=Number(raw);
        if(!isFinite(x)){errs.push(LABEL[id]+" must be a number.");ok=false;}
        else if(x<0){errs.push(LABEL[id]+" can't be negative.");ok=false;}
        else if((REQ_MIN1[id]||OPTIONAL[id])&&x<1){errs.push(LABEL[id]+" must be at least 1.");ok=false;}
        else if(INT[id]&&Math.floor(x)!==x){errs.push(LABEL[id]+" must be a whole number.");ok=false;}
        else if(x>1e9){errs.push(LABEL[id]+(PLURAL[id]?" are too large":" is too large")+" for this estimate.");ok=false;}
        else vals[id]=x;
      }
      if(ok) el.removeAttribute("aria-invalid"); else el.setAttribute("aria-invalid","true");
    });
    return {vals:vals,errs:errs};
  }
  function run(){
    var out=document.getElementById("frc-out"), r=read();
    if(r.errs.length){
      out.innerHTML='<div class="calc-warn"><p><strong>Please check your inputs:</strong></p><ul>'+r.errs.map(function(e){return "<li>"+esc(e)+"</li>";}).join("")+'</ul></div>';
      return;
    }
    var v=r.vals, u=v.units, perUnit=v.tolling+v.ingredients+v.packaging;
    var cash=u*perUnit+v.fixed+v.freight, unitCost=cash/u, price=v.price;
    var m=u/v.sell, revenue=u*price, margin=price-unitCost;
    var be=price>0?Math.ceil(cash/price):null;
    var notes="";
    if(v.minimum!==null&&u<v.minimum) notes+='<p class="calc-warn"><strong>Below the minimum:</strong> your run of '+num(u)+' units is '+num(v.minimum-u)+' short of the plant\'s minimum of '+num(v.minimum)+'. Ask about a pilot or trial run, or rerun the numbers at '+num(v.minimum)+' units.</p>';
    if(m>v.shelf) notes+='<p class="calc-warn"><strong>Heads up:</strong> at this pace the run takes about '+months(m)+' months to sell, longer than its '+num(v.shelf)+'-month shelf life. Consider a smaller run, a faster channel, or longer shelf life.</p>';
    if(margin<=0) notes+='<p class="calc-warn"><strong>Heads up:</strong> your all-in cost per unit is at or above your selling price.</p>';
    if(be!==null&&be>u) notes+='<p class="calc-warn"><strong>Heads up:</strong> even selling every unit doesn\'t earn back the cash at this price.</p>';
    out.innerHTML='<table><tbody>'+
      '<tr><th>Cash out the door</th><td>'+money(cash)+'</td></tr>'+
      '<tr><th>All-in cost per unit</th><td>'+money(unitCost,2)+'</td></tr>'+
      '<tr><th>Revenue if every unit sells</th><td>'+money(revenue)+'</td></tr>'+
      '<tr><th>Gross profit if every unit sells</th><td>'+money(revenue-cash)+'</td></tr>'+
      '<tr><th>Break-even units</th><td>'+(be===null?'— (enter a selling price)':num(be)+' of '+num(u))+'</td></tr>'+
      '<tr><th>Months to sell through</th><td>'+months(m)+' (shelf life '+num(v.shelf)+')</td></tr>'+
      '</tbody></table>'+notes+'<p class="note">Estimate only. Not advice.</p>';
  }
  ids.forEach(function(id){var el=document.getElementById(id);if(el)el.addEventListener("input",run);});
  document.querySelectorAll(".try-example").forEach(function(btn){
    btn.addEventListener("click",function(){
      var raw;
      try{raw=JSON.parse(btn.getAttribute("data-example")||"{}");}catch(e){return;}
      ids.forEach(function(id){
        var el=document.getElementById(id); if(!el) return;
        if(Object.prototype.hasOwnProperty.call(raw,id) && raw[id]!==null && raw[id]!==""){
          el.value=String(raw[id]);
        } else {
          el.value="";
        }
      });
      var form=document.getElementById("frc");
      if(form&&form.scrollIntoView) form.scrollIntoView({behavior:"smooth",block:"start"});
      run();
      var focusEl=null;
      ids.forEach(function(id){
        if(OPTIONAL[id]||focusEl) return;
        var el=document.getElementById(id);
        if(el&&el.value.trim()==="") focusEl=el;
      });
      if(focusEl) focusEl.focus();
    });
  });
  run();
})();
