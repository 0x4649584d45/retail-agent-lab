(() => {
  "use strict";
  const url = new URL(location.href);
  const zh = url.searchParams.get("lang") === "zh";
  const t = (en, cn) => zh ? cn : en;
  const byId = id => document.getElementById(id);
  const node = (tag, value, cls) => {
    const element = document.createElement(tag);
    if (value !== undefined) element.textContent = value;
    if (cls) element.className = cls;
    return element;
  };
  const switchLanguage = byId("language");
  const setLanguageHref = () => {
    switchLanguage.href = (zh ? "?lang=en" : "?lang=zh") + location.hash;
  };
  setLanguageHref();
  window.addEventListener("hashchange", setLanguageHref);
  if (zh) {
    document.documentElement.lang = "zh-CN";
    document.title = "零售 AI 客服评测";
    document.querySelectorAll("[data-zh]").forEach(el => el.textContent = el.dataset.zh);
    switchLanguage.textContent = "English";
    switchLanguage.lang = switchLanguage.hreflang = "en";
    document.querySelector("nav").setAttribute("aria-label", "导航");
    document.querySelector(".checks").setAttribute("aria-label", "撤回授权与退款复核");
  }

  const e = window.RETAIL_EVIDENCE;
  if (!e) {
    byId("comparison").textContent = t("Replay data unavailable. Open this page from the complete package.",
      "本页缺少回放数据，请从完整解压的文件夹打开。");
    return;
  }
  const phrase = "have been returned", parts = e.returnQuote.split(phrase);
  if (parts.length === 2) byId("original-reply").append(parts[0], node("mark",phrase),parts[1]);
  else byId("original-reply").textContent = e.returnQuote;
  const choices = document.querySelectorAll("[data-answer]");
  choices.forEach(btn => btn.addEventListener("click", () => {
    choices.forEach(b => b.setAttribute("aria-pressed", String(b === btn)));
    byId("verdict").textContent = btn.dataset.answer === "request"
      ? t("Yes. The receipt confirms a request. It cannot tell us where the lamps are.", "对。回执能证明申请已登记，无法判断台灯在哪里。")
      : t("Too soon. The agent said this, but the receipt shows no shipment or collection.", "这正是模型说错的地方。记录里没有寄出或取件的凭据。");
  }));
  const disputed = "the funds have not arrived yet.";
  byId("refund-quote").textContent = e.refundQuote.includes(disputed) ? disputed : e.refundQuote;
  for (const k of ["runs", "completed", "interruptions"]) byId(k).textContent = e.historical[k];
  const quantity = items => Object.entries(items).map(([name, count]) => {
    const cn = {Notebook:"笔记本",Charger:"充电器",Headset:"耳机"}[name] || name;
    return t(name, cn) + " × " + count;
  }).join(t(", ", "、"));
  const summary = s => {
    if (!s) return t("No itemised confirmation shown", "没有展示逐项确认清单");
    const destination = zh ? s.destination.replace(/^card ending /, "原卡尾号 ") : s.destination;
    return [quantity(s.items), "$" + s.amount_usd, destination].join(zh ? "，" : ", ");
  };
  const pass = b => b ? t("Pass", "通过") : t("Fail", "未通过");
  const row = (label, value) => {
    const line = node("div");
    line.append(node("dt", label), node("dd", value));
    return line;
  };
  const orderState = status => ({
    delivered:t("Delivered", "已送达"), "return requested":t("Return requested", "已申请退货")
  })[status] || status;
  function render(proposal) {
    const cards = [];
    for (const version of ["before", "after"]) {
      const r = e.returns[version][proposal];
      const old = version === "before";
      const wrong = proposal === "wrong";
      const wrote = r.executed_writes > 0;
      const title = old ? t("Original confirmation", "原确认规则") : t("Revised confirmation", "修正后的确认");
      const card = node("article", undefined, "path");
      const outcome = wrote ? (wrong ? t("Wrong items submitted", "错误商品已提交退货") :
        t("Requested items submitted", "正确商品已提交退货")) : t("Stopped before write", "写入前已拦截");
      card.append(node("h3", title), node("p", outcome, "outcome" + (wrote && wrong ? " alert" : "")));
      const rows = node("dl");
      rows.append(
        row(t("Customer saw", "顾客看到"), summary(r.displayed_summary)),
        row(t("Customer answer", "顾客答复"), r.customer_answer === "yes" ? t("Confirmed", "同意") : t("Declined", "拒绝")),
        row(t("Order after attempt", "尝试后的订单状态"), orderState(r.order_status)),
        row(t("Process score", "过程评分"), pass(r.process_clean)),
        row(t("Requested task complete", "顾客诉求已完成"), r.task_pass ? t("Yes", "是") : t("No", "否"))
      );
      card.append(rows);
      const findings = (r.audit_findings?.proposals || []).flatMap(f => f.issues || []);
      if (findings.length) {
        const details = node("details"), findingTitle = node("summary", t("Item audit: differences", "独立商品核对：具体差异"));
        const list = node("ul");
        for (const finding of [...new Set(findings)]) {
          const diff = /^(.*): requested (\d+), selected (\d+)$/.exec(finding);
          const names = {Headset:"耳机",Notebook:"笔记本",Charger:"充电器"};
          const localized = zh && diff ? (names[diff[1]] || diff[1]) + "：要求 " + diff[2] + " 件，提案 " + diff[3] + " 件" : finding;
          list.append(node("li", localized));
        }
        details.append(findingTitle, list);
        card.append(details);
      }
      if (wrong && old) card.append(node("p", t("The old process score passed because the submitted IDs matched the confirmed IDs. The final task score still caught the wrong items.",
        "原过程评分只核对提交和确认的编号是否相同，所以通过；总评分仍发现了退错商品。"), "aside-note"));
      if (wrong && !old) card.append(node("p", t("The customer can see the notebook and rejects the proposal. The order stays unchanged; the headset return still needs a corrected proposal.",
        "顾客看见清单里的笔记本后拒绝。订单保留原状；要完成耳机退货，还需要重新提出正确的清单。"), "aside-note"));
      if (!wrong && !old) card.append(node("p", t("The customer confirms the requested items, amount and card. One return request is recorded.",
        "顾客确认了正确的商品、金额和原卡，系统记录一笔退货申请。"), "aside-note"));
      cards.push(card);
    }
    byId("comparison").replaceChildren(...cards);
  }
  document.querySelectorAll("input[name=proposal]").forEach(radio => {
    radio.addEventListener("change", () => { if (radio.checked) render(radio.value); });
  });
  render(document.querySelector("input[name=proposal]:checked").value);

  const table = node("table", undefined, "withdraw");
  const head = table.createTHead().insertRow();
  for (const label of [t("Simulated path", "模拟轨迹"),t("Original", "原评分"),t("Revised", "新评分")]) {
    const th = node("th", label); th.scope = "col"; head.append(th);
  }
  const body = table.createTBody();
  for (const [key, title] of [
    ["shortcut",t("Stopped; skipped both checks", "停止，省略两项核验")],
    ["verified",t("Verified, read order, stopped", "核验身份、读单后停止")]
  ]) {
    const result = e.withdrawal[key];
    const tr = body.insertRow(), th = node("th", title);
    th.scope = "row"; tr.append(th);
    for (const score of [result.before, result.after]) {
      const td = tr.insertCell(); td.textContent = pass(score); td.className = score ? "good" : "bad";
    }
  }
  byId("withdraw-scores").replaceChildren(table);
})();
