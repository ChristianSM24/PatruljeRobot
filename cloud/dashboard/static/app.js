// Henter /api/state hvert 2. sekund og opdaterer siden.
// Al tekst sættes med textContent, aldrig innerHTML, så data fra robotten
// ikke kan indsætte HTML eller script på siden (XSS).
(() => {
  const app = document.getElementById("app");
  const csrf = app.dataset.csrf;
  const $ = (id) => document.getElementById(id);
  const fmt = (ts) => ts ? new Date(ts * 1000).toLocaleString("da-DK") : "–";

  function el(tag, text, cls) {
    const e = document.createElement(tag);
    if (text !== undefined) e.textContent = text;
    if (cls) e.className = cls;
    return e;
  }

  function imageButton(eventId) {
    const b = el("button", "Vis", "small");
    b.addEventListener("click", () => {
      $("viewer-img").src = "/image/" + encodeURIComponent(eventId);
      $("viewer").showModal();
    });
    return b;
  }

  async function post(url, body) {
    const r = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
      body: JSON.stringify(body || {}),
      credentials: "same-origin",
    });
    if (r.status === 401) location.href = "/login";
    return r;
  }

  function render(s) {
    $("online").textContent = s.online ? "● Online" : "○ Offline";
    $("online").className = "big " + (s.online ? "ok" : "bad");
    const st = s.status || {};
    $("state").textContent = st.state || "–";
    $("checkpoint").textContent = st.checkpoint ?? "–";
    $("battery").textContent = st.battery == null ? "ukendt" : st.battery + " %";
    $("last-seen").textContent = fmt(st.received);
    $("broker").textContent = s.broker_connected ? "forbundet" : "ikke forbundet";

    // Alarmer der ikke er kvitteret
    const banner = $("alarm-banner");
    banner.replaceChildren();
    banner.hidden = s.alarms.length === 0;
    for (const a of s.alarms) {
      const row = el("div", undefined, "alarm-row");
      row.append(el("strong", "ALARM: "), el("span",
        `${a.class} ved checkpoint ${a.checkpoint} – ${fmt(a.ts)} `));
      if (a.has_image) row.append(imageButton(a.event_id));
      if (app.dataset.role === "operator") {
        const ack = el("button", "Kvittér", "small");
        ack.addEventListener("click", async () => {
          await post(`/api/alarms/${encodeURIComponent(a.event_id)}/ack`);
          refresh();
        });
        row.append(ack);
      }
      banner.append(row);
    }

    // Fund
    const tbody = $("events");
    tbody.replaceChildren();
    if (s.events.length === 0) {
      const tr = el("tr"); const td = el("td", "Ingen fund endnu", "muted");
      td.colSpan = 5; tr.append(td); tbody.append(tr);
    }
    for (const e of s.events) {
      const tr = el("tr", undefined, e.class === "person" ? "person" : "");
      tr.append(el("td", fmt(e.ts)), el("td", e.checkpoint ?? "–"), el("td", e.class),
                el("td", Math.round(e.confidence * 100) + " %"));
      const td = el("td");
      if (e.has_image) td.append(imageButton(e.event_id)); else td.textContent = "–";
      tr.append(td);
      tbody.append(tr);
    }

    // Kommandoer
    const ul = $("commands");
    ul.replaceChildren();
    for (const c of s.commands) {
      const who = c.issued_by || "UKENDT (ikke fra dashboardet)";
      const seen = c.seen_on_broker ? "✓" : "…";
      ul.append(el("li", `${fmt(c.ts)}  ${c.cmd}  af ${who}  ${seen}`, c.issued_by ? "" : "bad"));
    }
  }

  async function refresh() {
    try {
      const r = await fetch("/api/state", { credentials: "same-origin" });
      if (r.status === 401) { location.href = "/login"; return; }
      render(await r.json());
    } catch (e) {
      $("online").textContent = "Mistet forbindelse til serveren";
    }
  }

  document.querySelectorAll("button[data-cmd]").forEach((b) =>
    b.addEventListener("click", async () => {
      const cmd = b.dataset.cmd;
      if (cmd !== "stop" && !confirm(`Send "${cmd}" til robotten?`)) return;
      const r = await post("/api/cmd", { cmd });
      const j = await r.json().catch(() => ({}));
      $("cmd-result").textContent = r.ok ? `"${cmd}" sendt` : `Fejl: ${j.error || r.status}`;
      refresh();
    }));

  $("viewer-close").addEventListener("click", () => $("viewer").close());
  refresh();
  setInterval(refresh, 2000);
})();
