/* x_cardmax（RJ 10-11）：全站卡片双击顶部边缘（卡片标题行或卡片最上方 44px）弹窗式放大，便于查阅；再次双击顶部、点遮罩或按 Esc 还原原来的大小和布局。
   不改 DOM 结构：只给卡片加 data-zbmax（Vue 不会覆盖未知属性），CSS 固定定位放大；放大后派发 resize 让图表按新尺寸重绘。 */
(function () {
  if (typeof document === "undefined" || typeof document.getElementById !== "function" || typeof window === "undefined" || typeof window.addEventListener !== "function") return;   // 测试用的无 DOM 环境里不启用
  let cur = null, bg = null;
  const SEL = ".zb-card, .card";
  function restore() {
    if (!cur) return;
    cur.removeAttribute("data-zbmax"); cur = null;
    if (bg) { bg.remove(); bg = null; }
    document.documentElement.classList.remove("zb-maxed");
    setTimeout(() => window.dispatchEvent(new Event("resize")), 30);
  }
  function maximize(card) {
    restore();
    cur = card; card.setAttribute("data-zbmax", "");
    bg = document.createElement("div"); bg.className = "zb-max-bg"; bg.title = "点击还原"; bg.addEventListener("click", restore);
    document.body.appendChild(bg);
    document.documentElement.classList.add("zb-maxed");
    setTimeout(() => window.dispatchEvent(new Event("resize")), 30);
  }
  document.addEventListener("dblclick", (e) => {
    const t = e.target;
    if (!(t instanceof Element) || t.closest("input, textarea, select, button, a, [contenteditable], .zb-dw, .modal")) return;
    const card = t.closest(SEL);
    if (!card || card.closest(".zb-dw, .modal")) return;
    const top = card.getBoundingClientRect().top, inHead = t.closest(".zb-ch, .card-h, .cf-hd") && t.closest(SEL) === card;
    if (!inHead && e.clientY - top > 44) return;
    e.preventDefault();
    const sel = window.getSelection && window.getSelection(); if (sel && sel.removeAllRanges) sel.removeAllRanges();
    if (card === cur) restore(); else maximize(card);
  });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && cur) restore(); });
  window.addEventListener("hashchange", restore);
})();
