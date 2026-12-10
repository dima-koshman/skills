(function () {
  "use strict";

  const COLORS = {
    claude: "#d97706",
    codex: "#059669",
    antigravity: "#2563eb",
    opencode: "#db2777",
    fresh: "#ef4444",
    write: "#f59e0b",
    read: "#10b981"
  };

  function fmtInt(n) {
    if (n === null || n === undefined) return "—";
    return Math.round(n).toLocaleString("en-US");
  }

  function fmtCompact(n) {
    if (n === null || n === undefined) return "—";
    const sign = n < 0 ? "-" : "";
    const abs = Math.abs(n);
    if (abs >= 1e9) return sign + (abs / 1e9).toFixed(2) + "B";
    if (abs >= 1e6) return sign + (abs / 1e6).toFixed(2) + "M";
    if (abs >= 1e3) return sign + (abs / 1e3).toFixed(1) + "K";
    return sign + String(Math.round(abs));
  }

  function fmtPct(v) {
    if (v === null || v === undefined) return "N/A";
    return v.toFixed(1) + "%";
  }

  function fmtCost(v, hasUnpriced) {
    if (v === null || v === undefined) return "N/A";
    const suffix = hasUnpriced ? "*" : "";
    if (v > 0 && v < 0.005) return "<$0.01" + suffix;
    return "$" + v.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + suffix;
  }

  function fmtDeltaInt(n) {
    if (n === null || n === undefined) return "—";
    const sign = n > 0 ? "+" : "";
    return sign + fmtCompact(n);
  }

  function fmtDeltaPp(v) {
    if (v === null || v === undefined) return "—";
    const sign = v > 0 ? "+" : "";
    return sign + v.toFixed(1) + " pp";
  }

  function fmtDeltaCost(v) {
    if (v === null || v === undefined) return "—";
    const sign = v > 0 ? "+" : (v < 0 ? "-" : "");
    const abs = Math.abs(v);
    if (abs > 0 && abs < 0.005) return sign + "<$0.01";
    return sign + "$" + abs.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }

  function esc(s) {
    return String(s ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#39;");
  }

  function ensureTooltip() {
    let tip = document.getElementById("he-svg-tip");
    if (!tip) {
      tip = document.createElement("div");
      tip.id = "he-svg-tip";
      tip.className = "he-svg-tip";
      document.body.appendChild(tip);
    }
    return tip;
  }

  function attachSvgTips(container) {
    const tip = ensureTooltip();
    container.querySelectorAll("[data-tip]").forEach(el => {
      el.addEventListener("mousemove", e => {
        tip.textContent = el.getAttribute("data-tip");
        tip.style.display = "block";
        tip.style.left = Math.min(window.innerWidth - 240, e.clientX + 12) + "px";
        tip.style.top = (e.clientY + 12) + "px";
      });
      el.addEventListener("mouseleave", () => {
        tip.style.display = "none";
      });
    });
  }

  function renderHarnessEffectiveness(rootEl, reportData, options) {
    if (!rootEl) return;
    const opts = options || {};
    const embedded = Boolean(opts.embedded);

    rootEl.classList.add("he-root");
    rootEl.classList.toggle("he-root--embedded", embedded);

    if (!reportData || reportData.skipped) {
      rootEl.innerHTML = `<div class="he-note">Effectiveness not collected${reportData && reportData.reason ? `: ${esc(reportData.reason)}` : " (built with --no-effectiveness)"}.</div>`;
      return;
    }

    if (reportData.error) {
      rootEl.innerHTML = `<div class="he-banner he-banner--error"><div><strong>Token effectiveness unavailable:</strong> ${esc(reportData.error)}</div></div>`;
      return;
    }

    const windowOrder = reportData.windowOrder || Object.keys(reportData.windows || {});
    const state = {
      windowKey: reportData.defaultWindowKey || windowOrder[0] || "7d",
      modelHarness: "all",
      modelSort: { key: "promptTokens", dir: "desc" },
      sessionView: "top",
      sessionHarness: "all",
      openDetails: { models: false, sessions: false, notes: false }
    };

    function harnessBadge(h) {
      const label = (reportData.harnessLabels && reportData.harnessLabels[h]) || h;
      return `<span class="he-badge"><span class="he-dot" style="background:${COLORS[h] || "#6b7280"}"></span>${esc(label)}</span>`;
    }

    function renderTabsHtml() {
      if (windowOrder.length <= 1) return "";
      return `<div class="he-tabs" role="tablist" aria-label="Time window">${windowOrder.map(k => {
        const w = reportData.windows[k];
        const active = state.windowKey === k ? "active" : "";
        return `<button type="button" class="he-tab-btn ${active}" data-win="${esc(k)}" role="tab" aria-selected="${state.windowKey === k}">${esc(w.label)}</button>`;
      }).join("")}</div>`;
    }

    function renderBannerHtml(w) {
      if (w.windowRanges) return "";
      const otherKeys = windowOrder.filter(k => k !== w.key);
      if (!(w.totalCalendarDays && w.totalCalendarDays >= 7 && w.activeDaysUnion <= 1 && otherKeys.length > 0)) {
        return "";
      }
      const buttons = otherKeys.map(k => {
        const target = reportData.windows[k];
        return `<button type="button" class="he-btn-sm" data-jump="${esc(k)}">View ${esc(target.label)}</button>`;
      }).join("");
      const msg = w.activeDaysUnion === 0
        ? `No local usage was recorded in <strong>${esc(w.since)}</strong> to <strong>${esc(w.until)}</strong>.`
        : `Only <strong>1 active day</strong> (${w.totalSessions} counted session${w.totalSessions === 1 ? "" : "s"}) appears across this ${w.totalCalendarDays}-day window; the remaining days had zero recorded usage.`;
      return `
        <div class="he-banner">
          <div><strong>Sparse window note:</strong> ${msg} Switch tabs for broader context.</div>
          <div class="he-banner-actions">${buttons}</div>
        </div>
      `;
    }

    function renderComparisonHtml() {
      const comp = reportData.comparison;
      if (!comp || !comp.rows || !comp.rows.length) return "";
      const rowsHtml = comp.rows.map(r => {
        const costClass = r.costDelta === null ? "" : (r.costDelta > 0 ? "he-neg" : (r.costDelta < 0 ? "he-pos" : ""));
        const procClass = r.processedDelta === null ? "" : (r.processedDelta > 0 ? "he-neg" : (r.processedDelta < 0 ? "he-pos" : ""));
        const cacheClass = r.cachePctDelta === null ? "" : (r.cachePctDelta > 0 ? "he-pos" : (r.cachePctDelta < 0 ? "he-neg" : ""));
        const pctStr = r.processedDeltaPct === null ? "—" : `${r.processedDeltaPct > 0 ? "+" : ""}${r.processedDeltaPct.toFixed(1)}%`;
        return `
          <tr>
            <td>${harnessBadge(r.harness)}</td>
            <td class="he-num">${fmtCost(r.beforeCost, false)} &rarr; ${fmtCost(r.afterCost, false)}</td>
            <td class="he-num ${costClass}">${fmtDeltaCost(r.costDelta)}</td>
            <td class="he-num">${fmtCompact(r.beforeProcessed)}</td>
            <td class="he-num">${fmtCompact(r.afterProcessed)}</td>
            <td class="he-num ${procClass}">${fmtDeltaInt(r.processedDelta)} (${pctStr})</td>
            <td class="he-num">${fmtPct(r.beforeCachePct)} &rarr; ${fmtPct(r.afterCachePct)}</td>
            <td class="he-num ${cacheClass}">${fmtDeltaPp(r.cachePctDelta)}</td>
            <td class="he-num">${fmtCompact(r.beforeMedianSession)} &rarr; ${fmtCompact(r.afterMedianSession)}</td>
            <td class="he-num">${fmtInt(r.beforeSessions)} &rarr; ${fmtInt(r.afterSessions)}</td>
          </tr>
        `;
      }).join("");

      return `
        <div class="he-card">
          <div class="he-section-head">
            <h3>Window Comparison: ${esc(comp.beforeLabel)} vs ${esc(comp.afterLabel)}</h3>
            <span class="he-note">Before (${esc(comp.beforeRange)}) &rarr; After (${esc(comp.afterRange)})</span>
          </div>
          <div class="he-table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Harness</th>
                  <th class="he-num">API Cost</th>
                  <th class="he-num">Cost Delta</th>
                  <th class="he-num">Before Processed</th>
                  <th class="he-num">After Processed</th>
                  <th class="he-num">Processed Delta</th>
                  <th class="he-num">Cache Hit %</th>
                  <th class="he-num">Cache Delta</th>
                  <th class="he-num">Median Session</th>
                  <th class="he-num">Sessions</th>
                </tr>
              </thead>
              <tbody>${rowsHtml}</tbody>
            </table>
          </div>
        </div>
      `;
    }

    function renderHarnessTableHtml(w) {
      const rangeLine = w.windowRanges
        ? `<div class="he-note" style="margin-bottom:10px;">${reportData.harnessOrder.map(h => {
            const r = w.windowRanges[h];
            if (!r) return "";
            const label = (reportData.harnessLabels && reportData.harnessLabels[h]) || h;
            return `<strong>${esc(label)}:</strong> ${esc(r.display)} (${esc(r.source)})`;
          }).filter(Boolean).join(" &middot; ")}</div>`
        : "";

      const rows = w.harnesses.map(h => {
        if (h.activeDays === 0 || h.sessionCount === 0) {
          return `
            <tr class="he-empty-row">
              <td>${harnessBadge(h.harness)}</td>
              <td class="he-num">—</td>
              <td class="he-note">No recorded usage</td>
              <td class="he-num">—</td>
              <td class="he-num">N/A</td>
              <td class="he-num">—</td>
              <td class="he-num">—</td>
              <td class="he-num">0</td>
              <td class="he-num">—</td>
            </tr>
          `;
        }
        const inputTip = `Uncached: ${fmtInt(h.freshInput)} | Cache write: ${fmtInt(h.cacheWrite)} | Cache read: ${fmtInt(h.cacheRead)}`;
        const costTip = h.hasUnpricedModels
          ? `Lower bound: excludes unpriced model(s): ${(h.unpricedModels || []).join(", ")}`
          : "Offline API-equivalent cost from ccusage bundled pricing";
        return `
          <tr>
            <td>${harnessBadge(h.harness)}</td>
            <td class="he-num" title="${esc(costTip)}"><strong>${fmtCost(h.apiCost, h.hasUnpricedModels)}</strong></td>
            <td class="he-num" title="${esc(inputTip)}">${fmtInt(h.promptTokens)}</td>
            <td class="he-num">${fmtInt(h.reportedOutput)}</td>
            <td class="he-num"><strong>${fmtPct(h.cacheReadPercent)}</strong></td>
            <td class="he-num">${fmtInt(h.cacheRead)}</td>
            <td class="he-num">${fmtInt(h.cacheWrite)}</td>
            <td class="he-num">${fmtInt(h.sessionCount)}</td>
            <td class="he-num">${fmtCompact(h.medianProcessed)}</td>
          </tr>
        `;
      }).join("");

      return `
        <div class="he-card">
          <div class="he-section-head">
            <h3>Harness Comparison</h3>
            <span class="he-note">Local sessions on this machine only &middot; API Cost = offline API-equivalent (* excludes unpriced) &middot; Input = uncached + write + read &middot; Cache Hit % = 100 &times; &Sigma;(Read) / &Sigma;(Input)</span>
          </div>
          ${rangeLine}
          <div class="he-table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Harness</th>
                  <th class="he-num">API Cost</th>
                  <th class="he-num">Input Tokens</th>
                  <th class="he-num">Output Tokens</th>
                  <th class="he-num">Cache Hit %</th>
                  <th class="he-num">Cache Read</th>
                  <th class="he-num">Cache Write</th>
                  <th class="he-num">Sessions</th>
                  <th class="he-num">Median Session</th>
                </tr>
              </thead>
              <tbody>${rows}</tbody>
            </table>
          </div>
        </div>
      `;
    }

    function renderDailyChartSvg(w) {
      const days = w.daily || [];
      if (!days.length) {
        return `<div class="he-note" style="padding:24px 0;text-align:center;">No recorded daily usage in this window.</div>`;
      }
      const maxTotal = Math.max(1, ...days.map(d => d.total));
      const width = 760;
      const height = 240;
      const padL = 56, padR = 12, padT = 14, padB = 34;
      const innerW = width - padL - padR;
      const innerH = height - padT - padB;
      const n = days.length;
      const step = innerW / Math.max(1, n);
      const barW = Math.max(2, Math.min(36, step * 0.72));

      let grid = "";
      for (let i = 0; i <= 4; i++) {
        const frac = i / 4;
        const y = padT + innerH * (1 - frac);
        const val = maxTotal * frac;
        grid += `<line x1="${padL}" y1="${y}" x2="${width - padR}" y2="${y}" stroke="var(--he-line)" stroke-width="1"/>`;
        grid += `<text x="${padL - 8}" y="${y + 4}" text-anchor="end" font-size="11" fill="var(--he-muted)" font-family="ui-monospace, monospace">${fmtCompact(val)}</text>`;
      }

      let bars = "";
      const labelStride = n <= 10 ? 1 : (n <= 31 ? 5 : Math.ceil(n / 8));
      days.forEach((d, idx) => {
        const x = padL + idx * step + (step - barW) / 2;
        let yCursor = padT + innerH;
        for (const h of reportData.harnessOrder) {
          const v = d.byHarness[h] || 0;
          if (v <= 0) continue;
          const bh = (v / maxTotal) * innerH;
          yCursor -= bh;
          const hLabel = reportData.harnessLabels[h] || h;
          bars += `<rect x="${x.toFixed(1)}" y="${yCursor.toFixed(1)}" width="${barW.toFixed(1)}" height="${Math.max(1, bh).toFixed(1)}" fill="${COLORS[h]}" opacity="${d.partial ? 0.78 : 0.95}" data-tip="${esc(d.date + (d.partial ? ' (partial)' : '') + '\nTotal: ' + fmtInt(d.total) + '\n' + hLabel + ': ' + fmtInt(v))}"/>`;
        }
        if (d.total === 0) {
          bars += `<rect x="${x.toFixed(1)}" y="${padT + innerH - 2}" width="${barW.toFixed(1)}" height="2" fill="var(--he-line)" data-tip="${esc(d.date + ': 0 recorded tokens')}"/>`;
        }
        if (d.partial && d.total > 0) {
          bars += `<text x="${(x + barW / 2).toFixed(1)}" y="${Math.max(10, yCursor - 4).toFixed(1)}" text-anchor="middle" font-size="9.5" font-weight="700" fill="var(--he-warn-text)">partial</text>`;
        }
        if (idx % labelStride === 0 || idx === n - 1) {
          const shortDate = d.date.slice(5);
          bars += `<text x="${(x + barW / 2).toFixed(1)}" y="${height - 10}" text-anchor="middle" font-size="10.5" fill="var(--he-muted)" font-family="ui-monospace, monospace">${shortDate}</text>`;
        }
      });

      return `<svg viewBox="0 0 ${width} ${height}" style="width:100%;height:auto;display:block;">${grid}${bars}</svg>`;
    }

    function renderChartsHtml(w) {
      const legend = reportData.harnessOrder.map(h =>
        `<span class="he-legend-item"><span class="he-swatch" style="background:${COLORS[h]}"></span>${esc(reportData.harnessLabels[h] || h)}</span>`
      ).join("");
      const dailyTitle = w.totalCalendarDays
        ? "Daily Processed Tokens by Harness"
        : `Daily Processed Tokens (${(w.daily || []).length} active days)`;

      const compRows = w.harnesses.map(h => {
        if (h.activeDays === 0 || !h.promptTokens) {
          return `
            <div style="margin-bottom:14px;">
              <div style="display:flex;justify-content:space-between;font-size:12.5px;margin-bottom:4px;">
                <span>${harnessBadge(h.harness)}</span>
                <span class="he-note">No recorded usage</span>
              </div>
              <div style="height:14px;background:var(--he-soft);border-radius:7px;"></div>
            </div>
          `;
        }
        const p = h.promptTokens;
        const fPct = 100 * h.freshInput / p;
        const wPct = 100 * h.cacheWrite / p;
        const rPct = 100 * h.cacheRead / p;
        return `
          <div style="margin-bottom:14px;">
            <div style="display:flex;justify-content:space-between;align-items:center;font-size:12.5px;margin-bottom:4px;">
              <span>${harnessBadge(h.harness)}</span>
              <span style="font-family:var(--he-mono);font-size:12px;"><strong>${fmtPct(rPct)}</strong> cached &middot; ${fmtCompact(p)} input</span>
            </div>
            <div style="display:flex;height:14px;border-radius:7px;overflow:hidden;background:var(--he-soft);" title="Cache Read ${rPct.toFixed(1)}% | Cache Write ${wPct.toFixed(1)}% | Uncached Input ${fPct.toFixed(1)}%">
              <div style="width:${rPct}%;background:var(--he-read);"></div>
              <div style="width:${wPct}%;background:var(--he-write);"></div>
              <div style="width:${fPct}%;background:var(--he-fresh);"></div>
            </div>
          </div>
        `;
      }).join("");

      return `
        <div class="he-charts-grid">
          <div class="he-card">
            <div class="he-section-head">
              <h3>${esc(dailyTitle)}</h3>
              <div class="he-legend">${legend}</div>
            </div>
            <div class="he-daily-chart-host">${renderDailyChartSvg(w)}</div>
          </div>
          <div class="he-card">
            <div class="he-section-head">
              <h3>Prompt Token Composition</h3>
              <span class="he-note">Share of input tokens</span>
            </div>
            ${compRows}
            <div class="he-legend" style="margin-top:8px;">
              <span class="he-legend-item"><span class="he-swatch" style="background:var(--he-read)"></span>Cache Read</span>
              <span class="he-legend-item"><span class="he-swatch" style="background:var(--he-write)"></span>Cache Write</span>
              <span class="he-legend-item"><span class="he-swatch" style="background:var(--he-fresh)"></span>Uncached Input</span>
            </div>
          </div>
        </div>
      `;
    }

    function renderModelInnerHtml(w) {
      const filterOpts = ["all", ...reportData.harnessOrder];
      const filterBtns = filterOpts.map(k => {
        const label = k === "all" ? "All Harnesses" : reportData.harnessLabels[k];
        return `<button type="button" class="he-pill ${state.modelHarness === k ? "active" : ""}" data-mh="${esc(k)}">${esc(label)}</button>`;
      }).join("");

      let rows = w.models.filter(m => state.modelHarness === "all" || m.harness === state.modelHarness);
      const { key, dir } = state.modelSort;
      rows = [...rows].sort((a, b) => {
        const av = a[key] ?? -1;
        const bv = b[key] ?? -1;
        if (typeof av === "string") return dir === "asc" ? av.localeCompare(bv) : bv.localeCompare(av);
        return dir === "asc" ? av - bv : bv - av;
      });

      const cols = [
        ["harness", "Harness", false],
        ["model", "Model", false],
        ["apiCost", "API Cost", true],
        ["activeDays", "Days", true],
        ["freshInput", "Uncached Input", true],
        ["cacheWrite", "Cache Write", true],
        ["cacheRead", "Cache Read", true],
        ["promptTokens", "Input Tokens", true],
        ["reportedOutput", "Output", true],
        ["cacheReadPercent", "Cache Hit %", true],
        ["note", "Notes", false]
      ];

      const thead = cols.map(([ck, label, isNum]) => {
        const arrow = state.modelSort.key === ck ? (state.modelSort.dir === "desc" ? " ▼" : " ▲") : "";
        return `<th class="${isNum ? "he-num " : ""}he-sortable" data-sort="${ck}">${esc(label)}${arrow}</th>`;
      }).join("");

      const tbody = rows.length ? rows.map(m => `
        <tr>
          <td>${harnessBadge(m.harness)}</td>
          <td><code>${esc(m.model)}</code></td>
          <td class="he-num" title="${m.missingPricing ? "No offline pricing entry in ccusage" : ""}">${m.missingPricing ? "unpriced" : fmtCost(m.apiCost, false)}</td>
          <td class="he-num">${m.activeDays}</td>
          <td class="he-num">${fmtInt(m.freshInput)}</td>
          <td class="he-num">${fmtInt(m.cacheWrite)}</td>
          <td class="he-num">${fmtInt(m.cacheRead)}</td>
          <td class="he-num"><strong>${fmtInt(m.promptTokens)}</strong></td>
          <td class="he-num">${fmtInt(m.reportedOutput)}</td>
          <td class="he-num">
            <div class="he-bar-cell">
              <div class="he-mini-track"><div class="he-mini-fill" style="width:${m.cacheReadPercent ?? 0}%"></div></div>
              <span>${fmtPct(m.cacheReadPercent)}</span>
            </div>
          </td>
          <td class="he-note">${esc(m.note || "—")}</td>
        </tr>
      `).join("") : `<tr><td colspan="11" class="he-note" style="text-align:center;">No model rows for this filter.</td></tr>`;

      return `
        <div class="he-section-head">
          <h3>Per-Model Breakdown</h3>
          <div class="he-controls">
            <div class="he-pill-group">${filterBtns}</div>
          </div>
        </div>
        <div class="he-table-wrap">
          <table><thead><tr>${thead}</tr></thead><tbody>${tbody}</tbody></table>
        </div>
      `;
    }

    function renderSessionInnerHtml(w) {
      const viewBtns = [
        ["top", "Largest Sessions"],
        ["lowcache", "Lowest Cache Hit"]
      ].map(([k, label]) => `<button type="button" class="he-pill ${state.sessionView === k ? "active" : ""}" data-sv="${k}">${label}</button>`).join("");

      const filtBtns = ["all", ...reportData.harnessOrder].map(k => {
        const label = k === "all" ? "All" : reportData.harnessLabels[k];
        return `<button type="button" class="he-pill ${state.sessionHarness === k ? "active" : ""}" data-sh="${esc(k)}">${esc(label)}</button>`;
      }).join("");

      const note = state.sessionView === "top"
        ? "Top 20 sessions by processed tokens (anonymized short IDs; private paths and payloads omitted)."
        : `Lowest token-weighted cache-hit sessions with at least ${fmtInt(w.lowCacheFloor)} input tokens (excludes trivial test turns).`;

      const src = state.sessionView === "top" ? w.topSessions : w.lowCacheSessions;
      const rows = src.filter(s => state.sessionHarness === "all" || s.harness === state.sessionHarness);
      const tbody = rows.length ? rows.map(s => `
        <tr>
          <td><code>${esc(s.id)}</code></td>
          <td>${harnessBadge(s.harness)}</td>
          <td>${s.models.map(m => `<code>${esc(m)}</code>`).join(" ")}</td>
          <td class="he-num">${fmtCost(s.apiCost, (s.unpricedModels || []).length > 0)}</td>
          <td class="he-num">${fmtInt(s.freshInput)}</td>
          <td class="he-num">${fmtInt(s.cacheWrite)}</td>
          <td class="he-num">${fmtInt(s.cacheRead)}</td>
          <td class="he-num">${fmtInt(s.reportedOutput)}</td>
          <td class="he-num"><strong>${fmtInt(s.processedTokens)}</strong></td>
          <td class="he-num"><strong>${fmtPct(s.cacheReadPercent)}</strong></td>
          <td class="he-note" style="font-family:var(--he-mono);">${s.lastActivity ? esc(s.lastActivity.slice(0, 16).replace("T", " ")) + "Z" : "—"}</td>
        </tr>
      `).join("") : `<tr><td colspan="11" class="he-note" style="text-align:center;">No sessions match this filter.</td></tr>`;

      return `
        <div class="he-section-head">
          <h3>Session Outliers &amp; Cache Reuse</h3>
          <div class="he-controls">
            <div class="he-pill-group">${viewBtns}</div>
            <div class="he-pill-group">${filtBtns}</div>
          </div>
        </div>
        <div class="he-note" style="margin-bottom:10px;">${esc(note)}</div>
        <div class="he-table-wrap">
          <table>
            <thead>
              <tr>
                <th>Session ID</th>
                <th>Harness</th>
                <th>Models</th>
                <th class="he-num">API Cost</th>
                <th class="he-num">Uncached Input</th>
                <th class="he-num">Cache Write</th>
                <th class="he-num">Cache Read</th>
                <th class="he-num">Output</th>
                <th class="he-num">Processed</th>
                <th class="he-num">Cache Hit %</th>
                <th>Last Activity</th>
              </tr>
            </thead>
            <tbody>${tbody}</tbody>
          </table>
        </div>
      `;
    }

    function renderNotesInnerHtml(w) {
      const findingsHtml = w.findings.length
        ? w.findings.map(f => `
            <div class="he-finding">
              <div class="he-finding-title">${esc(f.title)}</div>
              <div class="he-finding-detail">${esc(f.detail)}</div>
            </div>
          `).join("")
        : `<div class="he-note">No activity-derived findings in this window.</div>`;

      const m = reportData.meta || {};
      const scopeLabel = `${w.since} to ${w.until}${w.totalCalendarDays ? ` (${w.totalCalendarDays} calendar days, ${w.activeDaysUnion} active)` : ` (${w.activeDaysUnion} active days)`}`;
      const includesPartial = Boolean(m.partialDay && w.since <= m.partialDay && m.partialDay <= w.until);
      const partialNote = includesPartial ? `; partial day ${m.partialDay} in progress` : "";
      const items = [
        `<li><strong>Local scope:</strong> All token counts, cache rates, session counts, and API cost equivalents are computed from <strong>local sessions on this machine only</strong> (web, mobile, and other machines counted in account-wide subscription quotas are not included).</li>`,
        `<li><strong>Run provenance:</strong> ${esc(m.ccusageVersion || "ccusage")} (offline, bundled pricing) &middot; ${esc(scopeLabel)} &middot; ${esc(m.timezone || "local")} &middot; captured ${esc(m.capturedAt || "now")}${esc(partialNote)}.</li>`
      ];

      if (w.alignmentNote) {
        items.push(`<li><strong>Quota-window alignment:</strong> ${esc(w.alignmentNote)}</li>`);
      }

      const unpriced = (w.totals && w.totals.unpricedModels) || [];
      items.push(`<li><strong>API cost equivalence:</strong> Computed offline from <code>ccusage</code> bundled model pricing. Subscription plans pay flat/quota rates, so API Cost shows what equivalent pay-as-you-go usage would cost.${unpriced.length ? ` <strong>Unpriced models excluded (*):</strong> ${unpriced.map(u => `<code>${esc(u)}</code>`).join(" ")}.` : ""}</li>`);

      const ag = m.antigravityPbOnly || {};
      const agEntries = Object.entries(ag);
      if (agEntries.length) {
        const agSummary = agEntries.map(([k, v]) => `${k}: ${v.db} .db / ${v.pb_only} .pb-only`).join("; ");
        items.push(`<li><strong>Antigravity legacy <code>.pb</code>-only history (partial coverage):</strong> <code>ccusage</code> decodes SQLite <code>.db</code> files; older protobuf-only conversations are unread (${esc(agSummary)}).</li>`);
      }
      const debugWarnings = m.debugWarnings || [];
      if (debugWarnings.length) {
        items.push(`<li><strong>Collector diagnostics (partial coverage):</strong> ${debugWarnings.map(d => `<code>${esc(d)}</code>`).join(" ")}</li>`);
      }
      if (w.otherAgents && w.otherAgents.length) {
        const otherDesc = w.otherAgents.map(o => `${o.agent} (${fmtInt(o.sessions)} sessions, ${fmtInt(o.activeDays)} days, ${fmtCompact(o.processedTokens)} tokens, ${o.firstDate} to ${o.lastDate})`).join("; ");
        items.push(`<li><strong>Out-of-scope adapters:</strong> Additional non-scoped agent logs detected in range: ${esc(otherDesc)}.</li>`);
      }
      items.push(`<li><strong>Cache write counter semantics:</strong> Claude Code reports explicit <code>cacheCreationTokens</code> (e.g. 1h TTL); Codex and Antigravity emit <code>0</code> for separate cache writes, folding uncached prefix tokens into uncached input.</li>`);
      items.push(`<li><strong>Token-weighted vs per-request rate:</strong> Cache Hit % is the share of input <em>tokens</em> served from cache. Per-request hit rates require deduplicated per-call cache flags and cannot be recovered from daily/session totals alone.</li>`);
      items.push(`<li><strong>Deduplication &amp; scope:</strong> Default <code>ccusage</code> deduplication prevents double-counting OpenCode <code>claude-agent</code> mirrors in cross-harness totals. Token logs measure consumption and reuse, not task quality or completion outcomes.</li>`);

      return { findingsHtml, covHtml: `<ul class="he-cov-list">${items.join("")}</ul>` };
    }

    function wireDynamicHandlers(w) {
      rootEl.querySelectorAll(".he-tab-btn").forEach(btn => {
        btn.addEventListener("click", () => {
          state.windowKey = btn.dataset.win;
          paint();
        });
      });

      rootEl.querySelectorAll("[data-jump]").forEach(btn => {
        btn.addEventListener("click", () => {
          state.windowKey = btn.dataset.jump;
          paint();
        });
      });

      rootEl.querySelectorAll("[data-mh]").forEach(btn => {
        btn.addEventListener("click", () => {
          state.modelHarness = btn.dataset.mh;
          const host = rootEl.querySelector(".he-models-host");
          if (host) {
            host.innerHTML = renderModelInnerHtml(w);
            wireDynamicHandlers(w);
          }
        });
      });

      rootEl.querySelectorAll("th[data-sort]").forEach(th => {
        th.addEventListener("click", () => {
          const ck = th.dataset.sort;
          if (state.modelSort.key === ck) {
            state.modelSort.dir = state.modelSort.dir === "desc" ? "asc" : "desc";
          } else {
            state.modelSort = { key: ck, dir: ck === "model" || ck === "harness" ? "asc" : "desc" };
          }
          const host = rootEl.querySelector(".he-models-host");
          if (host) {
            host.innerHTML = renderModelInnerHtml(w);
            wireDynamicHandlers(w);
          }
        });
      });

      rootEl.querySelectorAll("[data-sv]").forEach(btn => {
        btn.addEventListener("click", () => {
          state.sessionView = btn.dataset.sv;
          const host = rootEl.querySelector(".he-sessions-host");
          if (host) {
            host.innerHTML = renderSessionInnerHtml(w);
            wireDynamicHandlers(w);
          }
        });
      });

      rootEl.querySelectorAll("[data-sh]").forEach(btn => {
        btn.addEventListener("click", () => {
          state.sessionHarness = btn.dataset.sh;
          const host = rootEl.querySelector(".he-sessions-host");
          if (host) {
            host.innerHTML = renderSessionInnerHtml(w);
            wireDynamicHandlers(w);
          }
        });
      });

      rootEl.querySelectorAll("details[data-dkey]").forEach(det => {
        det.addEventListener("toggle", () => {
          state.openDetails[det.dataset.dkey] = det.open;
        });
      });

      const chartHost = rootEl.querySelector(".he-daily-chart-host");
      if (chartHost) attachSvgTips(chartHost);
    }

    function paint() {
      const w = reportData.windows[state.windowKey];
      const notes = renderNotesInnerHtml(w);
      const tabsHtml = renderTabsHtml();

      const headerBlock = embedded
        ? (tabsHtml ? `<div class="he-toolbar">${tabsHtml}</div>` : "")
        : `
          <div class="he-header">
            <div>
              <h1>Local Harness Effectiveness Report</h1>
              <div class="he-subtitle">Local sessions on this machine only: token consumption, prompt-cache reuse, and offline API-equivalent cost across Claude Code, Codex, Antigravity (agy), and OpenCode</div>
            </div>
            ${tabsHtml}
          </div>
        `;

      const drilldownBlock = embedded
        ? `
          <details class="he-details" data-dkey="models" ${state.openDetails.models ? "open" : ""}>
            <summary>Per-Model Breakdown <span class="he-summary-meta">${w.models.length} model row(s)</span></summary>
            <div class="he-details-body he-models-host">${renderModelInnerHtml(w)}</div>
          </details>
          <details class="he-details" data-dkey="sessions" ${state.openDetails.sessions ? "open" : ""}>
            <summary>Session Outliers &amp; Cache Reuse <span class="he-summary-meta">${fmtInt(w.totalSessions)} counted session(s)</span></summary>
            <div class="he-details-body he-sessions-host">${renderSessionInnerHtml(w)}</div>
          </details>
          <details class="he-details" data-dkey="notes" ${state.openDetails.notes ? "open" : ""}>
            <summary>Key Findings &amp; Coverage Notes <span class="he-summary-meta">${w.findings.length} finding(s) &middot; provenance &amp; caveats</span></summary>
            <div class="he-details-body">
              <div class="he-two-col" style="margin-top:12px;">
                <div>
                  <div class="he-section-head"><h3>Key Findings</h3><span class="he-note">${esc(w.label)}</span></div>
                  ${notes.findingsHtml}
                </div>
                <div>
                  <div class="he-section-head"><h3>Coverage, Caveats &amp; Methodology</h3><span class="he-note">Counter semantics</span></div>
                  ${notes.covHtml}
                </div>
              </div>
            </div>
          </details>
        `
        : `
          <div class="he-card he-models-host">${renderModelInnerHtml(w)}</div>
          <div class="he-card he-sessions-host">${renderSessionInnerHtml(w)}</div>
          <div class="he-two-col">
            <div class="he-card">
              <div class="he-section-head"><h3>Key Findings</h3><span class="he-note">${esc(w.label)}</span></div>
              ${notes.findingsHtml}
            </div>
            <div class="he-card">
              <div class="he-section-head"><h3>Coverage, Caveats &amp; Methodology</h3><span class="he-note">Partial coverage &amp; counter semantics</span></div>
              ${notes.covHtml}
            </div>
          </div>
        `;

      rootEl.innerHTML = `
        ${headerBlock}
        ${renderBannerHtml(w)}
        ${renderComparisonHtml()}
        ${renderHarnessTableHtml(w)}
        ${renderChartsHtml(w)}
        ${drilldownBlock}
      `;

      wireDynamicHandlers(w);
    }

    paint();
  }

  window.renderHarnessEffectiveness = renderHarnessEffectiveness;
})();
