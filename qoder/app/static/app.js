/* 溯源 SourceTrail — single page application */
(() => {
  "use strict";

  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
  const view = $("#view");

  const PAGE_META = {
    overview: ["概览", "先看上次停在哪里，再继续。"],
    library: ["资料库", "把课程笔记、论文和实验记录变成可检索的原文。"],
    ask: ["提问", "每个要点都带编号；每个编号都回得到原句。"],
    memory: ["记忆", "PowerContext 保存你的方向、偏好、薄弱点与进度。"],
    digest: ["周报", "从本周的证据与记忆里，自动拼出组会初稿。"],
    about: ["关于", "seekdb + PowerContext 的分工与复现入口。"],
  };

  const EXAMPLES = [
    "RRF 是怎么融合向量和关键词结果的？",
    "HNSW 的 M 和 efSearch 参数应该怎么选？",
    "组会上对混合检索方案定了哪些事？",
    "ColBERT 的迟交互和普通向量检索有什么区别？",
    "Lost in the Middle 对证据排序有什么启示？",
  ];

  const state = {
    page: "overview",
    health: null,
    docs: [],
    collections: [],
    lastAsk: null,
    memories: null,
  };

  /* ------------------------------------------------------------ utils */
  const esc = (value) =>
    String(value ?? "").replace(/[&<>"']/g, (ch) => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
    }[ch]));

  const num = (value) => new Intl.NumberFormat("zh-CN").format(Number(value || 0));

  function inline(text) {
    let out = esc(text);
    out = out.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
    out = out.replace(/`([^`]+)`/g, "<code>$1</code>");
    out = out.replace(/\[([^\]]+)\]\((https?:[^)\s]+)\)/g,
      '<a class="link" href="$2" target="_blank" rel="noopener">$1</a>');
    return out;
  }

  function md(text) {
    const lines = String(text || "").split("\n");
    const out = [];
    let i = 0;
    const isBlockStart = (line) =>
      !line.trim() || /^#{1,4}\s+/.test(line) || /^\|/.test(line) ||
      /^>\s?/.test(line) || /^[-*]\s+/.test(line) || /^\d+\.\s+/.test(line) ||
      /^```/.test(line) || /^---+$/.test(line.trim());

    while (i < lines.length) {
      const line = lines[i];
      if (!line.trim()) { i += 1; continue; }

      const heading = line.match(/^(#{1,4})\s+(.*)$/);
      if (heading) {
        const level = heading[1].length;
        out.push(`<h${level}>${inline(heading[2])}</h${level}>`);
        i += 1;
        continue;
      }

      if (/^---+$/.test(line.trim())) { out.push("<hr>"); i += 1; continue; }

      if (/^```/.test(line)) {
        const buf = [];
        i += 1;
        while (i < lines.length && !/^```/.test(lines[i])) { buf.push(lines[i]); i += 1; }
        i += 1;
        out.push(`<pre><code>${esc(buf.join("\n"))}</code></pre>`);
        continue;
      }

      if (/^\|/.test(line)) {
        const rows = [];
        while (i < lines.length && /^\|/.test(lines[i])) { rows.push(lines[i]); i += 1; }
        const cells = (row) => row.replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
        const isSeparator = rows[1] && cells(rows[1]).every((c) => /^:?-{2,}:?$/.test(c));
        if (isSeparator) {
          const head = cells(rows[0]).map((c) => `<th>${inline(c)}</th>`).join("");
          const body = rows.slice(2).map((row) =>
            `<tr>${cells(row).map((c) => `<td>${inline(c)}</td>`).join("")}</tr>`).join("");
          out.push(`<table><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table>`);
        } else {
          out.push(`<p>${inline(rows.join(" "))}</p>`);
        }
        continue;
      }

      if (/^>\s?/.test(line)) {
        const buf = [];
        while (i < lines.length && /^>\s?/.test(lines[i])) {
          buf.push(lines[i].replace(/^>\s?/, ""));
          i += 1;
        }
        out.push(`<blockquote>${buf.map(inline).join("<br>")}</blockquote>`);
        continue;
      }

      if (/^[-*]\s+/.test(line)) {
        const items = [];
        while (i < lines.length && /^[-*]\s+/.test(lines[i])) {
          items.push(`<li>${inline(lines[i].replace(/^[-*]\s+/, ""))}</li>`);
          i += 1;
        }
        out.push(`<ul>${items.join("")}</ul>`);
        continue;
      }

      if (/^\d+\.\s+/.test(line)) {
        const items = [];
        while (i < lines.length && /^\d+\.\s+/.test(lines[i])) {
          items.push(`<li>${inline(lines[i].replace(/^\d+\.\s+/, ""))}</li>`);
          i += 1;
        }
        out.push(`<ol>${items.join("")}</ol>`);
        continue;
      }

      const para = [];
      while (i < lines.length && !isBlockStart(lines[i])) { para.push(lines[i]); i += 1; }
      out.push(`<p>${para.map(inline).join("<br>")}</p>`);
    }
    return out.join("\n");
  }

  let toastTimer = null;
  function toast(message, type = "ok") {
    const el = $("#toast");
    el.textContent = message;
    el.className = `toast show ${type === "error" ? "error" : ""}`;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { el.className = "toast"; }, 3200);
  }

  async function api(path, { method = "GET", body, form } = {}) {
    const options = { method, headers: {} };
    if (body) {
      options.headers["Content-Type"] = "application/json";
      options.body = JSON.stringify(body);
    }
    if (form) options.body = form;
    const response = await fetch(path, options);
    const type = response.headers.get("content-type") || "";
    const data = type.includes("json") ? await response.json() : await response.text();
    if (!response.ok) {
      const detail = (data && (data.detail || data.error)) || data || response.statusText;
      throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
    }
    return data;
  }

  function updateStatus(health) {
    if (!health) return;
    const seekdb = health.seekdb || {};
    const pc = health.powercontext || {};
    $("#dot-seekdb").className = `dot ${seekdb.ok ? "ok" : "bad"}`;
    $("#dot-pc").className = `dot ${pc.ok ? "ok" : "bad"}`;
    const sv = (seekdb.version || "").match(/seekdb-v([\d.]+)/);
    $("#seekdb-version").textContent = seekdb.ok ? (sv ? `v${sv[1]}` : "ready") : "离线";
    $("#pc-version").textContent = pc.ok ? `v${pc.version || "?"}` : "离线";
    const counts = health.counts || {};
    $("#pill-docs").textContent = `${num(counts.documents)} 篇资料`;
    $("#pill-chunks").textContent = `${num(counts.chunks)} 个证据块`;
  }

  async function refreshHealth() {
    try {
      const health = await api("/api/health");
      state.health = health;
      updateStatus(health);
    } catch (_) { /* sidebar keeps its last known state */ }
  }

  function skeleton(rows = 3) {
    return `<div class="stack">${Array.from({ length: rows }).map(() =>
      `<div class="card"><div class="skeleton" style="width:38%;margin-bottom:12px"></div>
       <div class="skeleton" style="width:78%;margin-bottom:8px"></div>
       <div class="skeleton" style="width:62%"></div></div>`).join("")}</div>`;
  }

  function errorCard(error, retry) {
    return `<div class="card"><div class="empty"><strong>这一步没有跑通</strong>
      <p>${esc(error.message || error)}</p>
      ${retry ? `<button class="btn btn-soft btn-sm" id="retry-btn">重试</button>` : ""}
    </div></div>`;
  }

  /* ------------------------------------------------------------ router */
  const routes = {
    overview: renderOverview,
    library: renderLibrary,
    ask: renderAsk,
    memory: renderMemory,
    digest: renderDigest,
    about: renderAbout,
  };

  function route() {
    const page = (location.hash || "#overview").slice(1);
    state.page = routes[page] ? page : "overview";
    const [title, subtitle] = PAGE_META[state.page];
    $("#page-title").textContent = title;
    $("#page-subtitle").textContent = subtitle;
    $$(".nav-item").forEach((item) =>
      item.classList.toggle("active", item.dataset.nav === state.page));
    window.scrollTo({ top: 0, behavior: "instant" });
    routes[state.page]();
  }

  document.addEventListener("click", (event) => {
    const nav = event.target.closest("[data-nav]");
    if (nav) {
      event.preventDefault();
      location.hash = nav.dataset.nav;
      return;
    }
    const action = event.target.closest("[data-action]");
    if (action) handleAction(action);
  });

  async function handleAction(action) {
    const kind = action.dataset.action;
    if (kind === "chunk") {
      const id = action.dataset.id;
      const box = document.getElementById(`full-${id}`);
      if (!box) return;
      if (box.dataset.loaded === "1") {
        box.hidden = !box.hidden;
        action.textContent = box.hidden ? "展开原文" : "收起原文";
        return;
      }
      action.disabled = true;
      action.textContent = "读取中…";
      try {
        const data = await api(`/api/chunks/${id}`);
        const context = (data.context || [])
          .filter((item) => item.id !== data.chunk.id)
          .map((item) => `<div class="muted small" style="margin-bottom:6px">${esc(item.heading || "")}</div>
            <div>${esc(item.content)}</div>`).join("<hr style='border:0;border-top:1px dashed var(--line)'>");
        box.innerHTML = `<div style="font-weight:500;margin-bottom:6px">${esc(data.chunk.title)} · ${esc(data.chunk.heading || "正文")}</div>
          <div>${esc(data.chunk.content)}</div>
          ${context ? `<div style="margin-top:12px;padding-top:10px;border-top:1px dashed var(--line-strong)">${context}</div>` : ""}`;
        box.dataset.loaded = "1";
        box.hidden = false;
        action.textContent = "收起原文";
      } catch (error) {
        toast(error.message, "error");
      } finally {
        action.disabled = false;
      }
      return;
    }

    if (kind === "remember") {
      if (!state.lastAsk) return;
      const map = { progress: "学习进度", weakness: "薄弱点", open_question: "待解决" };
      action.disabled = true;
      try {
        const result = await api("/api/memories/from-answer", {
          method: "POST",
          body: {
            question: state.lastAsk.question,
            kind: action.dataset.kind,
            citations: state.lastAsk.citations,
          },
        });
        const record = (result.records || [])[0];
        toast(`已写入 PowerContext：${map[action.dataset.kind] || "记忆"}${record ? ` · ${record.artifact.artifact_id}` : ""}`);
      } catch (error) {
        toast(error.message, "error");
      } finally {
        action.disabled = false;
      }
    }
  }

  /* ------------------------------------------------------------ overview */
  async function renderOverview() {
    view.innerHTML = skeleton(3);
    try {
      const data = await api("/api/overview");
      updateStatus(data.health);
      const counts = data.counts || {};
      const briefing = data.briefing || {};
      const collections = data.collections || [];
      const recent = data.recent || [];
      const items = briefing.items || [];

      view.innerHTML = `
        <section class="hero">
          <div class="hero-kicker">Personal evidence workspace</div>
          <h1>让每个结论，<br>都回得到原句。</h1>
          <p>把课程笔记、论文和实验记录放进 seekdb；提问时用向量 + 全文混合检索找到原文；
          PowerContext 记住你的方向、薄弱点和进度，下次打开直接接着做。</p>
          <div class="hero-actions">
            <button class="btn" data-nav="ask">开始一次带出处的提问</button>
            <button class="btn btn-ghost" data-nav="library">导入我的资料</button>
          </div>
        </section>

        <div class="grid-4" style="margin-bottom:18px">
          ${stat("资料", counts.documents, "篇已入库文档")}
          ${stat("证据块", counts.chunks, "可引用的原文段落")}
          ${stat("问答", counts.queries, "次带出处的检索")}
          ${stat("长期记忆", counts.memories, "条 PowerContext 记忆")}
        </div>

        <div class="grid-2">
          <section class="card">
            <div class="card-head">
              <div>
                <h3>继续上次</h3>
                <p class="card-sub">${briefing.status === "recent" ? "本次 prepare 未命中时，展示最近写入的记忆" : "PowerContext 按当前问题准备的上下文（最多 3.5KB）"}</p>
              </div>
              <span class="pill ${briefing.status === "ready" ? "green" : items.length ? "amber" : ""}">
                ${briefing.status === "ready" ? `召回 ${items.length} 条` : items.length ? `最近 ${items.length} 条` : "暂无记忆"}
              </span>
            </div>
            ${items.length ? `<div class="stack" style="gap:10px">${items.map((item, index) => `
              <div class="memory-item">
                <div class="memory-mark ${esc(item.kind || ["topic", "weakness", "progress"][index % 3])}"></div>
                <div>
                  <div class="memory-text">${esc(item.content)}</div>
                  <div class="memory-meta">${esc(item.ref || "")}</div>
                </div>
              </div>`).join("")}</div>
              <div class="row" style="margin-top:12px">
                <button class="btn btn-ghost btn-sm" data-nav="memory">管理全部记忆</button>
                <button class="btn btn-soft btn-sm" data-nav="ask">带着这些记忆提问</button>
              </div>`
              : `<div class="empty"><strong>还没有长期记忆</strong>
                  <p>在「提问」页回答后点击「记住这次学习」，或到「记忆」页手动添加。</p>
                  <button class="btn btn-soft btn-sm" data-nav="memory">去写第一条记忆</button></div>`}
          </section>

          <section class="card">
            <div class="card-head">
              <div><h3>最近问答</h3><p class="card-sub">全部记录保存在 seekdb 的 queries 表</p></div>
              <button class="btn btn-ghost btn-sm" data-nav="ask">新提问</button>
            </div>
            ${recent.length ? `<div class="stack" style="gap:0">
              ${recent.map((item) => `
                <div style="padding:11px 0;border-bottom:1px dashed var(--line)">
                  <div style="font-size:12.5px;line-height:1.6">${esc(item.question)}</div>
                  <div class="muted small" style="margin-top:3px">${esc(item.created_at)} · #${item.id}</div>
                </div>`).join("")}
              </div>` : `<div class="empty"><strong>还没有问答记录</strong><p>从示例问题开始，或先导入自己的资料。</p></div>`}
          </section>
        </div>

        <section class="card" style="margin-top:18px">
          <div class="card-head">
            <div><h3>这台机器上的技术状态</h3><p class="card-sub">数据与记忆分别落在哪里</p></div>
            <button class="btn btn-ghost btn-sm" data-nav="about">看架构</button>
          </div>
          <div class="grid-3">
            <div class="arch-box">
              <h4>seekdb</h4>
              <p>${data.health.seekdb.ok ? `已连接 ${esc(data.health.seekdb.version)}` : "未连接"}<br>
              文档、证据块、向量索引、ngram 全文索引与问答历史。</p>
            </div>
            <div class="arch-box">
              <h4>PowerContext</h4>
              <p>${data.health.powercontext.ok ? `已连接 v${esc(data.health.powercontext.version)}` : "未连接"}<br>
              scope <span class="mono small">${esc((data.health.powercontext.scope_id || "待创建").slice(0, 24))}</span></p>
            </div>
            <div class="arch-box">
              <h4>检索与回答</h4>
              <p>向量 + 全文各取 24 个候选，RRF(k=60) 融合；回答只由原文句子组成，默认不调用外部模型。</p>
            </div>
          </div>
          ${collections.length ? `<div class="row" style="margin-top:14px">
            <span class="muted small">资料分布</span>
            ${collections.map((item) => `<span class="pill">${esc(item.name)} · ${item.count}</span>`).join("")}
          </div>` : ""}
        </section>`;
    } catch (error) {
      view.innerHTML = errorCard(error, true);
      $("#retry-btn")?.addEventListener("click", renderOverview);
    }
  }

  function stat(label, value, note) {
    return `<div class="stat"><div class="stat-label">${esc(label)}</div>
      <div class="stat-value">${num(value)}</div>
      <div class="stat-note">${esc(note)}</div></div>`;
  }

  /* ------------------------------------------------------------ library */
  async function renderLibrary() {
    view.innerHTML = skeleton(2);
    let data;
    try {
      data = await api("/api/docs");
    } catch (error) {
      view.innerHTML = errorCard(error, true);
      $("#retry-btn")?.addEventListener("click", renderLibrary);
      return;
    }
    state.docs = data.items || [];
    const collections = [...new Set(state.docs.map((doc) => doc.collection))];
    state.collections = collections;

    view.innerHTML = `
      <div class="grid-2" style="align-items:start">
        <section class="card">
          <div class="card-head">
            <div><h3>导入资料</h3><p class="card-sub">支持 PDF / Markdown / TXT，自动分块并重建向量与全文索引</p></div>
          </div>
          <div class="dropzone" id="dropzone">
            <strong>把文件拖到这里，或点击选择</strong>
            <span>单文件不超过 20MB；PDF 会按页提取文字，扫描件需要先 OCR</span>
            <input type="file" id="file" accept=".pdf,.md,.markdown,.txt">
          </div>
          <div class="grid-2" style="gap:12px;margin-top:14px">
            <div class="field"><label>所属集合</label>
              <input type="text" id="upload-collection" placeholder="例如：信息检索" list="collections">
              <datalist id="collections">${collections.map((c) => `<option value="${esc(c)}">`).join("")}</datalist>
            </div>
            <div class="field"><label>标签（逗号分隔，可选）</label>
              <input type="text" id="upload-tags" placeholder="例如：RRF,混合检索">
            </div>
          </div>
          <div class="row" style="margin-top:14px">
            <button class="btn" id="upload-btn">解析并入库</button>
            <span class="muted small" id="upload-hint">入库后所有问答都可引用到块级原文</span>
          </div>
        </section>

        <section class="card">
          <div class="card-head">
            <div><h3>快捷操作</h3><p class="card-sub">示例资料与索引维护</p></div>
          </div>
          <div class="stack" style="gap:10px">
            <button class="btn btn-soft" id="seed-btn">载入 8 篇示例资料</button>
            <button class="btn btn-ghost" id="reindex-btn">重建全部向量与词频</button>
            <p class="muted small" style="margin:0">示例资料是原创的课程笔记、实验记录与组会纪要，覆盖中文技术文档的常见检索场景。重复载入会自动跳过。</p>
          </div>
          <div class="row" style="margin-top:16px">
            <span class="pill">${num(data.stats.documents)} 篇</span>
            <span class="pill">${num(data.stats.chunks)} 块</span>
            <span class="pill">${num(data.stats.queries)} 次问答</span>
          </div>
        </section>
      </div>

      <section style="margin-top:18px">
        <div class="card-head" style="margin-bottom:10px">
          <div><h3 style="font-family:var(--serif);font-size:17px;margin:0">资料清单</h3>
          <p class="card-sub" style="margin:4px 0 0">${num(state.docs.length)} 篇 · 按入库时间倒序；删除会同时移除证据块并重建索引</p></div>
        </div>
        ${state.docs.length ? `<div class="table-wrap"><table>
          <thead><tr><th>资料</th><th>类型</th><th>集合</th><th>证据块</th><th>入库时间</th><th></th></tr></thead>
          <tbody>${state.docs.map((doc) => `
            <tr>
              <td><div class="doc-title">${esc(doc.title)}</div>
                <div class="doc-sub">${esc((doc.summary || "").slice(0, 68))}${(doc.summary || "").length > 68 ? "…" : ""}</div></td>
              <td><span class="pill">${esc(doc.source_type)}</span></td>
              <td>${esc(doc.collection)}</td>
              <td class="mono">${doc.chunk_count}</td>
              <td class="muted small">${esc(doc.created_at)}</td>
              <td><button class="btn btn-danger btn-sm" data-del="${esc(doc.id)}">删除</button></td>
            </tr>`).join("")}</tbody>
        </table></div>` : `<div class="card"><div class="empty"><strong>资料库还是空的</strong>
          <p>点上面的「载入 8 篇示例资料」，或拖入自己的课程笔记。</p></div></div>`}
      </section>`;

    bindLibrary();
  }

  function bindLibrary() {
    const dropzone = $("#dropzone");
    const fileInput = $("#file");
    dropzone.addEventListener("click", () => fileInput.click());
    fileInput.addEventListener("change", () => {
      if (fileInput.files[0]) $("#upload-hint").textContent = `已选择：${fileInput.files[0].name}`;
    });
    ["dragenter", "dragover"].forEach((name) =>
      dropzone.addEventListener(name, (event) => {
        event.preventDefault();
        dropzone.classList.add("drag");
      }));
    ["dragleave", "drop"].forEach((name) =>
      dropzone.addEventListener(name, (event) => {
        event.preventDefault();
        dropzone.classList.remove("drag");
      }));
    dropzone.addEventListener("drop", (event) => {
      if (event.dataTransfer.files[0]) {
        fileInput.files = event.dataTransfer.files;
        $("#upload-hint").textContent = `已选择：${event.dataTransfer.files[0].name}`;
      }
    });

    $("#upload-btn").addEventListener("click", async (event) => {
      const file = fileInput.files[0];
      if (!file) return toast("请先选择一个文件", "error");
      const button = event.currentTarget;
      button.disabled = true;
      button.textContent = "解析、分块、建索引…";
      const form = new FormData();
      form.append("file", file);
      form.append("collection", $("#upload-collection").value.trim() || "未分类");
      form.append("tags", $("#upload-tags").value.trim());
      try {
        const result = await api("/api/docs/upload", { method: "POST", form });
        toast(result.duplicate ? "这篇资料已经在库里，未重复写入" : "已入库并建立索引");
        renderLibrary();
      } catch (error) {
        toast(error.message, "error");
        button.disabled = false;
        button.textContent = "解析并入库";
      }
    });

    $("#seed-btn").addEventListener("click", async (event) => {
      const button = event.currentTarget;
      button.disabled = true;
      button.textContent = "正在入库…";
      try {
        const result = await api("/api/seed", { method: "POST" });
        toast(`示例资料：新增 ${result.imported.length} 篇，跳过 ${result.skipped.length} 篇`);
        if (result.failed.length) toast(`有 ${result.failed.length} 篇失败：${result.failed[0].error}`, "error");
        renderLibrary();
      } catch (error) {
        toast(error.message, "error");
        button.disabled = false;
        button.textContent = "载入 8 篇示例资料";
      }
    });

    $("#reindex-btn").addEventListener("click", async (event) => {
      const button = event.currentTarget;
      button.disabled = true;
      button.textContent = "重建中…";
      try {
        const result = await api("/api/reindex", { method: "POST" });
        toast(`已重建 ${result.chunks} 个证据块、${result.terms} 个词项`);
      } catch (error) {
        toast(error.message, "error");
      } finally {
        button.disabled = false;
        button.textContent = "重建全部向量与词频";
      }
    });

    $$("[data-del]").forEach((button) =>
      button.addEventListener("click", async () => {
        if (!confirm("删除这篇资料及其全部证据块？")) return;
        try {
          await api(`/api/docs/${button.dataset.del}`, { method: "DELETE" });
          toast("已删除并重建索引");
          renderLibrary();
        } catch (error) {
          toast(error.message, "error");
        }
      }));
  }

  /* ------------------------------------------------------------ ask */
  async function renderAsk() {
    let docs = state.docs;
    if (!docs.length) {
      try { docs = (await api("/api/docs")).items || []; state.docs = docs; } catch (_) { /* ignore */ }
    }
    const collections = [...new Set(docs.map((doc) => doc.collection))];

    view.innerHTML = `
      <div class="ask-grid">
        <div class="stack">
          <section class="card">
            <div class="card-head">
              <div><h3>问你的资料</h3><p class="card-sub">检索范围是已入库的 ${num(docs.length)} 篇资料；回答默认只由原文句子组成</p></div>
              <span class="pill blue">向量 + 全文 + 过滤</span>
            </div>
            <textarea id="question" placeholder="例如：RRF 是怎么融合两路召回结果的？"></textarea>
            <div class="example-chips">${EXAMPLES.map((q) => `<button class="chip" data-example="${esc(q)}">${esc(q)}</button>`).join("")}</div>
            <div class="row" style="margin-top:14px">
              <select id="ask-collection" style="width:auto;min-width:170px">
                <option value="">全部集合</option>
                ${collections.map((c) => `<option value="${esc(c)}">${esc(c)}</option>`).join("")}
              </select>
              <button class="btn" id="ask-btn">检索并回答</button>
              <span class="muted small">Ctrl / ⌘ + Enter 提交</span>
            </div>
          </section>
          <div id="ask-result">${state.lastAsk ? "" : placeholderAsk()}</div>
        </div>
        <aside class="card trace" id="trace-panel">
          <h3>检索轨迹</h3>
          <p class="trace-sub">提问后这里会显示向量通道、全文通道与 RRF 融合的每一步。</p>
          <div class="empty"><strong>等待一次检索</strong><p>可以直观看到 seekdb 每一路返回了什么。</p></div>
        </aside>
      </div>`;

    if (state.lastAsk) renderAskResult(state.lastAsk);

    $("#ask-btn").addEventListener("click", submitAsk);
    $("#question").addEventListener("keydown", (event) => {
      if ((event.metaKey || event.ctrlKey) && event.key === "Enter") submitAsk();
    });
    $$("[data-example]").forEach((chip) =>
      chip.addEventListener("click", () => {
        $("#question").value = chip.dataset.example;
        submitAsk();
      }));
  }

  function placeholderAsk() {
    return `<section class="card"><div class="empty">
      <strong>先问一个具体的问题</strong>
      <p>推荐从示例问题开始，观察右侧的向量排名、全文排名和 RRF 融合分数。</p>
    </div></section>`;
  }

  async function submitAsk() {
    const question = $("#question").value.trim();
    if (!question) return toast("请先输入问题", "error");
    const button = $("#ask-btn");
    button.disabled = true;
    button.textContent = "检索中…";
    try {
      const data = await api("/api/ask", {
        method: "POST",
        body: { question, collection: $("#ask-collection").value || null },
      });
      state.lastAsk = data;
      renderAskResult(data);
      refreshHealth();
      document.getElementById("ask-result").scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (error) {
      toast(error.message, "error");
    } finally {
      button.disabled = false;
      button.textContent = "检索并回答";
    }
  }

  function renderAskResult(data) {
    const result = $("#ask-result");
    if (!result) return;
    const citations = data.citations || [];
    const trace = data.trace || {};
    const timings = trace.timings_ms || {};
    const methods = {
      extractive: ["原文抽取", "green"],
      "llm-with-citations": ["模型改写 · 强制引用", "accent"],
      "no-evidence": ["无证据", "amber"],
    };
    const [methodLabel, methodClass] = methods[data.method] || [data.method, ""];

    result.innerHTML = `
      <section class="answer-card">
        <div class="answer-head">
          <span class="pill ${methodClass}">${esc(methodLabel)}</span>
          <span class="pill">${num(data.latency_ms)} ms</span>
          <span class="pill">${citations.length} 条证据</span>
          <span class="muted small">#${data.query_id} · ${esc(data.question)}</span>
        </div>
        ${(data.memories || []).length ? `<div class="memory-chips" style="padding-top:14px">
          ${data.memories.map((item) => `<span class="memory-chip" title="${esc(item.ref || "")}">记忆 · ${esc(item.text)}</span>`).join("")}
        </div>` : ""}
        ${data.memory_error ? `<div class="memory-chips" style="padding-top:14px">
          <span class="pill amber">记忆未参与：PowerContext 暂不可用</span></div>` : ""}
        <div class="answer-body">${md(data.answer)}</div>
        <div class="answer-actions">
          <button class="btn btn-soft btn-sm" data-action="remember" data-kind="progress">记住这次学习</button>
          <button class="btn btn-ghost btn-sm" data-action="remember" data-kind="weakness">标记为薄弱点</button>
          <button class="btn btn-ghost btn-sm" data-action="remember" data-kind="open_question">存为待解决</button>
          <span class="muted small">写入后可在「记忆」页看到 artifact 引用</span>
        </div>
        ${citations.length ? `<div style="padding:0 20px 20px">
          <div class="muted small" style="margin-bottom:2px">证据卡片 · 编号与回答中的 [n] 对应</div>
          <div class="evidence-list">
            ${citations.map((item) => `
              <article class="evidence">
                <div class="evidence-head">
                  <span class="evidence-index">[${item.index}]</span>
                  <span class="evidence-title">《${esc(item.title)}》</span>
                  <span class="evidence-meta">${esc(item.heading || "正文")} · ${esc(item.collection)} · ${esc(item.source_type)}</span>
                </div>
                <p class="evidence-text">${esc(item.snippet)}</p>
                <div class="evidence-foot">
                  <button class="btn btn-ghost btn-sm" data-action="chunk" data-id="${item.chunk_id}">展开原文</button>
                  <span class="rank-badge">RRF ${item.rrf} · 向量 #${item.ranks?.vector ?? "-"} · 全文 #${item.ranks?.fulltext ?? "-"}</span>
                </div>
                <div class="evidence-full" id="full-${item.chunk_id}" hidden></div>
              </article>`).join("")}
          </div>
        </div>` : ""}
      </section>`;

    const panel = $("#trace-panel");
    if (panel) {
      panel.innerHTML = `
        <h3>检索轨迹</h3>
        <p class="trace-sub">seekdb 同一条查询里完成向量召回、ngram 全文召回与结构化过滤，再在应用层做 RRF。</p>
        <div class="trace-metrics">
          <div class="metric"><span>请求总耗时</span><b>${num(data.latency_ms)} ms</b></div>
          <div class="metric"><span>检索耗时</span><b>${timings.total ?? "-"} ms</b></div>
          <div class="metric"><span>记忆准备</span><b>${trace.memory_ms ?? "-"} ms</b></div>
          <div class="metric"><span>向量 / 全文</span><b>${trace.candidate_counts?.vector ?? 0} / ${trace.candidate_counts?.fulltext ?? 0}</b></div>
          <div class="metric"><span>融合候选</span><b>${trace.candidate_counts?.fused ?? 0}</b></div>
          <div class="metric"><span>全文模式</span><b>${esc(trace.fulltext_mode || "-")}</b></div>
        </div>
        <div class="trace-block">
          <div class="trace-title"><b>RRF 融合（k=${trace.rrf_k || 60}）</b><span class="muted">标题命中加权</span></div>
          <div class="muted small" style="margin:-2px 0 6px">最终分 = RRF + 小节/标题命中（≤0.02）− 习题惩罚（0.006）</div>
          ${(trace.fused || []).map((item, index) => `
            <div class="trace-row">
              <span class="trace-rank">#${index + 1}</span>
              <span class="trace-name" title="${esc(item.title)} · ${esc(item.heading)}">${esc(item.title)} · ${esc(item.heading)}</span>
              <span class="trace-score">${item.final ?? item.rrf}</span>
            </div>`).join("") || `<div class="muted small">没有融合结果</div>`}
        </div>
        <div class="trace-block">
          <div class="trace-title"><b>向量通道</b><span class="muted">${timings.vector ?? "-"} ms</span></div>
          ${(trace.vector || []).slice(0, 8).map((item) => `
            <div class="trace-row">
              <span class="trace-rank">${item.rank}</span>
              <span class="trace-name" title="${esc(item.snippet)}">${esc(item.title)} · ${esc(item.heading)}</span>
              <span class="trace-score">${item.score}</span>
            </div>`).join("") || `<div class="muted small">没有向量候选</div>`}
        </div>
        <div class="trace-block">
          <div class="trace-title"><b>全文通道</b><span class="muted">${timings.fulltext ?? "-"} ms</span></div>
          ${(trace.fulltext || []).slice(0, 8).map((item) => `
            <div class="trace-row">
              <span class="trace-rank">${item.rank}</span>
              <span class="trace-name" title="${esc(item.snippet)}">${esc(item.title)} · ${esc(item.heading)}</span>
              <span class="trace-score">${item.score}</span>
            </div>`).join("") || `<div class="muted small">没有全文候选</div>`}
        </div>
        <div class="trace-block">
          <div class="trace-title"><b>过滤条件</b></div>
          <div class="muted small">集合：${esc(trace.filters?.collection || "全部")} · 标签：${esc(trace.filters?.tags || "无")}</div>
        </div>`;
    }
  }

  /* ------------------------------------------------------------ memory */
  async function renderMemory() {
    view.innerHTML = skeleton(2);
    let data;
    try {
      data = await api("/api/memories");
    } catch (error) {
      view.innerHTML = errorCard(error, true);
      $("#retry-btn")?.addEventListener("click", renderMemory);
      return;
    }
    state.memories = data;
    const kinds = data.kinds || {};
    const items = data.items || [];
    const groups = {};
    items.forEach((item) => {
      (groups[item.kind] = groups[item.kind] || []).push(item);
    });
    const order = ["topic", "preference", "weakness", "progress", "open_question", "note"];

    view.innerHTML = `
      <div class="grid-2" style="align-items:start">
        <section class="card">
          <div class="card-head">
            <div><h3>写入一条长期记忆</h3>
              <p class="card-sub">记忆保存在 PowerContext；这里只是入口，不存本地</p></div>
            <span class="pill green">scope ${esc((data.scope_id || "").slice(0, 18))}</span>
          </div>
          <div class="grid-2" style="gap:12px">
            <div class="field"><label>类型</label>
              <select id="memory-kind">${order.map((kind) =>
                `<option value="${kind}">${esc(kinds[kind] || kind)}</option>`).join("")}</select>
            </div>
            <div class="field"><label>一句话说明</label>
              <input type="text" id="memory-short" placeholder="可选：这条记忆解决什么问题">
            </div>
          </div>
          <div class="field" style="margin-top:12px"><label>内容</label>
            <textarea id="memory-text" placeholder="例如：我的研究方向是证据可追溯的混合检索，回答时先给结论再列原文出处。"></textarea>
          </div>
          <div class="row" style="margin-top:12px">
            <button class="btn" id="memory-add">写入 PowerContext</button>
            <span class="muted small">显式写入不依赖模型，离线也能用</span>
          </div>
        </section>

        <section class="card">
          <div class="card-head">
            <div><h3>记忆检索</h3><p class="card-sub">走 PowerContext 的 /v1/atomic-memory/search</p></div>
          </div>
          <div class="row">
            <input type="search" id="memory-q" placeholder="输入关键词，例如 RRF" style="flex:1;min-width:180px">
            <button class="btn btn-ghost" id="memory-search">检索</button>
          </div>
          <div id="memory-hits" style="margin-top:14px"></div>
          <div class="row" style="margin-top:16px">
            <span class="pill">${items.length} 条活跃记忆</span>
            <span class="pill blue">${esc(data.url || "")}</span>
          </div>
          <p class="muted small" style="margin:12px 0 0">这 ${items.length} 条记忆就是跨会话复用的依据：新开会话时，/v1/context/prepare 会按当前问题从中挑选。</p>
        </section>
      </div>

      <section style="margin-top:18px">
        <div class="card-head" style="margin-bottom:10px">
          <div><h3 style="font-family:var(--serif);font-size:17px;margin:0">全部记忆</h3>
          <p class="card-sub" style="margin:4px 0 0">按类型分组；引用格式为 family/artifact_id@revision，可在 PowerContext 中回查</p></div>
        </div>
        ${items.length ? order.filter((kind) => groups[kind]?.length).map((kind) => `
          <div class="memory-group">
            <h4>${esc(kinds[kind] || kind)} · ${groups[kind].length}</h4>
            ${groups[kind].map((item) => `
              <div class="memory-item">
                <div class="memory-mark ${esc(item.kind)}"></div>
                <div>
                  <div class="memory-text">${esc(item.text)}</div>
                  <div class="memory-meta">${esc(item.ref || "")} · ${esc(item.state)}</div>
                </div>
              </div>`).join("")}
          </div>`).join("") : `<div class="card"><div class="empty"><strong>还没有记忆</strong>
            <p>先在「提问」页问一次，然后点击「记住这次学习」。</p></div></div>`}
      </section>`;

    $("#memory-add").addEventListener("click", async (event) => {
      const text = $("#memory-text").value.trim();
      if (!text) return toast("先写点内容", "error");
      const button = event.currentTarget;
      button.disabled = true;
      button.textContent = "写入中…";
      try {
        const result = await api("/api/memories", {
          method: "POST",
          body: { kind: $("#memory-kind").value, text },
        });
        const record = (result.records || [])[0];
        toast(`已写入${record ? `：${record.artifact.artifact_id}` : ""}`);
        renderMemory();
      } catch (error) {
        toast(error.message, "error");
        button.disabled = false;
        button.textContent = "写入 PowerContext";
      }
    });

    $("#memory-search").addEventListener("click", async () => {
      const query = $("#memory-q").value.trim();
      if (!query) return;
      const box = $("#memory-hits");
      box.innerHTML = `<div class="muted small">检索中…</div>`;
      try {
        const result = await api(`/api/memories/search?q=${encodeURIComponent(query)}`);
        box.innerHTML = (result.items || []).length
          ? result.items.map((item) => `
            <div class="memory-item" style="background:var(--panel-2)">
              <div class="memory-mark ${esc(item.kind)}"></div>
              <div><div class="memory-text">${esc(item.text)}</div>
                <div class="memory-meta">score ${item.score} · ${esc((item.matched_by || []).join(", "))}</div></div>
            </div>`).join("")
          : `<div class="muted small">没有命中；换一个关键词，或先写入一条记忆。</div>`;
      } catch (error) {
        box.innerHTML = `<div class="muted small">${esc(error.message)}</div>`;
      }
    });
  }

  /* ------------------------------------------------------------ digest */
  async function renderDigest() {
    view.innerHTML = `
      <div class="grid-2" style="align-items:start">
        <section class="card">
          <div class="card-head">
            <div><h3>生成本周组会初稿</h3>
              <p class="card-sub">汇总本周入库资料、问答与 PowerContext 记忆，输出可编辑的 Markdown</p></div>
          </div>
          <div class="row">
            <select id="digest-days" style="width:auto">
              <option value="7">最近 7 天</option>
              <option value="14">最近 14 天</option>
              <option value="30">最近 30 天</option>
            </select>
            <button class="btn" id="digest-btn">生成周报</button>
            <span class="muted small">不调用外部模型，按模板汇总</span>
          </div>
          <div id="digest-stats" style="margin-top:16px"></div>
        </section>
        <section class="card">
          <div class="card-head"><div><h3>说明</h3></div></div>
          <ul class="tech-list">
            <li>「读过的资料」来自 seekdb 的 documents 表。</li>
            <li>「已解决的问题」来自 queries 表，保留每次回答与引用。</li>
            <li>「仍待解决」「下周建议」来自 PowerContext 的薄弱点与待解决记忆。</li>
            <li>生成后可以直接下载 .md，粘进组会文档或周报系统。</li>
          </ul>
        </section>
      </div>
      <section id="digest-output" style="margin-top:18px"></section>`;

    $("#digest-btn").addEventListener("click", async (event) => {
      const button = event.currentTarget;
      button.disabled = true;
      button.textContent = "汇总中…";
      try {
        const data = await api("/api/digest", { method: "POST", body: { days: Number($("#digest-days").value) } });
        state.digest = data;
        $("#digest-stats").innerHTML = `
          <div class="grid-4">
            ${stat("资料", data.stats.documents, "本周新增")}
            ${stat("问答", data.stats.queries, "本周完成")}
            ${stat("记忆", data.stats.memories, "参与汇总")}
            ${stat("证据块", data.stats.chunks, "全库")}
          </div>`;
        $("#digest-output").innerHTML = `
          <div class="row" style="margin-bottom:12px">
            <button class="btn btn-soft btn-sm" id="digest-download">下载 Markdown</button>
            <button class="btn btn-ghost btn-sm" id="digest-copy">复制全文</button>
            <span class="muted small">${esc((data.since || "").replace("T", " ").slice(0, 16))} 起</span>
          </div>
          <article class="digest-preview">${md(data.markdown)}</article>`;
        $("#digest-download").addEventListener("click", () => {
          const blob = new Blob([data.markdown], { type: "text/markdown;charset=utf-8" });
          const url = URL.createObjectURL(blob);
          const link = document.createElement("a");
          link.href = url;
          link.download = `溯源周报-${new Date().toISOString().slice(0, 10)}.md`;
          link.click();
          URL.revokeObjectURL(url);
        });
        $("#digest-copy").addEventListener("click", async () => {
          await navigator.clipboard.writeText(data.markdown);
          toast("已复制到剪贴板");
        });
      } catch (error) {
        toast(error.message, "error");
      } finally {
        button.disabled = false;
        button.textContent = "生成周报";
      }
    });
  }

  /* ------------------------------------------------------------ about */
  async function renderAbout() {
    let health = state.health;
    try { health = await api("/api/health"); updateStatus(health); } catch (_) { /* ignore */ }
    const seekdb = health?.seekdb || {};
    const pc = health?.powercontext || {};
    view.innerHTML = `
      <section class="card">
        <div class="card-head">
          <div><h3>为什么是「溯源」</h3>
            <p class="card-sub">科研与复习里最耗时的不是读，而是“找不到原句”和“每次都要重新讲背景”</p></div>
          <span class="pill accent">Qoder × OceanBase</span>
        </div>
        <p style="font-size:13.5px;line-height:1.9;margin:0;color:var(--ink-2);max-width:860px">
          把课程笔记、论文、实验记录导入后，系统在 seekdb 里同时建立向量索引与中文 ngram 全文索引；
          提问时两路各召回 24 个候选，用 RRF 融合，回答只抽取原文句子并给到块级引用。
          PowerContext 负责另一件事：把你的研究方向、回答偏好、薄弱点和没解决的问题存成长期记忆，
          新开会话时按当前问题准备一段有预算上限的上下文，让下一次提问不用从零开始。
        </p>
        <div class="flow">
          <span>PDF / 笔记</span><i>→</i><span>分块 + 向量化</span><i>→</i><span>seekdb（向量 + 全文 + 过滤）</span>
          <i>→</i><span>RRF 融合</span><i>→</i><span>带引用回答</span><i>↔</i><span>PowerContext 记忆</span>
        </div>
      </section>

      <div class="grid-2" style="margin-top:18px">
        <section class="card">
          <h3>seekdb 在这里做什么</h3>
          <ul class="tech-list">
            <li><b>存储：</b>documents / chunks / queries / term_df 四张业务表，全部走 MySQL 协议。</li>
            <li><b>向量：</b>chunks.embedding 为 VECTOR(${health?.embedding?.dim || 1024})，HNSW 向量索引，余弦距离。</li>
            <li><b>全文：</b>chunks.content 上的 ngram 全文索引，中文不依赖外部分词服务。</li>
            <li><b>混合：</b>同一套过滤条件下推两路查询，返回排名后做 RRF；每步耗时写进检索轨迹。</li>
            <li><b>可核对：</b>任何 MySQL 客户端都能直接查表，验证答案引用的 chunk 是否存在。</li>
          </ul>
          <div class="kv" style="margin-top:14px">
            <dt>连接</dt><dd>${esc(seekdb.host || "127.0.0.1:2881")}</dd>
            <dt>版本</dt><dd>${esc(seekdb.version || "未连接")}</dd>
            <dt>数据库</dt><dd class="mono">${esc(seekdb.database || "")}</dd>
          </div>
        </section>

        <section class="card">
          <h3>PowerContext 在这里做什么</h3>
          <ul class="tech-list">
            <li><b>写入：</b>显式的 /v1/memory/remember，类型包括 topic / preference / weakness / progress / open_question。</li>
            <li><b>召回：</b>每次提问前调用 /v1/context/prepare，返回带 artifact 引用的有界上下文。</li>
            <li><b>检索：</b>记忆页可走 /v1/atomic-memory/search，按文本相关度找历史记忆。</li>
            <li><b>复用：</b>重启应用后 scope 不变，记忆仍在；这正是“下次打开直接继续”的依据。</li>
            <li><b>隔离：</b>一个 scope 对应一个人的学习空间，数据按 scope 隔离。</li>
          </ul>
          <div class="kv" style="margin-top:14px">
            <dt>服务地址</dt><dd>${esc(pc.url || "http://127.0.0.1:8001")}</dd>
            <dt>版本</dt><dd>${esc(pc.version || "未连接")}</dd>
            <dt>scope</dt><dd class="mono">${esc(pc.scope_id || "待创建")}</dd>
          </div>
        </section>
      </div>

      <section class="card" style="margin-top:18px">
        <h3>怎么复现</h3>
        <div class="arch">
          <div class="arch-box"><h4>1. 启动依赖</h4><p>docker compose 拉起 seekdb 与 PowerContext；或连接已有实例，改 .env 即可。</p></div>
          <div class="arch-box"><h4>2. 启动应用</h4><p>pip install -r requirements.txt，python -m uvicorn app.main:app。</p></div>
          <div class="arch-box"><h4>3. 验证</h4><p>载入示例资料 → 提一个带专有名词的问题 → 展开检索轨迹与原文 → 记住这次学习 → 重启再看。</p></div>
        </div>
        <p class="muted small" style="margin:14px 0 0">
          完整运行说明见 <span class="mono">qoder/docs/runbook.md</span>，验证样例见
          <span class="mono">qoder/docs/validation.md</span>，开发记录见
          <span class="mono">qoder/docs/qoder-dev-record.md</span>。
        </p>
      </section>`;

    // 本地文档链接只在开发环境有效，这里保留为路径文本，避免 404。
  }

  /* ------------------------------------------------------------ boot */
  async function boot() {
    await refreshHealth();
    route();
    setInterval(refreshHealth, 45000);
  }

  window.addEventListener("hashchange", route);
  boot();
})();