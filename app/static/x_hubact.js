/* x_hubact（RJ 10-11）：有页签行（现场圈 / 质量控制、P6 计划 / 计划体检 …）的页面，把页头操作按钮挪到页签行右端，不再空占一行。
   不搬 DOM（避免和 Vue 的渲染冲突）：只量尺寸，放得下就给页头加 data-hub-up，由 CSS 绝对定位到页签行；放不下（窄屏、按钮多）就留在原处。
   页头除操作外没有可见内容时再加 data-hub-only，把页头整行收起。 */
(function () {
  if (typeof document === "undefined" || typeof document.getElementById !== "function" || typeof window === "undefined" || typeof window.addEventListener !== "function") return;   // 测试用的无 DOM 环境里不启用
  let raf = 0;
  function fit() {
    raf = 0;
    const hub = document.querySelector(".hubbar"), grow = hub ? hub.parentElement : null;   // “.grow”也是常用的占位类名，必须从页签行找它的父级
    const ph = (grow || document).querySelector("main.main .ph"), act = ph && ph.querySelector(".ph-act");
    const off = () => { if (ph) { ph.removeAttribute("data-hub-up"); ph.removeAttribute("data-hub-only"); } };
    if (!hub || !grow || !act || !act.children.length || window.innerWidth < 900 || ph.closest(".zb-dw")) return off();
    const tabs = hub.querySelectorAll(":scope > a"), last = tabs[tabs.length - 1];
    if (!last) return off();
    const g = grow.getBoundingClientRect(), h = hub.getBoundingClientRect(), main = grow.querySelector("main.main").getBoundingClientRect();
    const right = Math.max(0, g.right - main.right) + parseFloat(getComputedStyle(grow.querySelector("main.main")).paddingRight || 0);
    const room = (g.right - right) - last.getBoundingClientRect().right - 24;
    const w = act.scrollWidth;
    if (w > room) return off();
    ph.style.setProperty("--hub-top", (h.top - g.top) + "px");
    ph.style.setProperty("--hub-h", h.height + "px");
    ph.style.setProperty("--hub-right", right + "px");
    ph.setAttribute("data-hub-up", "");
    const mainEl = ph.querySelector(".ph-main"), meta = mainEl && mainEl.querySelector(".ph-meta");
    const visible = [...(mainEl ? mainEl.children : [])].some((e) => getComputedStyle(e).display !== "none" && e.textContent.trim());
    if (!visible || (meta && !meta.textContent.trim() && mainEl.children.length === 1)) ph.setAttribute("data-hub-only", ""); else ph.removeAttribute("data-hub-only");
  }
  const kick = () => { if (!raf) raf = requestAnimationFrame(fit); };
  window.addEventListener("resize", kick);
  const start = () => { const app = document.getElementById("app"); if (!app) return setTimeout(start, 200); new MutationObserver(kick).observe(app, { childList: true, subtree: true, characterData: true }); kick(); };
  start();
})();
