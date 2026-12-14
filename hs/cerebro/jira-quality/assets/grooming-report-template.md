# Grooming Report HTML Template

Full HTML structure for sprint grooming reports.

```html
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8"/>
  <meta name="viewport" content="width=device-width,initial-scale=1"/>
  <title>Grooming Report — {SPRINT_NAME}</title>
  <style>
    :root{
      --bg:#0f1117;--surface:#1a1d27;--surface2:#222535;--surface3:#2a2e44;
      --border:#2e3148;--accent:#6c63ff;--accent-dim:rgba(108,99,255,.15);
      --text:#e8eaf0;--text-muted:#8b90a8;--text-dim:#5a5f78;
      --green:#3dd68c;--green-dim:rgba(61,214,140,.12);--green-border:rgba(61,214,140,.25);
      --red:#f87171;--red-dim:rgba(248,113,113,.12);--red-border:rgba(248,113,113,.25);
      --yellow:#fbbf24;--yellow-dim:rgba(251,191,36,.12);--yellow-border:rgba(251,191,36,.25);
      --blue:#60a5fa;--blue-dim:rgba(96,165,250,.12);
      --r:10px;--rs:6px;
    }
    *{box-sizing:border-box;margin:0;padding:0}
    body{font-family:-apple-system,BlinkMacSystemFont,'Inter',sans-serif;background:var(--bg);color:var(--text);min-height:100vh;padding:0 0 60px}
    .page-header{background:var(--surface);border-bottom:1px solid var(--border);padding:18px 32px;display:flex;align-items:center;gap:14px;position:sticky;top:0;z-index:100}
    .logo{width:30px;height:30px;background:var(--accent);border-radius:8px;display:flex;align-items:center;justify-content:center;font-size:14px;flex-shrink:0}
    .header-text h1{font-size:15px;font-weight:700}
    .header-text p{font-size:12px;color:var(--text-muted);margin-top:2px}
    .header-spacer{flex:1}
    .overall-badge{display:flex;align-items:center;gap:8px;padding:7px 16px;border-radius:20px;font-size:13px;font-weight:700}
    .overall-badge.good{background:var(--green-dim);color:var(--green);border:1px solid var(--green-border)}
    .overall-badge.warn{background:var(--yellow-dim);color:var(--yellow);border:1px solid var(--yellow-border)}
    .overall-badge.bad{background:var(--red-dim);color:var(--red);border:1px solid var(--red-border)}
    .page-body{max-width:1100px;margin:0 auto;padding:28px 32px;display:flex;flex-direction:column;gap:24px}
    .score-grid{display:grid;grid-template-columns:repeat(5,1fr);gap:10px}
    .score-card{background:var(--surface);border:1px solid var(--border);border-radius:var(--r);padding:14px 16px}
    .score-card .sc-label{font-size:10px;font-weight:700;text-transform:uppercase;letter-spacing:.6px;color:var(--text-dim);margin-bottom:6px}
    .score-card .sc-value{font-size:28px;font-weight:800;line-height:1}
    .score-card .sc-sub{font-size:11px;color:var(--text-muted);margin-top:4px}
    .score-card .sc-bar{height:4px;background:var(--border);border-radius:2px;margin-top:8px;overflow:hidden}
    .score-card .sc-fill{height:100%;border-radius:2px}
    .sc-value.good,.sc-fill.good{color:var(--green);background:var(--green)}
    .sc-value.warn,.sc-fill.warn{color:var(--yellow);background:var(--yellow)}
    .sc-value.bad,.sc-fill.bad{color:var(--red);background:var(--red)}
    .status-row{display:grid;grid-template-columns:repeat(3,1fr);gap:10px}
    .stat-box{background:var(--surface);border:1px solid var(--border);border-radius:var(--r);padding:16px;display:flex;align-items:center;gap:12px}
    .stat-dot{width:10px;height:10px;border-radius:50%;flex-shrink:0}
    .stat-dot.green{background:var(--green)}
    .stat-dot.yellow{background:var(--yellow)}
    .stat-dot.red{background:var(--red)}
    .stat-num{font-size:26px;font-weight:800}
    .stat-num.green{color:var(--green)}
    .stat-num.yellow{color:var(--yellow)}
    .stat-num.red{color:var(--red)}
    .stat-label{font-size:12px;color:var(--text-muted)}
    .section{background:var(--surface);border:1px solid var(--border);border-radius:var(--r);overflow:hidden}
    .section-header{display:flex;align-items:center;gap:10px;padding:14px 18px;border-bottom:1px solid var(--border)}
    .section-header h2{font-size:14px;font-weight:600;flex:1}
    .sec-badge{font-size:11px;font-weight:600;padding:2px 8px;border-radius:10px}
    .ticket-table{width:100%;border-collapse:collapse;font-size:13px}
    .ticket-table th{text-align:left;padding:9px 14px;color:var(--text-dim);font-size:10px;font-weight:700;letter-spacing:.5px;text-transform:uppercase;border-bottom:1px solid var(--border);background:var(--surface2)}
    .ticket-table td{padding:10px 14px;border-bottom:1px solid var(--border);vertical-align:middle}
    .ticket-table tr:last-child td{border-bottom:none}
    .ticket-table tr:hover td{background:var(--surface2)}
    .t-key{font-family:monospace;font-weight:600;color:var(--accent);white-space:nowrap;text-decoration:none}
    .t-key:hover{text-decoration:underline}
    .t-title{color:var(--text)}
    .t-muted{color:var(--text-muted)}
    .status-pill{display:inline-flex;align-items:center;gap:4px;padding:2px 8px;border-radius:10px;font-size:11px;font-weight:600;white-space:nowrap}
    .status-pill.ready{background:var(--green-dim);color:var(--green)}
    .status-pill.needs-work{background:var(--yellow-dim);color:var(--yellow)}
    .status-pill.not-ready{background:var(--red-dim);color:var(--red)}
    .type-pill{display:inline-flex;padding:2px 8px;border-radius:10px;font-size:10px;font-weight:700;white-space:nowrap;text-transform:uppercase;letter-spacing:.4px}
    .type-pill.bug{background:rgba(248,113,113,.15);color:#f87171;border:1px solid rgba(248,113,113,.25)}
    .type-pill.new-message{background:rgba(96,165,250,.15);color:#60a5fa;border:1px solid rgba(96,165,250,.25)}
    .type-pill.conversational{background:rgba(167,139,250,.15);color:#a78bfa;border:1px solid rgba(167,139,250,.25)}
    .type-pill.other{background:var(--surface3);color:var(--text-muted);border:1px solid var(--border)}
    .problem-card{border-bottom:1px solid var(--border);padding:18px 20px}
    .problem-card:last-child{border-bottom:none}
    .pc-header{display:flex;align-items:flex-start;gap:8px;margin-bottom:14px;flex-wrap:wrap}
    .pc-key{font-family:monospace;font-size:12px;font-weight:700;color:var(--accent);background:var(--accent-dim);padding:2px 8px;border-radius:5px;white-space:nowrap;flex-shrink:0;text-decoration:none}
    .pc-key:hover{text-decoration:underline}
    .pc-title{font-size:13px;font-weight:600;color:var(--text);flex:1;min-width:0}
    .pc-reporter{font-size:11px;color:var(--text-muted);white-space:nowrap;flex-shrink:0;padding:2px 6px;background:var(--surface3);border-radius:4px;border:1px solid var(--border)}
    .pc-body{display:grid;grid-template-columns:1fr 2fr;gap:14px;align-items:start}
    .pc-good{background:var(--green-dim);border:1px solid var(--green-border);border-radius:var(--rs);padding:10px 12px}
    .pc-section-label{font-size:10px;font-weight:700;text-transform:uppercase;letter-spacing:.5px;margin-bottom:8px}
    .pc-section-label.good{color:var(--green)}
    .pc-section-label.bad{color:var(--red)}
    .pc-good-items{display:flex;flex-direction:column;gap:4px}
    .pc-good-item{font-size:12px;color:var(--green);display:flex;align-items:center;gap:5px}
    .pc-fixes{display:flex;flex-direction:column;gap:10px}
    .pc-fix-item{border-radius:var(--rs);padding:10px 12px}
    .pc-fix-item.blocker{background:var(--red-dim);border:1px solid var(--red-border)}
    .pc-fix-item.attention{background:var(--yellow-dim);border:1px solid var(--yellow-border)}
    .pc-fix-header{display:flex;align-items:center;gap:8px;margin-bottom:4px}
    .pc-fix-name{font-size:12px;font-weight:700}
    .pc-fix-item.blocker .pc-fix-name{color:var(--red)}
    .pc-fix-item.attention .pc-fix-name{color:var(--yellow)}
    .pc-fix-resolves{font-size:10px;color:var(--text-dim);margin-left:auto;white-space:nowrap}
    .pc-fix-reason{font-size:12px;color:var(--text-muted);margin-bottom:6px;line-height:1.4}
    .pc-fix-example{background:var(--surface2);border-left:3px solid var(--accent);border-radius:0 var(--rs) var(--rs) 0;padding:7px 10px}
    .pc-fix-example-label{font-size:10px;font-weight:700;color:var(--accent);text-transform:uppercase;letter-spacing:.4px;margin-bottom:3px}
    .pc-fix-example-text{font-size:12px;color:var(--text);line-height:1.5;font-style:italic}
    .risk-list{padding:14px 18px;display:flex;flex-direction:column;gap:8px}
    .risk-item{display:flex;gap:10px;align-items:flex-start;padding:9px 12px;background:var(--surface2);border:1px solid var(--border);border-radius:var(--rs)}
    .risk-num{width:20px;height:20px;border-radius:50%;background:var(--red-dim);color:var(--red);font-size:10px;font-weight:700;display:flex;align-items:center;justify-content:center;flex-shrink:0}
    .risk-text{font-size:13px;color:var(--text-muted);line-height:1.5}
    .report-footer{text-align:center;font-size:11px;color:var(--text-dim);padding-top:16px}
    ::-webkit-scrollbar{width:5px}::-webkit-scrollbar-track{background:transparent}::-webkit-scrollbar-thumb{background:var(--border);border-radius:3px}
  </style>
</head>
<body>

<div class="page-header">
  <div class="logo">🎯</div>
  <div class="header-text">
    <h1>{SPRINT_NAME}</h1>
    <p>Grooming Report · Generated {DATE}</p>
  </div>
  <div class="header-spacer"></div>
  <div class="overall-badge {OVERALL_CLASS}">{OVERALL_EMOJI} {OVERALL_PCT}% Sprint Ready</div>
</div>

<div class="page-body" data-report-generated-at="{REPORT_GENERATED_AT}">

  <!-- Score Cards -->
  <div class="score-grid">
    <div class="score-card">
      <div class="sc-label">Focus</div>
      <div class="sc-value {FOCUS_CLASS}">{FOCUS_PCT}%</div>
      <div class="sc-sub">{FOCUS_DOMAIN_COUNT} domains: {FOCUS_DOMAIN_LIST}</div>
      <div class="sc-bar"><div class="sc-fill {FOCUS_CLASS}" style="width:{FOCUS_PCT}%"></div></div>
    </div>
    <div class="score-card">
      <div class="sc-label">Ticket Size</div>
      <div class="sc-value {SIZE_CLASS}">{SIZE_PCT}%</div>
      <div class="sc-sub">tickets sized ≤16h (2 days)</div>
      <div class="sc-bar"><div class="sc-fill {SIZE_CLASS}" style="width:{SIZE_PCT}%"></div></div>
    </div>
    <div class="score-card">
      <div class="sc-label">DoD Clarity</div>
      <div class="sc-value {DOD_CLASS}">{DOD_PCT}%</div>
      <div class="sc-sub">tickets with clear ACs</div>
      <div class="sc-bar"><div class="sc-fill {DOD_CLASS}" style="width:{DOD_PCT}%"></div></div>
    </div>
    <div class="score-card">
      <div class="sc-label">Readability</div>
      <div class="sc-value {READABILITY_CLASS}">{READABILITY_PCT}%</div>
      <div class="sc-sub">tickets ≤400 words / dev-readable</div>
      <div class="sc-bar"><div class="sc-fill {READABILITY_CLASS}" style="width:{READABILITY_PCT}%"></div></div>
    </div>
    <div class="score-card">
      <div class="sc-label">Dev Readiness</div>
      <div class="sc-value {DEV_CLASS}">{DEV_PCT}%</div>
      <div class="sc-sub">deps clear, designs/APIs linked</div>
      <div class="sc-bar"><div class="sc-fill {DEV_CLASS}" style="width:{DEV_PCT}%"></div></div>
    </div>
  </div>

  <!-- Status Summary -->
  <div class="status-row">
    <div class="stat-box">
      <div class="stat-dot green"></div>
      <div>
        <div class="stat-num green">{READY_COUNT}</div>
        <div class="stat-label">Ready for dev</div>
      </div>
    </div>
    <div class="stat-box">
      <div class="stat-dot yellow"></div>
      <div>
        <div class="stat-num yellow">{NEEDS_WORK_COUNT}</div>
        <div class="stat-label">Needs work</div>
      </div>
    </div>
    <div class="stat-box">
      <div class="stat-dot red"></div>
      <div>
        <div class="stat-num red">{NOT_READY_COUNT}</div>
        <div class="stat-label">Not ready</div>
      </div>
    </div>
  </div>

  <!-- Top Risks (max 3 items) -->
  <div class="section">
    <div class="section-header">
      <h2>🚨 Top Risks</h2>
    </div>
    <div class="risk-list">
      <!-- insert <div class="risk-item"> elements -->
      <!-- <div class="risk-item"><div class="risk-num">1</div><div class="risk-text">...</div></div> -->
    </div>
  </div>

  <!-- Problematic Tickets -->
  <div class="section">
    <div class="section-header">
      <h2>🔧 Tickets Needing Attention</h2>
      <span class="sec-badge" style="background:var(--red-dim);color:var(--red)">{PROBLEM_COUNT} tickets</span>
    </div>
    <!-- insert .problem-card divs for NEEDS WORK / NOT READY tickets -->
    <!--
    <div class="problem-card" data-ticket-key="{TICKET_KEY}" data-assessed-at="{ASSESSED_AT}">
      <div class="pc-header">
        <a href="https://jira2.workday.com/browse/HSDEV-XXXXX" target="_blank" class="pc-key">HSDEV-XXXXX</a>
        <span class="pc-title">Ticket Title</span>
        <span class="type-pill bug">Bug</span>
        <span class="status-pill not-ready">🔴 NOT READY</span>
        <span class="pc-reporter">Reporter Name</span>
      </div>
      <div class="pc-body">
        <div class="pc-good">
          <div class="pc-section-label good">✅ What's Good</div>
          <div class="pc-good-items">
            <span class="pc-good-item">Steps to Reproduce</span>
          </div>
        </div>
        <div class="pc-fixes">
          <div class="pc-section-label bad">❌ Needs Fixing</div>
          <div class="pc-fix-item blocker">
            <div class="pc-fix-header">
              <span class="pc-fix-name">Template ID</span>
              <span class="pc-fix-resolves">Fixes: Dev Readiness</span>
            </div>
            <div class="pc-fix-reason">Bug tickets must identify the Template Name so devs can locate the message template.</div>
            <div class="pc-fix-example">
              <div class="pc-fix-example-label">Example</div>
              <div class="pc-fix-example-text">Template: opportunity_card_employee</div>
            </div>
          </div>
        </div>
      </div>
    </div>
    -->
  </div>

  <!-- All Tickets -->
  <div class="section">
    <div class="section-header">
      <h2>📋 All Tickets</h2>
      <span class="sec-badge" style="background:var(--accent-dim);color:var(--accent)">{TOTAL_COUNT} total</span>
    </div>
    <table class="ticket-table">
      <thead>
        <tr>
          <th>Key</th><th>Title</th><th>Type</th><th>Reporter</th>
          <th>Estimate</th><th>Status</th><th>Size</th><th>DoD</th><th>Dev Ready</th>
        </tr>
      </thead>
      <tbody>
        <!-- one <tr> per ticket:
        <tr data-ticket-key="{TICKET_KEY}" data-assessed-at="{ASSESSED_AT}">
          <td><a href="https://jira2.workday.com/browse/HSDEV-XXXXX" target="_blank" class="t-key">HSDEV-XXXXX</a></td>
          <td class="t-title">Ticket title</td>
          <td><span class="type-pill bug">Bug</span></td>
          <td class="t-muted">Reporter Name</td>
          <td class="t-muted">8h</td>
          <td><span class="status-pill ready">🟢 Ready</span></td>
          <td class="t-muted">8h ✓</td>
          <td class="t-muted">Strong</td>
          <td class="t-muted">✅ Yes</td>
        </tr>
        -->
      </tbody>
    </table>
  </div>

  <div class="report-footer">Generated by HiredScore Grooming · {DATE}</div>
</div>

</body>
</html>
```

## Type pill classes
`bug` · `new-message` · `conversational` · `other`

## Status pill classes
`ready` · `needs-work` · `not-ready`

## Score class thresholds
`good` ≥75 · `warn` 50–74 · `bad` <50
