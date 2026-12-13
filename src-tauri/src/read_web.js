(function readWeb(search, query) {
  if (!document.body || document.readyState === "loading") return null;
  if (location.pathname.startsWith("/sorry/") || document.querySelector("#captcha-form, #challenge-running, #recaptcha") ||
      /unusual traffic|비정상적인 트래픽|verify you are human/i.test(document.body.innerText.slice(0, 800))) return { blocked: true };
  const clean = s => s.replace(/\s+/g, " ").trim();
  function asIcon(image) {
    if (!image?.naturalWidth || !image.naturalHeight) return;
    try {
      const canvas = document.createElement("canvas");
      canvas.width = canvas.height = 32;
      canvas.getContext("2d").drawImage(image, 0, 0, 32, 32);
      return canvas.toDataURL("image/png");
    } catch { return undefined; }
  }
  if (search) {
    const hits = new Map();
    for (const heading of document.querySelectorAll("h3,[role=heading],a > div.BNeawe")) {
      const link = heading.closest("a[href]") || heading.querySelector("a[href]");
      if (!link) continue;
      try {
        let url = new URL(link.href);
        const redirect = url.origin === location.origin && url.pathname === "/url";
        if (redirect) {
          const target = url.searchParams.get("q") || url.searchParams.get("url") || "";
          if (target.startsWith("https://")) url = new URL(target);
          else if (!target || target.includes(":")) continue;
        }
        if (url.protocol !== "https:" || (!redirect && url.origin === location.origin)) continue;
        url.hash = "";
        const title = clean(heading.innerText).slice(0, 180);
        const icon = asIcon(link.querySelector?.("img"));
        const host = link.innerText?.split("\n").map(s => s.trim().split(/\s|›/)[0])
          .find(s => /^(?:[\w-]+\.)+[a-z]{2,}$/i.test(s));
        if (title) hits.set(url.href, {title, url: url.href, icon, host});
        if (hits.size === 10) break;
      } catch {}
    }
    return hits.size ? { hits: [...hits.values()] } : null;
  }
  if (location.hostname === "www.google.com" && location.pathname === "/url") return null;
  // Reuse the reader's polling cycle. Only rasterized pixels leave this page.
  const key = Symbol.for("dume.pageIcon");
  if (!window[key]) {
    const paths = [...document.querySelectorAll('link[rel~="icon" i],link[rel="apple-touch-icon" i]')]
      .map(node => node.href).filter(href => href.startsWith(location.origin + "/") || href.startsWith("data:image/"));
    const image = new Image();
    const state = window[key] = { started: performance.now(), finished: false };
    const queue = [...new Set([...paths.slice(0, 2), location.origin + "/favicon.ico"])];
    image.referrerPolicy = "no-referrer";
    image.onload = () => { state.icon = asIcon(image); state.finished = true; };
    image.onerror = () => {
      if (queue.length) image.src = queue.shift();
      else state.finished = true;
    };
    image.src = queue.shift();
  }
  const favicon = window[key];
  if (!favicon.finished && performance.now() - favicon.started < 450) return null;
  const root = document.querySelector("article") || document.querySelector("main,[role=main]") || document.body;
  let text = root.innerText;
  const headline = clean(root.querySelector("h1")?.innerText || "");
  const description = clean(document.querySelector('meta[name="description"]')?.content || "");
  const highlights = [...root.querySelectorAll("time,h1,h2,a,button,strong")].slice(0, 350)
    .filter(node => node.innerText.length <= 160 && /\d+\.\d+\.\d+|latest|stable|최신|출시일/i.test(node.innerText))
    .map(node => clean(node.closest("tr,li,p")?.innerText || node.innerText).slice(0, 150))
    .slice(0, 5).join(" · ").slice(0, 400);
  for (const node of document.querySelectorAll('script[type="application/ld+json"]')) {
    try {
      const obj = JSON.parse(node.textContent);
      for (const entry of [].concat(obj["@graph"] || obj)) {
        if (typeof entry.articleBody === "string" && entry.articleBody.length > 300) {
          text = entry.articleBody;
          break;
        }
      }
    } catch {}
  }
  const terms = query.toLowerCase().split(/\s+/).filter(s => s.length > 1);
  const rows = [...new Set(text.slice(0, 120000).split(/\n+/).map(clean))]
    .filter(line => line.length >= 5).flatMap(line => line.match(/.{1,700}/gu) || [])
    .map((line, i) => ({line, i, score: terms.filter(t => line.toLowerCase().includes(t)).length}));
  const selected = rows.sort((a,b) => b.score - a.score);
  let remaining = 3000;
  const parts = [];
  for (const row of selected) {
    if (remaining <= 0) break;
    parts.push({...row, line: row.line.slice(0,remaining)});
    remaining -= row.line.length + 1;
  }
  const content = [highlights,headline,description.slice(0,200), ...parts.sort((a,b) => a.i - b.i).map(r => r.line)].join("\n").trim();
  if (content.length < 300) return document.readyState === "complete" ? {empty:true} : null;
  return {content, title: clean(document.title).slice(0,180), icon: favicon.icon};
})
