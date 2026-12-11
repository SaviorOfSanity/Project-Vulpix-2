// Project Vulpix 2.0 - Client Controller, Chart Engine & Interactive Coach Arena
// Connects to Python REST backend on localhost:8080

let currentTab = 'gauntlet';
let archetypesData = {};
let activeSessionId = null;

// Chart.js Instances
let gauntletBarChart = null;
let gauntletRadarChart = null;
let gauntletPrizeChart = null;
let builderDonutChart = null;
let antiMetaChart = null;

// Initialize on page load
document.addEventListener('DOMContentLoaded', async () => {
  initLucideIcons();
  await Promise.all([loadArchetypes(), loadCardCatalog()]);
  initSampleCharts();
  updateSliderTotals();
  switchTab('gauntlet');
});

function initLucideIcons() {
  if (window.lucide) {
    window.lucide.createIcons();
  }
}

function switchTab(tabId) {
  currentTab = tabId;
  const tabs = ['gauntlet', 'builder', 'antimeta', 'gameplan', 'coach'];

  tabs.forEach(t => {
    const viewEl = document.getElementById(`view-${t}`);
    const navBtn = document.getElementById(`nav-btn-${t}`);
    if (!viewEl || !navBtn) return;

    if (t === tabId) {
      viewEl.classList.remove('hidden');
      navBtn.classList.remove('text-slate-400', 'bg-transparent');
      navBtn.classList.add('text-white', 'bg-indigo-600', 'shadow-lg');
    } else {
      viewEl.classList.add('hidden');
      navBtn.classList.remove('text-white', 'bg-indigo-600', 'shadow-lg');
      navBtn.classList.add('text-slate-400', 'bg-transparent');
    }
  });

  initLucideIcons();
}

async function loadArchetypes() {
  try {
    const res = await fetch('/api/archetypes');
    const data = await res.json();
    if (data.status === 'success') {
      archetypesData = data.archetypes;
      populateArchetypeDropdowns();
    }
  } catch (err) {
    console.error("Failed to load archetypes from backend:", err);
  }
}

async function loadCardCatalog() {
  try {
    const res = await fetch('/api/cards');
    const data = await res.json();
    if (data.status === 'success') {
      const countEl = document.getElementById('header-card-count');
      if (countEl) countEl.textContent = (data.standard_legal_count || data.total_cards).toLocaleString();
      const printEl = document.getElementById('header-print-count');
      if (printEl && data.total_prints) printEl.textContent = data.total_prints.toLocaleString();

      const populateList = (id, items) => {
        const el = document.getElementById(id);
        if (!el || !items) return;
        el.innerHTML = items.map(c => `<option value="${c.replace(/"/g, '&quot;')}"></option>`).join('');
      };
      populateList('pokemon-card-list', data.pokemon);
      populateList('acespec-card-list', data.ace_specs);
      populateList('stadium-card-list', data.stadiums);
      populateList('tool-card-list', data.tools);
    }
  } catch (err) {
    console.error("Failed to load card catalog:", err);
  }
}

function populateArchetypeDropdowns() {
  const names = Object.keys(archetypesData);
  const fillSelect = (id, prependHtml = '', defaultVal = null) => {
    const el = document.getElementById(id);
    if (!el) return;
    let html = prependHtml;
    names.forEach(name => {
      const esc = name.replace(/"/g, '&quot;');
      const isStd = archetypesData[name]?.is_standard_2026 !== false;
      const label = isStd ? name : `${name} [Legacy G]`;
      html += `<option value="${esc}">${label}</option>`;
    });
    el.innerHTML = html;
    if (defaultVal && names.includes(defaultVal)) {
      el.value = defaultVal;
    }
  };

  fillSelect('gauntlet-preset-select', '<option value="">-- Or Select Dec 2026 Meta Preset --</option>');
  fillSelect('builder-target-select', '', 'Dragapult ex');
  fillSelect('plan-my-select', '<option value="">-- Use Pasted Deck from Gauntlet Tab --</option>', "Teal Mask / Lillie's Clefairy");
  fillSelect('plan-opp-select', '', 'Dragapult ex');
  fillSelect('arena-my-deck', '', "Teal Mask / Lillie's Clefairy");
  fillSelect('arena-opp-deck', '', 'Dragapult ex');
  fillSelect('replay-p1-deck', '', 'Mega Lopunny ex / Dusknoir');
  fillSelect('replay-p2-deck', '', 'Dragapult ex');
}

function loadPresetIntoGauntlet() {
  const select = document.getElementById('gauntlet-preset-select');
  const name = select.value;
  if (name && archetypesData[name]) {
    document.getElementById('gauntlet-deck-input').value = archetypesData[name].ptcgl_text;
    document.getElementById('gauntlet-deck-name').value = name;
    parsePastedDeck('gauntlet');
  }
}

function sendDeckToGauntlet(textareaId, deckLabel) {
  const text = document.getElementById(textareaId)?.value?.trim();
  if (!text) {
    alert("Generate or enter a decklist first!");
    return;
  }
  document.getElementById('gauntlet-deck-input').value = text;
  document.getElementById('gauntlet-deck-name').value = (deckLabel || 'Custom Deck').replace(/^[^\w]+/, '').trim();
  parsePastedDeck('gauntlet');
  switchTab('gauntlet');
}

// -------------------------------------------------------------
// TAB 1: META GAUNTLET TESTING & VISUAL CHARTS
// -------------------------------------------------------------
async function runGauntletSim() {
  const deckText = document.getElementById('gauntlet-deck-input').value.trim();
  const deckName = document.getElementById('gauntlet-deck-name').value.trim() || "Candidate Deck";
  const gamesCount = parseInt(document.getElementById('gauntlet-games-count').value || "2", 10);
  const mctsIterations = parseInt(document.getElementById('gauntlet-mcts-iter').value || "30", 10);
  const aiTier = document.getElementById('gauntlet-ai-tier')?.value || "Casual";

  const btn = document.getElementById('btn-run-gauntlet');
  const spinner = document.getElementById('gauntlet-spinner');
  const statusText = document.getElementById('gauntlet-status-text');
  const stdArchetypesCount = Object.values(archetypesData).filter(a => a.is_standard_2026 !== false).length || 15;

  btn.disabled = true;
  spinner.classList.remove('hidden');
  statusText.textContent = `Simulating ${gamesCount * stdArchetypesCount} fair ${aiTier} matches across ${stdArchetypesCount} Dec 2026 Standard archetypes...`;

  try {
    const res = await fetch('/api/run_gauntlet', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        deck_text: deckText,
        deck_name: deckName,
        games_per_matchup: gamesCount,
        mcts_iterations: mctsIterations,
        ai_tier: aiTier
      })
    });

    const data = await res.json();
    if (!data.success) {
      alert("Simulation error: " + (data.error || "Unknown"));
      return;
    }

    renderGauntletResults(data.report, data.chart_data);
    statusText.textContent = `Gauntlet complete (${aiTier} AI) in ${data.report.elapsed_seconds.toFixed(2)}s!`;
  } catch (err) {
    alert("Network error running gauntlet: " + err.message);
  } finally {
    btn.disabled = false;
    spinner.classList.add('hidden');
  }
}

function renderGauntletResults(report, chartData) {
  document.getElementById('kpi-record').textContent = report.overall_record;
  document.getElementById('kpi-winrate').textContent = `${report.overall_win_rate.toFixed(1)}%`;
  document.getElementById('kpi-tier').textContent = report.meta_tier;
  document.getElementById('kpi-prizediff').textContent = `${report.net_prize_diff >= 0 ? '+' : ''}${report.net_prize_diff}`;
  document.getElementById('kpi-mulligan').textContent = `${report.mulligan_rate.toFixed(1)}%`;

  const tbody = document.getElementById('gauntlet-table-body');
  let html = '';

  Object.keys(report.matchup_breakdown).forEach(opp => {
    const m = report.matchup_breakdown[opp];
    let badgeClass = "bg-rose-500/20 text-rose-300 border-rose-500/40";
    if (m.classification === "Favorable") badgeClass = "bg-emerald-500/20 text-emerald-300 border-emerald-500/40";
    else if (m.classification === "Even") badgeClass = "bg-amber-500/20 text-amber-300 border-amber-500/40";

    html += `
      <tr class="hover:bg-slate-800/40 transition border-b border-slate-800/60">
        <td class="p-2.5 font-semibold text-slate-200">${opp}</td>
        <td class="p-2.5"><span class="px-2 py-0.5 rounded-full text-[10px] font-bold border ${badgeClass}">${m.classification}</span></td>
        <td class="p-2.5 font-mono text-slate-300">${m.record}</td>
        <td class="p-2.5 font-mono font-bold ${m.win_rate >= 50 ? 'text-emerald-400' : 'text-rose-400'}">${m.win_rate.toFixed(1)}%</td>
        <td class="p-2.5 font-mono ${m.prize_diff >= 0 ? 'text-emerald-400' : 'text-rose-400'}">${m.prize_diff >= 0 ? '+' : ''}${m.prize_diff}</td>
      </tr>
    `;
  });
  tbody.innerHTML = html;

  renderGauntletBarChart(chartData);
  renderGauntletRadarChart(chartData);
  renderGauntletPrizeChart(chartData);
}

function renderGauntletBarChart(chartData) {
  const ctx = document.getElementById('gauntlet-bar-canvas').getContext('2d');
  if (gauntletBarChart) gauntletBarChart.destroy();
  const colors = chartData.win_rates.map(wr => wr >= 55 ? '#10b981' : (wr >= 45 ? '#f59e0b' : '#f43f5e'));

  gauntletBarChart = new Chart(ctx, {
    type: 'bar',
    data: {
      labels: chartData.labels,
      datasets: [{ label: 'Win Rate (%)', data: chartData.win_rates, backgroundColor: colors, borderRadius: 6 }]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      scales: {
        y: { beginAtZero: true, max: 100, grid: { color: 'rgba(51, 65, 85, 0.4)' }, ticks: { color: '#94a3b8' } },
        x: { grid: { display: false }, ticks: { color: '#cbd5e1', font: { size: 9 } } }
      },
      plugins: { legend: { display: false } }
    }
  });
}

function renderGauntletRadarChart(chartData) {
  const ctx = document.getElementById('gauntlet-radar-canvas').getContext('2d');
  if (gauntletRadarChart) gauntletRadarChart.destroy();

  gauntletRadarChart = new Chart(ctx, {
    type: 'radar',
    data: {
      labels: chartData.labels,
      datasets: [{
        label: 'Win Rate (%)',
        data: chartData.win_rates,
        backgroundColor: 'rgba(99, 102, 241, 0.25)',
        borderColor: '#6366f1',
        pointBackgroundColor: '#818cf8',
        borderWidth: 2
      }]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      scales: {
        r: {
          min: 0, max: 100,
          ticks: { stepSize: 25, color: '#64748b', backdropColor: 'transparent' },
          grid: { color: 'rgba(51, 65, 85, 0.4)' },
          pointLabels: { color: '#cbd5e1', font: { size: 9 } }
        }
      },
      plugins: { legend: { display: false } }
    }
  });
}

function renderGauntletPrizeChart(chartData) {
  const ctx = document.getElementById('gauntlet-prize-canvas').getContext('2d');
  if (gauntletPrizeChart) gauntletPrizeChart.destroy();
  const colors = chartData.prize_diffs.map(p => p >= 0 ? '#38bdf8' : '#f43f5e');

  gauntletPrizeChart = new Chart(ctx, {
    type: 'bar',
    data: {
      labels: chartData.labels,
      datasets: [{ label: 'Net Prize Differential', data: chartData.prize_diffs, backgroundColor: colors, borderRadius: 6 }]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      scales: {
        y: { grid: { color: 'rgba(51, 65, 85, 0.4)' }, ticks: { color: '#94a3b8' } },
        x: { grid: { display: false }, ticks: { color: '#cbd5e1', font: { size: 9 } } }
      },
      plugins: { legend: { display: false } }
    }
  });
}

// -------------------------------------------------------------
// TAB 2: SCRATCH DECK BUILDER, TARGETED COUNTER & ROGUE INNOVATOR
// -------------------------------------------------------------
async function generateScratchDeck() {
  const attacker = document.getElementById('builder-attacker-input').value.trim() || "Lillie's Clefairy ex";
  const secondary = document.getElementById('builder-secondary-input')?.value.trim() || null;
  const aceSpec = document.getElementById('builder-ace-input').value.trim() || null;

  try {
    const res = await fetch('/api/build_scratch_deck', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ attacker: attacker, secondary_attacker: secondary, ace_spec: aceSpec })
    });

    const data = await res.json();
    if (!data.success) {
      alert("Error generating deck: " + data.error);
      return;
    }

    document.getElementById('builder-deck-output').value = data.ptcgl_text;
    renderBuilderDonut(data.composition);
    document.getElementById('builder-count-pkmn').textContent = data.composition.pokemon;
    document.getElementById('builder-count-tr').textContent = data.composition.trainers;
    document.getElementById('builder-count-nr').textContent = data.composition.energy;
    document.getElementById('builder-ace-badge').textContent = data.ace_spec;
    document.getElementById('builder-mode-title').textContent = `Synthesized: ${attacker}${secondary ? ' + ' + secondary : ''}`;
    document.getElementById('builder-strategy-box').classList.add('hidden');
  } catch (err) {
    alert("Network error: " + err.message);
  }
}

async function buildTargetedCounterDeck() {
  const targetSelect = document.getElementById('builder-target-select');
  const targetName = targetSelect ? targetSelect.value : "Dragapult ex";
  const customTargetText = document.getElementById('builder-custom-target-input')?.value.trim() || "";

  try {
    const res = await fetch('/api/target_counter_deck', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ target_name: targetName, target_deck_text: customTargetText })
    });

    const data = await res.json();
    if (!data.success) {
      alert("Error: " + data.error);
      return;
    }

    document.getElementById('builder-deck-output').value = data.ptcgl_text;
    renderBuilderDonut(data.composition);
    document.getElementById('builder-count-pkmn').textContent = data.composition.pokemon;
    document.getElementById('builder-count-tr').textContent = data.composition.trainers;
    document.getElementById('builder-count-nr').textContent = data.composition.energy;
    document.getElementById('builder-ace-badge').textContent = data.ace_spec;

    document.getElementById('builder-mode-title').textContent = `🎯 Counter vs ${data.target_deck}: ${data.counter_deck_name}`;
    const stratBox = document.getElementById('builder-strategy-box');
    stratBox.classList.remove('hidden');
    document.getElementById('builder-strategy-text').innerHTML = data.strategy_rationale.replace(/\n/g, '<br>');
  } catch (err) {
    alert("Network error: " + err.message);
  }
}

async function discoverRogueDeck() {
  try {
    const res = await fetch('/api/generate_rogue_deck', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({})
    });

    const data = await res.json();
    if (!data.success) {
      alert("Error: " + data.error);
      return;
    }

    document.getElementById('builder-deck-output').value = data.ptcgl_text;
    renderBuilderDonut(data.composition);
    document.getElementById('builder-count-pkmn').textContent = data.composition.pokemon;
    document.getElementById('builder-count-tr').textContent = data.composition.trainers;
    document.getElementById('builder-count-nr').textContent = data.composition.energy;
    document.getElementById('builder-ace-badge').textContent = data.ace_spec;

    document.getElementById('builder-mode-title').textContent = `🎲 Rogue: ${data.rogue_name}`;
    const stratBox = document.getElementById('builder-strategy-box');
    stratBox.classList.remove('hidden');
    document.getElementById('builder-strategy-text').innerHTML = `<b>Archetype Concept:</b> ${data.archetype_concept}<br><br><b>Why it beats the meta:</b><br>${data.why_it_wins}`;
  } catch (err) {
    alert("Network error: " + err.message);
  }
}

function renderBuilderDonut(comp) {
  const ctx = document.getElementById('builder-donut-canvas').getContext('2d');
  if (builderDonutChart) builderDonutChart.destroy();

  builderDonutChart = new Chart(ctx, {
    type: 'doughnut',
    data: {
      labels: ['Pokémon', 'Trainers', 'Energy'],
      datasets: [{ data: [comp.pokemon, comp.trainers, comp.energy], backgroundColor: ['#f59e0b', '#3b82f6', '#10b981'], borderWidth: 0 }]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { position: 'bottom', labels: { color: '#cbd5e1', font: { size: 11 } } } },
      cutout: '70%'
    }
  });
}

async function parsePastedDeck(context) {
  const text = document.getElementById(`${context}-deck-input`).value.trim();
  if (!text) return;

  try {
    const res = await fetch('/api/parse_deck', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ deck_text: text })
    });

    const data = await res.json();
    if (data.success) {
      const statusBadge = document.getElementById(`${context}-valid-badge`);
      if (statusBadge) {
        const compStr = `${data.composition.pokemon}/${data.composition.trainers}/${data.composition.energy}`;
        const rotated = data.rotated_cards || [];
        if (data.is_valid && rotated.length === 0) {
          statusBadge.textContent = `✅ 2026 Standard Legal H/I/J (${compStr})`;
          statusBadge.className = "px-2.5 py-0.5 rounded-full text-xs font-bold bg-emerald-500/20 text-emerald-300 border border-emerald-500/40";
        } else if (data.is_valid && rotated.length > 0) {
          statusBadge.textContent = `⚠️ Valid 60 (${compStr}) • ${rotated.length} Rotated G-Mark Card(s): ${rotated.slice(0, 3).join(', ')}`;
          statusBadge.className = "px-2.5 py-0.5 rounded-full text-xs font-bold bg-amber-500/20 text-amber-300 border border-amber-500/40";
        } else {
          statusBadge.textContent = `❌ Invalid: ${data.errors[0]}`;
          statusBadge.className = "px-2.5 py-0.5 rounded-full text-xs font-bold bg-rose-500/20 text-rose-300 border border-rose-500/40";
        }
      }
    }
  } catch (err) {
    console.error("Parse check error:", err);
  }
}

function copyDeckText(textareaId) {
  const text = document.getElementById(textareaId)?.value;
  if (!text) return;
  navigator.clipboard.writeText(text).then(() => alert("Decklist copied to clipboard!"));
}

// -------------------------------------------------------------
// TAB 3: ANTI-META EV TOURNAMENT OPTIMIZER (1st & 2nd ORDER)
// -------------------------------------------------------------
function updateSliderTotals() {
  const ids = ['dp', 'tm', 'zr', 'ak', 'sk', 'ex', 'cz'];
  let sum = 0;
  ids.forEach(k => {
    const el = document.getElementById(`slider-${k}`);
    const valEl = document.getElementById(`slider-${k}-val`);
    if (el && valEl) {
      const v = parseInt(el.value || "0", 10);
      valEl.textContent = `${v}%`;
      sum += v;
    }
  });
  const totalBadge = document.getElementById('slider-total-badge');
  if (totalBadge) {
    totalBadge.textContent = sum === 100 ? 'Total: 100%' : `Raw: ${sum}% (Auto-Normalized)`;
  }
}

function applyWorldsPreset(preset) {
  let vals;
  if (preset === 'dec2026') {
    // Verified Nov/Dec 2026 LAIC São Paulo + Stuttgart + Las Vegas Regional field
    vals = { dp: 20, tm: 14, zr: 15, ak: 8, sk: 8, ex: 19, cz: 16 };
  } else if (preset === 'day1') {
    vals = { dp: 43, tm: 11, zr: 8, ak: 7, sk: 6, ex: 15, cz: 10 };
  } else {
    vals = { dp: 30, tm: 14, zr: 8, ak: 10, sk: 8, ex: 16, cz: 14 };
  }

  Object.keys(vals).forEach(k => {
    const el = document.getElementById(`slider-${k}`);
    if (el) el.value = vals[k];
  });
  updateSliderTotals();
}

async function runAntiMetaOptimizer() {
  const dpShare = parseFloat(document.getElementById('slider-dp').value) / 100;
  const tmShare = parseFloat(document.getElementById('slider-tm').value) / 100;
  const zrShare = parseFloat(document.getElementById('slider-zr').value) / 100;
  const akShare = parseFloat(document.getElementById('slider-ak').value) / 100;
  const skShare = parseFloat(document.getElementById('slider-sk').value) / 100;
  const exShare = parseFloat(document.getElementById('slider-ex').value) / 100;
  const czShare = parseFloat(document.getElementById('slider-cz').value) / 100;
  const include2nd = document.getElementById('antimeta-second-order')?.checked ?? true;

  const total = dpShare + tmShare + zrShare + akShare + skShare + exShare + czShare;
  if (total <= 0) {
    alert("Please set at least one expected meta share percentage.");
    return;
  }

  const metaDist = {
    "Dragapult ex": dpShare / total,
    "Teal Mask / Lillie's Clefairy": tmShare / total,
    "N's Zoroark ex": zrShare / total,
    "Alakazam / Dudunsparce": akShare / total,
    "Slowking": skShare / total,
    "Mega Lopunny ex / Dusknoir": (exShare * 0.45) / total,
    "Mega Rayquaza ex": (exShare * 0.32) / total,
    "Mega Excadrill ex / Metang": (exShare * 0.23) / total,
    "Teal Mask / Hydrapple ex": (czShare * 0.40) / total,
    "Crustle": (czShare * 0.35) / total,
    "Dipplin / Thwackey (Festival Lead)": (czShare * 0.25) / total
  };

  const btn = document.getElementById('btn-run-antimeta');
  const spinner = document.getElementById('antimeta-spinner');
  btn.disabled = true;
  spinner.classList.remove('hidden');

  try {
    const res = await fetch('/api/optimize_anti_meta', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        meta_distribution: metaDist,
        mcts_iterations: 20,
        include_second_order: include2nd,
        counter_shift_weight: 0.30
      })
    });

    const data = await res.json();
    if (!data.success) {
      alert("Optimizer error: " + data.error);
      return;
    }

    document.getElementById('antimeta-best-name').textContent = data.best_deck_name;
    document.getElementById('antimeta-best-wr').textContent = `${(data.expected_winrate * 100).toFixed(1)}% Expected Field Win Rate`;
    document.getElementById('antimeta-deck-output').value = data.ptcgl_text;

    if (data.effective_meta_distribution) {
      const box = document.getElementById('antimeta-shifted-box');
      const txt = document.getElementById('antimeta-shifted-text');
      const entries = Object.entries(data.effective_meta_distribution)
        .sort((a, b) => b[1] - a[1])
        .slice(0, 7)
        .map(([k, v]) => `${k}: <b>${(v * 100).toFixed(1)}%</b>`);
      txt.innerHTML = entries.join(' • ');
      box.classList.remove('hidden');
    }

    renderAntiMetaChart(data.candidates_chart);
  } catch (err) {
    alert("Network error: " + err.message);
  } finally {
    btn.disabled = false;
    spinner.classList.add('hidden');
  }
}

function renderAntiMetaChart(chartData) {
  const ctx = document.getElementById('antimeta-bar-canvas').getContext('2d');
  if (antiMetaChart) antiMetaChart.destroy();

  antiMetaChart = new Chart(ctx, {
    type: 'bar',
    data: {
      labels: chartData.labels,
      datasets: [{ label: 'Field EV (%)', data: chartData.win_rates, backgroundColor: '#10b981', borderRadius: 6 }]
    },
    options: {
      indexAxis: 'y',
      responsive: true,
      maintainAspectRatio: false,
      scales: {
        x: { beginAtZero: true, max: 100, grid: { color: 'rgba(51, 65, 85, 0.4)' }, ticks: { color: '#94a3b8' } },
        y: { grid: { display: false }, ticks: { color: '#f8fafc', font: { size: 10, weight: 'bold' } } }
      },
      plugins: { legend: { display: false } }
    }
  });
}

// -------------------------------------------------------------
// TAB 4: STRATEGIC MATCHUP GUIDE & PRIZE MAP
// -------------------------------------------------------------
async function generateStrategyGuide() {
  const myDeckPreset = document.getElementById('plan-my-select').value;
  const myDeckPasted = document.getElementById('gauntlet-deck-input').value;
  const oppDeck = document.getElementById('plan-opp-select').value;

  try {
    const res = await fetch('/api/generate_gameplan', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        my_deck_name: myDeckPreset || "My Custom Deck",
        my_deck_text: myDeckPreset ? "" : myDeckPasted,
        opp_archetype: oppDeck
      })
    });

    const data = await res.json();
    if (!data.success) {
      alert("Error generating gameplan: " + data.error);
      return;
    }

    const plan = data.gameplan;
    document.getElementById('plan-title').textContent = plan.matchup_title;
    document.getElementById('plan-prize-text').innerHTML = plan.prize_map_plan.replace(/\n/g, '<br>');
    document.getElementById('plan-setup-text').textContent = plan.turn_1_2_setup;

    const badgesEl = document.getElementById('plan-weakness-badges');
    if (badgesEl) {
      let bHtml = '';
      (plan.weakness_advantages || []).slice(0, 2).forEach(a => {
        bHtml += `<span class="px-2 py-0.5 rounded-full bg-emerald-500/20 text-emerald-300 border border-emerald-500/40 font-semibold">×2 Adv: ${a}</span>`;
      });
      (plan.weakness_vulnerabilities || []).slice(0, 2).forEach(v => {
        bHtml += `<span class="px-2 py-0.5 rounded-full bg-rose-500/20 text-rose-300 border border-rose-500/40 font-semibold">×2 Risk: ${v}</span>`;
      });
      badgesEl.innerHTML = bHtml;
    }

    document.getElementById('plan-warnings-list').innerHTML = plan.threat_warnings.map(w => `<li class="flex items-start gap-2"><span class="text-rose-400 font-bold">•</span><span>${w}</span></li>`).join('');
    document.getElementById('plan-dos-list').innerHTML = plan.dos.map(d => `<li class="flex items-start gap-2"><span class="text-emerald-400 font-bold">✓</span><span>${d}</span></li>`).join('');
    document.getElementById('plan-donts-list').innerHTML = plan.donts.map(d => `<li class="flex items-start gap-2"><span class="text-rose-400 font-bold">✗</span><span>${d}</span></li>`).join('');
  } catch (err) {
    alert("Network error: " + err.message);
  }
}

// -------------------------------------------------------------
// TAB 5: AI COACH & INTERACTIVE PRACTICE ARENA
// -------------------------------------------------------------
function switchCoachMode(mode) {
  const modes = ['arena', 'live', 'audit'];
  modes.forEach(m => {
    const el = document.getElementById(`coach-mode-${m}`);
    const btn = document.getElementById(`coach-sub-${m}`);
    if (!el || !btn) return;
    if (m === mode) {
      el.classList.remove('hidden');
      btn.className = "px-3 py-1.5 rounded-lg bg-cyan-600 text-white transition";
    } else {
      el.classList.add('hidden');
      btn.className = "px-3 py-1.5 rounded-lg text-slate-400 transition";
    }
  });
}

function renderPokemonCardBox(p, isActive = false) {
  if (!p) return `<div class="text-slate-500 italic text-[11px]">Empty</div>`;
  const pct = Math.max(0, Math.min(100, Math.round((p.hp / Math.max(1, p.max_hp)) * 100)));
  const barColor = pct > 50 ? 'bg-emerald-500' : (pct > 25 ? 'bg-amber-400' : 'bg-rose-500');
  const energies = (p.energies || []).map(e => `<span class="px-1 py-0.5 rounded bg-slate-800 text-[9px] text-sky-300">${e.replace(' Energy', '')}</span>`).join(' ');
  const toolBadge = p.tool ? `<span class="px-1.5 py-0.5 rounded bg-purple-500/20 text-purple-300 text-[9px]">🔧 ${p.tool}</span>` : '';
  const condBadge = (p.conditions || []).length ? `<span class="px-1.5 py-0.5 rounded bg-rose-500/20 text-rose-300 text-[9px]">${p.conditions.join(', ')}</span>` : '';
  return `
    <div class="${isActive ? 'space-y-1.5' : 'bg-slate-900/70 border border-slate-700/70 rounded-lg p-2 min-w-[130px] space-y-1'}">
      <div class="flex justify-between items-center gap-1">
        <span class="font-bold text-slate-100 ${isActive ? 'text-xs' : 'text-[11px]'} truncate">${p.name}</span>
        <span class="font-mono text-[10px] text-amber-300">${p.hp}/${p.max_hp}</span>
      </div>
      <div class="w-full h-1.5 bg-slate-800 rounded-full overflow-hidden">
        <div class="h-full ${barColor}" style="width: ${pct}%"></div>
      </div>
      <div class="flex flex-wrap gap-1">${energies} ${toolBadge} ${condBadge}</div>
    </div>
  `;
}

function renderArenaState(data) {
  activeSessionId = data.session_id;
  document.getElementById('arena-board-wrapper').classList.remove('hidden');

  document.getElementById('arena-turn-badge').textContent = `Turn ${data.turn_number}`;
  document.getElementById('arena-stadium-badge').textContent = `Stadium: ${data.stadium || 'None'}`;
  document.getElementById('arena-winprob-bar').style.width = `${data.win_probability}%`;
  document.getElementById('arena-winprob-text').textContent = `${data.win_probability}%`;

  // Opponent
  document.getElementById('arena-opp-name').textContent = data.opponent.name;
  document.getElementById('arena-opp-prizes').textContent = `Prizes: ${data.opponent.prizes_remaining}`;
  document.getElementById('arena-opp-hand').textContent = `Hand: ${data.opponent.hand_count}`;
  document.getElementById('arena-opp-deck').textContent = `Deck: ${data.opponent.deck_count}`;
  document.getElementById('arena-opp-active').innerHTML = renderPokemonCardBox(data.opponent.active, true);
  document.getElementById('arena-opp-bench').innerHTML = data.opponent.bench.length
    ? data.opponent.bench.map(b => renderPokemonCardBox(b, false)).join('')
    : '<span class="text-slate-500 italic text-[11px]">Bench empty</span>';

  // Human
  document.getElementById('arena-my-name').textContent = data.human.name;
  document.getElementById('arena-my-prizes').textContent = `Prizes: ${data.human.prizes_remaining}`;
  document.getElementById('arena-my-deck').textContent = `Deck: ${data.human.deck_count}`;
  document.getElementById('arena-my-discard').textContent = `Discard: ${data.human.discard_count}`;
  document.getElementById('arena-my-active').innerHTML = renderPokemonCardBox(data.human.active, true);
  document.getElementById('arena-my-bench').innerHTML = data.human.bench.length
    ? data.human.bench.map(b => renderPokemonCardBox(b, false)).join('')
    : '<span class="text-slate-500 italic text-[11px]">Bench empty</span>';
  document.getElementById('arena-my-hand').innerHTML = data.human.hand.map(c =>
    `<span class="px-2 py-0.5 rounded-md bg-slate-800 border border-slate-700 text-slate-200 text-[10px]">${c}</span>`
  ).join('');

  // Game Over Banner & Legal Moves
  const overEl = document.getElementById('arena-gameover-banner');
  const movesEl = document.getElementById('arena-moves-list');
  if (data.game_over) {
    overEl.classList.remove('hidden');
    overEl.textContent = `🏆 ${data.win_reason}`;
    movesEl.innerHTML = '';
  } else {
    overEl.classList.add('hidden');
    movesEl.innerHTML = data.legal_moves.map(m => {
      const style = m.type === 'attack'
        ? 'bg-rose-600/25 hover:bg-rose-600/45 border-rose-500/50 text-rose-200'
        : (m.type === 'pass'
          ? 'bg-slate-800/80 hover:bg-slate-700 border-slate-700 text-slate-400'
          : 'bg-indigo-600/20 hover:bg-indigo-600/40 border-indigo-500/40 text-indigo-200');
      return `<button onclick="playArenaMove(${m.index})" class="text-left p-2 rounded-lg border text-[11px] font-medium transition ${style}">${m.label}</button>`;
    }).join('');
  }

  // Last move grade
  if (data.last_move_grade) {
    const g = data.last_move_grade;
    const gTitle = document.getElementById('arena-grade-title');
    const gComm = document.getElementById('arena-grade-comment');
    const gradeColor = g.grade === 'Best Move' ? 'text-emerald-400' : (g.grade === 'Good Move' ? 'text-sky-400' : (g.grade === 'Inaccuracy' ? 'text-amber-400' : 'text-rose-400'));
    gTitle.className = `text-sm font-bold ${gradeColor}`;
    gTitle.textContent = `${g.grade} (Δ ${(g.delta * 50).toFixed(1)}% Win Prob)`;
    gComm.textContent = g.comment;
  }

  // Log
  document.getElementById('arena-log').innerHTML = (data.log || []).slice().reverse().map(line =>
    `<div class="border-b border-slate-800/60 pb-1">${line}</div>`
  ).join('');
}

async function startPracticeMatch() {
  const myDeck = document.getElementById('arena-my-deck').value;
  const oppDeck = document.getElementById('arena-opp-deck').value;
  const aiTier = document.getElementById('arena-ai-tier').value;

  try {
    const res = await fetch('/api/match/start', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ my_archetype: myDeck, opp_archetype: oppDeck, ai_tier: aiTier })
    });
    const data = await res.json();
    if (!data.success) {
      alert("Error starting match: " + data.error);
      return;
    }
    document.getElementById('arena-coach-recs').innerHTML = '<p class="italic text-slate-500">Click "Ask AI Coach" for ISMCTS recommendations.</p>';
    renderArenaState(data);
  } catch (err) {
    alert("Network error: " + err.message);
  }
}

async function playArenaMove(moveIndex) {
  if (!activeSessionId) return;
  try {
    const res = await fetch('/api/match/action', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ session_id: activeSessionId, move_index: moveIndex, grade_move: true })
    });
    const data = await res.json();
    if (!data.success) {
      alert("Move error: " + data.error);
      return;
    }
    renderArenaState(data);
  } catch (err) {
    alert("Network error: " + err.message);
  }
}

async function askArenaCoach() {
  if (!activeSessionId) return;
  const recsEl = document.getElementById('arena-coach-recs');
  recsEl.innerHTML = '<p class="text-cyan-400">⚡ Running Multi-Determinization ISMCTS...</p>';
  try {
    const res = await fetch('/api/match/coach', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ session_id: activeSessionId })
    });
    const data = await res.json();
    if (!data.success) {
      recsEl.innerHTML = `<p class="text-rose-400">${data.error}</p>`;
      return;
    }
    recsEl.innerHTML = data.recommended_moves.map((m, i) => `
      <div class="p-2 rounded-lg bg-slate-900/80 border border-slate-700/70">
        <div class="flex justify-between font-bold">
          <span class="text-cyan-300">#${i + 1}</span>
          <span class="text-emerald-400 font-mono">${m.win_prob}% Win</span>
        </div>
        <div class="text-slate-200 mt-0.5">${m.description}</div>
      </div>
    `).join('');
  } catch (err) {
    recsEl.innerHTML = `<p class="text-rose-400">Network error: ${err.message}</p>`;
  }
}

async function evaluateLiveBoard() {
  const splitList = (id) => (document.getElementById(id)?.value || '').split(',').map(s => s.trim()).filter(Boolean);
  const payload = {
    p1_active_name: document.getElementById('live-p1-active').value.trim(),
    p1_active_hp: parseInt(document.getElementById('live-p1-hp').value || "190", 10),
    p1_active_energy: splitList('live-p1-energy'),
    p1_bench_names: splitList('live-p1-bench'),
    p1_hand_names: splitList('live-p1-hand'),
    p1_prizes_remaining: parseInt(document.getElementById('live-p1-prizes').value || "4", 10),
    p2_active_name: document.getElementById('live-p2-active').value.trim(),
    p2_active_hp: parseInt(document.getElementById('live-p2-hp').value || "320", 10),
    p2_bench_names: splitList('live-p2-bench'),
    p2_prizes_remaining: parseInt(document.getElementById('live-p2-prizes').value || "6", 10),
    stadium_name: document.getElementById('live-stadium').value.trim() || null,
    p1_ko_last_turn: document.getElementById('live-ko-last').checked
  };

  try {
    const res = await fetch('/api/coach_eval', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
    const data = await res.json();
    if (!data.success) {
      alert("Coach evaluation error: " + data.error);
      return;
    }

    document.getElementById('live-winprob-badge').textContent = `Win Prob: ${data.win_probability}%`;
    document.getElementById('live-advice-banner').textContent = data.tactical_advice;
    document.getElementById('live-recs-list').innerHTML = data.recommended_moves.map((m, i) => `
      <div class="p-3 rounded-xl bg-slate-900/80 border border-slate-700/70 flex justify-between items-center gap-3">
        <div>
          <span class="text-cyan-400 font-bold mr-2">#${i + 1}</span>
          <span class="text-slate-200">${m.description}</span>
        </div>
        <span class="font-mono font-bold text-emerald-400 whitespace-nowrap">${m.win_prob}%</span>
      </div>
    `).join('');
  } catch (err) {
    alert("Network error: " + err.message);
  }
}

// -------------------------------------------------------------
// SUB-MODE C: SO-ISMCTS OPTIMALITY AUDIT & REPLAY INSPECTOR
// -------------------------------------------------------------
let activeReplayData = null;
let activeReplayIdx = 0;

async function runAIAuditSuite() {
  const btn = document.getElementById('btn-run-audit');
  btn.disabled = true;
  btn.textContent = '⚡ Running 5-Layer Audit...';
  try {
    const res = await fetch('/api/run_ai_audit', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ puzzle_iterations: 100, include_ladder: false })
    });
    const data = await res.json();
    if (!data.success) {
      alert("Audit failed: " + data.error);
      return;
    }
    const a = data.audit;
    const l1 = a.layer1_leak_audit;
    const l2 = a.layer2_zero_sum;
    const l3 = a.layer3_puzzles;

    document.getElementById('audit-summary-cards').classList.remove('hidden');
    document.getElementById('audit-puzzles-table').classList.remove('hidden');

    const setCard = (id, pass, text, detail) => {
      const sEl = document.getElementById(`${id}-status`);
      const dEl = document.getElementById(`${id}-detail`);
      sEl.className = `text-sm font-bold ${pass ? 'text-emerald-400' : 'text-rose-400'}`;
      sEl.textContent = `${pass ? '✅ PASS' : '❌ FAIL'} — ${text}`;
      dEl.textContent = detail;
    };

    setCard('audit-l1', l1.passed, 'No Deck/Hand Leaks', `Own deck shuffled: ${l1.own_deck_randomized} • Known top-deck kept: ${l1.known_top_deck_preserved}`);
    setCard('audit-l2', l2.passed, `Max Error ${l2.max_asymmetry_error}`, `Exact zero-sum verified across ${l2.states_checked} mid-game boards`);
    setCard('audit-l3', l3.passed, `${l3.score_passed}/${l3.score_total} (${l3.accuracy_pct}%)`, `Completed full audit in ${a.elapsed_seconds}s`);

    document.getElementById('audit-puzzles-body').innerHTML = l3.puzzles.map(pz => {
      const top = pz.top_candidates && pz.top_candidates[0];
      const badge = pz.passed
        ? '<span class="px-1.5 py-0.5 rounded bg-emerald-500/20 text-emerald-300 font-bold">PASS</span>'
        : '<span class="px-1.5 py-0.5 rounded bg-rose-500/20 text-rose-300 font-bold">FAIL</span>';
      return `
        <tr class="hover:bg-slate-800/40">
          <td class="p-2 font-mono font-bold text-indigo-300">${pz.id}</td>
          <td class="p-2">${badge}</td>
          <td class="p-2 text-slate-200">${pz.title}</td>
          <td class="p-2 text-slate-300">${pz.chosen_desc}</td>
          <td class="p-2 font-mono text-amber-300 whitespace-nowrap">${top ? `${top.visits} (${top.visit_share}%)` : '--'} • d=${pz.max_tree_depth}</td>
        </tr>
      `;
    }).join('');
  } catch (err) {
    alert("Network error running audit: " + err.message);
  } finally {
    btn.disabled = false;
    btn.textContent = '🧪 Run Optimality Audit';
  }
}

async function runAnnotatedReplay() {
  const btn = document.getElementById('btn-run-replay');
  btn.disabled = true;
  btn.textContent = '⚡ Recording...';
  try {
    const res = await fetch('/api/replay_match', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        deck1_name: document.getElementById('replay-p1-deck').value,
        deck2_name: document.getElementById('replay-p2-deck').value,
        tier1: document.getElementById('replay-p1-tier').value,
        tier2: document.getElementById('replay-p2-tier').value,
        mcts_iterations: 60,
        max_turns: 30
      })
    });
    const data = await res.json();
    if (!data.success) {
      alert("Replay error: " + data.error);
      return;
    }
    activeReplayData = data.replay;
    activeReplayIdx = 0;

    document.getElementById('replay-viewer-box').classList.remove('hidden');
    document.getElementById('replay-result-banner').textContent = `🏆 Winner: ${activeReplayData.winner} (${activeReplayData.win_reason})`;
    document.getElementById('replay-meta-stats').textContent = `${activeReplayData.total_turns} turns • ${activeReplayData.total_steps} actions • ${activeReplayData.mcts_decisions} SO-ISMCTS decisions (Avg depth: ${activeReplayData.avg_tree_depth}, Max depth: ${activeReplayData.max_tree_depth}) in ${activeReplayData.elapsed_seconds}s`;

    const scrubber = document.getElementById('replay-scrubber');
    scrubber.max = Math.max(0, activeReplayData.steps.length - 1);
    scrubber.value = 0;
    renderReplayStep(0);
  } catch (err) {
    alert("Network error recording replay: " + err.message);
  } finally {
    btn.disabled = false;
    btn.textContent = '▶ Record Replay';
  }
}

function stepReplay(delta) {
  if (!activeReplayData || !activeReplayData.steps.length) return;
  const next = Math.max(0, Math.min(activeReplayData.steps.length - 1, activeReplayIdx + delta));
  document.getElementById('replay-scrubber').value = next;
  renderReplayStep(next);
}

function jumpNextMctsStep() {
  if (!activeReplayData || !activeReplayData.steps.length) return;
  for (let i = activeReplayIdx + 1; i < activeReplayData.steps.length; i++) {
    if (activeReplayData.steps[i].ismcts) {
      document.getElementById('replay-scrubber').value = i;
      renderReplayStep(i);
      return;
    }
  }
  // Wrap to first ISMCTS step
  for (let i = 0; i <= activeReplayIdx; i++) {
    if (activeReplayData.steps[i].ismcts) {
      document.getElementById('replay-scrubber').value = i;
      renderReplayStep(i);
      return;
    }
  }
}

function renderReplayStep(idx) {
  if (!activeReplayData || !activeReplayData.steps[idx]) return;
  activeReplayIdx = idx;
  const st = activeReplayData.steps[idx];

  document.getElementById('replay-step-label').textContent = `Step ${st.step}/${activeReplayData.steps.length} (Turn ${st.turn})`;
  document.getElementById('replay-winprob-label').textContent = `P1 Win: ${st.p1_win_prob}%`;
  document.getElementById('replay-actor-badge').textContent = `Turn ${st.turn} • ${st.actor} • Stadium: ${st.stadium || 'None'}`;
  document.getElementById('replay-action-text').textContent = st.action_desc;

  const fmtSide = (side) => {
    const act = side.active
      ? `<div class="font-bold text-slate-100">Active: ${side.active.name} (${side.active.hp}/${side.active.max_hp} HP, ${side.active.energies}E${side.active.tool ? ', ' + side.active.tool : ''})</div>`
      : `<div class="italic text-slate-500">Active: None</div>`;
    const bench = side.bench.length
      ? `<div class="text-slate-400">Bench: ${side.bench.map(b => `${b.name}(${b.hp}HP,${b.energies}E)`).join(', ')}</div>`
      : `<div class="text-slate-500">Bench: Empty</div>`;
    return `${act}${bench}<div class="text-[10px] text-slate-500">Hand: ${side.hand_count} • Deck: ${side.deck_count}</div>`;
  };

  document.getElementById('replay-p1-prizes').textContent = `(${st.p1.prizes} Prizes)`;
  document.getElementById('replay-p2-prizes').textContent = `(${st.p2.prizes} Prizes)`;
  document.getElementById('replay-p1-board').innerHTML = fmtSide(st.p1);
  document.getElementById('replay-p2-board').innerHTML = fmtSide(st.p2);

  const treeMeta = document.getElementById('replay-tree-meta');
  const candEl = document.getElementById('replay-mcts-candidates');
  if (st.ismcts) {
    treeMeta.textContent = `${st.ismcts.iterations} iters • ${st.ismcts.tree_nodes} nodes • depth ${st.ismcts.max_tree_depth}`;
    candEl.innerHTML = st.ismcts.top_candidates.map(c => `
      <div class="p-2 rounded-lg ${c.selected ? 'bg-indigo-950/60 border border-indigo-400/60' : 'bg-slate-950/70 border border-slate-800'} space-y-1">
        <div class="flex justify-between gap-2 text-[11px]">
          <span class="${c.selected ? 'font-bold text-indigo-200' : 'text-slate-300'} truncate">${c.selected ? '★ ' : ''}${c.description}</span>
          <span class="font-mono text-emerald-400 whitespace-nowrap">${c.win_prob}% (Q=${c.score >= 0 ? '+' : ''}${c.score})</span>
        </div>
        <div class="flex items-center gap-2">
          <div class="flex-1 h-1.5 bg-slate-800 rounded-full overflow-hidden">
            <div class="h-full ${c.selected ? 'bg-indigo-400' : 'bg-slate-500'}" style="width: ${Math.min(100, c.visit_share)}%"></div>
          </div>
          <span class="font-mono text-[10px] text-slate-400 whitespace-nowrap">${c.visits}v (${c.visit_share}%) • P=${c.prior}</span>
        </div>
      </div>
    `).join('');
  } else {
    treeMeta.textContent = 'Forced / Greedy move';
    candEl.innerHTML = '<p class="italic text-slate-500 text-[11px]">This action was played by Greedy AI or was the only legal move (click "Next ISMCTS 🔍" to jump to the next searched decision).</p>';
  }
}

// Initial Sample Charts on Load
function initSampleCharts() {
  const sampleLabels = ['Dragapult ex', 'Teal Mask / Clefairy', "N's Zoroark", 'Alakazam', 'Slowking', 'Mega Excadrill', 'Crustle', 'Charizard ex'];
  const sampleWRs = [75.0, 62.5, 50.0, 50.0, 62.5, 75.0, 37.5, 62.5];
  const sampleDiffs = [+6, +3, 0, +1, +4, +7, -3, +4];

  renderGauntletBarChart({ labels: sampleLabels, win_rates: sampleWRs });
  renderGauntletRadarChart({ labels: sampleLabels, win_rates: sampleWRs });
  renderGauntletPrizeChart({ labels: sampleLabels, prize_diffs: sampleDiffs });
  renderBuilderDonut({ pokemon: 16, trainers: 32, energy: 12 });
}
