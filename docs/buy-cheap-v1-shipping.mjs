// Renderer-facing helpers for the Buy Cheap V1 shipping table.
const money = n => Number.isFinite(n) && n >= 0;
const amount = n => new Intl.NumberFormat("zh-TW").format(n);
const fmt = n => amount(n) + " 元";
const sourceOk = s => typeof s === "string" && s.startsWith("https://");
export function policyFor(data, merchant) {
  return data.rates.find(p => p.id === merchant || p.merchant === merchant) ?? null;
}
export function headerFor(data, merchant) {
  const p = policyFor(data, merchant);
  if (!p) return { placement:"before_products", merchant, text:"一般運費待確認，請查看該通路配送說明。", sources:[] };
  const lines = p.modes.map(m => {
    const recorded = m.evidence === "historical_reference";
    const fee = money(m.feeBelowThreshold) ? fmt(m.feeBelowThreshold) : null;
    const threshold = money(m.freeFrom) ? fmt(m.freeFrom) : null;
    if (recorded) return m.label + "：僅歷史參考，以結帳為準";
    if (m.evidence === "included_if_item_says_so") return m.label + "；以商品頁為準";
    if (!fee && !threshold) return m.label + "：依商品或結帳";
    return m.label + "：" + (threshold ? "滿 " + threshold + "免運" : "") +
      (fee ? (threshold ? "，未滿收 " : "") + fee : "，未滿費用待確認");
  });
  return { placement:"before_products", merchant:p.merchant, checked:p.checked,
    text:lines.join("｜"), sources:p.sources, notes:[...p.exceptions,...(p.note?[p.note]:[])] };
}
export function quoteShipping(data, product, selection = {}) {
  const {mode, matchedEligibility=false, region="main_island", subtotal=product.price} = selection;
  const p = policyFor(data, product.policyId ?? product.merchant);
  const chosen = p?.modes.find(m => m.id === mode);
  const unknown = (exception=false) => ({fee:null, total:null, estimated:false, inlineNote:exception?"特殊配送，運費依商品頁或結帳":null, rankable:false});
  if (!money(subtotal)) return unknown();
  // Overrides require explicit proof and a matching method, region and subtotal.
  const ex = product.shippingOverride;
  if (ex) {
    if (ex.mode !== mode || ex.region !== region || !sourceOk(ex.source)) return unknown(true);
    const fee = ex.included === true || (money(ex.freeFrom) && subtotal >= ex.freeFrom) ? 0 : ex.fee;
    if (!money(fee)) return unknown(true);
    return {fee,total:subtotal+fee,estimated:false,inlineNote:fee ? "特殊配送另加 " + fmt(fee) : "本品特殊配送費已含或免運",rankable:true};
  }
  if (!chosen || !matchedEligibility || region !== "main_island") return unknown(region !== "main_island");
  if (["historical_reference","item_specific","included_if_item_says_so","merchant_terms_recheck"].includes(chosen.evidence)) return unknown();
  const meets = money(chosen.freeFrom) && subtotal >= chosen.freeFrom;
  const fee = meets ? 0 : chosen.feeBelowThreshold;
  if (!money(fee)) return unknown();
  const estimated = chosen.evidence !== "confirmed";
  return {fee,total:subtotal+fee,estimated,inlineNote:null,rankable:!estimated};
}

export function productPriceLine(product, quote) {
  if (!money(product.price)) return "價格待確認";
  return fmt(product.price) + (quote?.inlineNote ? "｜" + quote.inlineNote : "");
}
