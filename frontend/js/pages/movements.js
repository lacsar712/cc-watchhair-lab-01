/* 钟表游丝校准台 · 机芯入台
 * 门闩：拓印与指纹未齐则正式徽不亮；缺证整笔回滚，残入台沉只读凭证层。 */
(function () {
  const api = "/api/movements";
  const title = "机芯入台";
  async function refresh() {
    const rows = await WH.get(api);
    const items = rows.items || [];
    const el = document.getElementById("data-table");
    if (!items.length) {
      el.innerHTML = '<p class="muted">暂无数据</p>';
    } else {
      const head = "<table><thead><tr><th>id</th><th>move_no</th><th>正式徽</th><th>status</th><th>壳号拓印</th><th>照片指纹</th></tr></thead><tbody>";
      el.innerHTML = head + items.map(r =>
        "<tr><td>" + r.id + "</td><td>" + (r.move_no ?? "") + "</td><td>" + WH.badgeFormal(r) +
        "</td><td>" + (r.status ?? "") + "</td><td>" + (r.case_mark ?? "—") +
        "</td><td>" + (r.fingerprint ?? "—") + "</td></tr>").join("") + "</tbody></table>";
    }
    const sum = await WH.get(api + "/summary");
    document.getElementById("summary-box").textContent = JSON.stringify(sum, null, 2);
    await refreshIntents();
  }
  async function refreshIntents() {
    const out = await WH.get("/api/gate/snapshot?ref=intents");
    WH.renderIntents(document.getElementById("intent-box"), out.open_intents || []);
  }
  function bind() {
    WH.wireChrome();
    document.getElementById("btn-refresh").onclick = () => refresh().catch((e) => WH.flash(e, true));
    const btnIntents = document.getElementById("btn-intents");
    if (btnIntents) btnIntents.onclick = () => refreshIntents().catch((e) => WH.flash(e, true));
    document.getElementById("action-form").onsubmit = async (e) => {
      e.preventDefault();
      try {
        const fd = new FormData(e.target);
        const body = {};
        fd.forEach((v, k) => { body[k] = v; });
        if (!body.case_mark || !body.fingerprint) {
          WH.flash(new Error("拓印与指纹未齐：入台正式不立，意图仅沉残入台凭证"), true);
        }
        await WH.post(api, body);
        WH.flash(title + "已同事务三写（主行+拓印+指纹），正式徽立", false);
        e.target.reset();
        await refresh();
      } catch (ex) {
        WH.flash(ex, true);
        await refresh();
      }
    };
    document.getElementById("btn-cross").onclick = async () => {
      try {
        const ref = document.getElementById("cross-ref").value.trim();
        const out = await WH.get("/api/gate/snapshot?ref=" + encodeURIComponent(ref));
        document.getElementById("cross-out").textContent = JSON.stringify(out.ledger || out, null, 2);
        WH.renderReadiness(document.getElementById("readiness-box"), out.readiness);
      } catch (ex) { WH.flash(ex, true); }
    };
  }
  function start() {
    bind();
    setTimeout(async () => {
      try { await WH.boot(title); await refresh(); }
      catch (e) { WH.flash(e, true); }
    }, 50);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
