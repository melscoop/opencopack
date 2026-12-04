(function(){
  var ids=["units","tolling","ingredients","packaging","fixed","freight","price","sell","shelf"];
  function v(id){var x=parseFloat(document.getElementById(id).value);return isFinite(x)&&x>=0?x:0;}
  function $(n){return "$"+n.toLocaleString(undefined,{maximumFractionDigits:0});}
  function run(){
    var u=v("units"),perUnit=v("tolling")+v("ingredients")+v("packaging");
    var cash=u*perUnit+v("fixed")+v("freight");
    var unitCost=u?cash/u:0, price=v("price"), sell=v("sell")||1, shelf=v("shelf");
    var months=u/sell, revenue=u*price, margin=price-unitCost;
    var be=price>0?Math.ceil(cash/price):null;
    var warn=months>shelf?'<p class="calc-warn"><strong>Heads up:</strong> at this pace the run takes about '+months.toFixed(1)+' months to sell, longer than its '+shelf+'-month shelf life. Consider a smaller run, a faster channel, or longer shelf life.</p>':'';
    var mwarn=margin<=0?'<p class="calc-warn"><strong>Heads up:</strong> your all-in cost per unit is at or above your selling price.</p>':'';
    document.getElementById("frc-out").innerHTML=
      '<table><tbody>'+
      '<tr><th>Cash out the door</th><td>'+$(cash)+'</td></tr>'+
      '<tr><th>All-in cost per unit</th><td>$'+unitCost.toFixed(2)+'</td></tr>'+
      '<tr><th>Revenue if every unit sells</th><td>'+$(revenue)+'</td></tr>'+
      '<tr><th>Gross profit if every unit sells</th><td>'+$(revenue-cash)+'</td></tr>'+
      '<tr><th>Break-even units</th><td>'+(be===null?'—':be.toLocaleString()+' of '+u.toLocaleString())+'</td></tr>'+
      '<tr><th>Months to sell through</th><td>'+months.toFixed(1)+' (shelf life '+shelf+')</td></tr>'+
      '</tbody></table>'+warn+mwarn+
      '<p class="note">Estimate only. Not advice.</p>';
  }
  ids.forEach(function(id){var el=document.getElementById(id);if(el)el.addEventListener("input",run);});
  run();
})();
