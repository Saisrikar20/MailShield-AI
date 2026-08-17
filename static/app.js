// App State & DOM Elements
let currentTab = 'dashboard';
let currentFilter = 'ALL';
let baseEmails = [];
let allEmails = [];
let scanEventSource = null;

document.addEventListener('DOMContentLoaded', () => {
  initNavigation();
  initFilterTabs();
  initEventListeners();
  initTelegramToggle();
  loadSystemStats();
  loadEmails();
  loadConfig();
  loadOllamaModels();
});

// Counter Animation Tween (easeOutExpo)
function animateCounter(elementId, targetVal, duration = 450) {
  const el = document.getElementById(elementId);
  if (!el) return;
  const startVal = parseInt(el.textContent.replace(/,/g, '')) || 0;
  if (startVal === targetVal) return;

  const startTime = performance.now();
  function step(now) {
    const elapsed = now - startTime;
    const progress = Math.min(elapsed / duration, 1);
    const easeOutExpo = progress === 1 ? 1 : 1 - Math.pow(2, -10 * progress);
    const currentVal = Math.round(startVal + (targetVal - startVal) * easeOutExpo);
    el.textContent = currentVal.toLocaleString();
    if (progress < 1) {
      requestAnimationFrame(step);
    }
  }
  requestAnimationFrame(step);
}

// Navigation Handling with Sliding Indicator
function updateNavIndicator(activeItem) {
  const indicator = document.getElementById('nav-indicator');
  if (!indicator || !activeItem) return;
  const top = activeItem.offsetTop;
  const height = activeItem.offsetHeight;
  indicator.style.transform = `translateY(${top}px)`;
  indicator.style.height = `${height}px`;
}

function initNavigation() {
  const navItems = document.querySelectorAll('.nav-item');
  const activeItem = document.querySelector('.nav-item.active');
  if (activeItem) {
    setTimeout(() => updateNavIndicator(activeItem), 50);
  }

  navItems.forEach(item => {
    item.addEventListener('click', () => {
      const targetTab = item.dataset.tab;
      navItems.forEach(i => i.classList.remove('active'));
      item.classList.add('active');
      updateNavIndicator(item);

      document.querySelectorAll('.tab-content').forEach(tab => {
        tab.classList.remove('active');
      });
      document.getElementById(`tab-${targetTab}`).classList.add('active');
      currentTab = targetTab;

      // Update titles
      const titles = {
        dashboard: ['Inbox Overview & Analytics', 'Real-time LLM-powered email filtering for Sai Srikar'],
        inbox: ['Inbox Explorer', 'View, filter, and inspect classified emails and IMAP actions'],
        config: ['Priority Senders & Profile', 'Configure priority whitelist and view active LLM prompt context'],
        tester: ['Live Classifier Test', 'Test Ollama and hard-rule evaluation on custom email text'],
      };
      if (titles[targetTab]) {
        document.getElementById('page-title').textContent = titles[targetTab][0];
        document.getElementById('page-subtitle').textContent = titles[targetTab][1];
      }
    });
  });
}

// Filter Tabs in Inbox
function initFilterTabs() {
  const filterBtns = document.querySelectorAll('.filter-btn');
  filterBtns.forEach(btn => {
    btn.addEventListener('click', () => {
      filterBtns.forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      currentFilter = btn.dataset.filter;
      renderEmailTable();
    });
  });

  const searchInput = document.getElementById('inbox-search');
  if (searchInput) {
    let ragDebounce = null;
    searchInput.addEventListener('input', () => {
      clearTimeout(ragDebounce);
      const query = searchInput.value.trim();
      if (query.length >= 2) {
        ragDebounce = setTimeout(async () => {
          try {
            const res = await fetch('/api/rag/search', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ query }),
            });
            if (res.ok) {
              const data = await res.json();
              if (data.results && data.results.length > 0) {
                allEmails = data.results;
                renderEmailTable();
                return;
              }
            }
          } catch (e) {
            console.error('RAG Search Error:', e);
          }
          allEmails = [...baseEmails];
          renderEmailTable();
        }, 250);
      } else {
        allEmails = [...baseEmails];
        renderEmailTable();
      }
    });
  }
}

function initEventListeners() {
  document.getElementById('btn-scan').addEventListener('click', startLiveScan);
  document.getElementById('btn-clear-terminal').addEventListener('click', clearTerminal);
  document.getElementById('btn-add-priority').addEventListener('click', addPrioritySender);
  document.getElementById('btn-run-test').addEventListener('click', runClassifierTest);
  document.getElementById('modal-close-btn').addEventListener('click', closeModal);

  // Close modal on background click
  document.getElementById('email-modal').addEventListener('click', (e) => {
    if (e.target.id === 'email-modal') closeModal();
  });
}

// System Stats & Health with Animated Counters
async function loadSystemStats() {
  try {
    const res = await fetch('/api/stats');
    const data = await res.json();

    // Stats Counters with Count-up Tweens
    if (data.stats) {
      animateCounter('count-important', data.stats.IMPORTANT || 0);
      animateCounter('count-normal', data.stats.NORMAL || 0);
      animateCounter('count-low', data.stats.LOW || 0);
      animateCounter('count-spam', data.stats.SPAM || 0);
    }

    // System Status Card
    const ollamaBadge = document.getElementById('ollama-status');
    if (data.ollama_online) {
      ollamaBadge.textContent = 'Online (' + data.models.join(', ') + ')';
      ollamaBadge.className = 'badge online';
    } else {
      ollamaBadge.textContent = 'Offline / Connecting';
      ollamaBadge.className = 'badge offline';
    }

    const tgBadge = document.getElementById('telegram-status');
    if (data.telegram_configured) {
      tgBadge.textContent = 'Active';
      tgBadge.className = 'badge online';
    } else {
      tgBadge.textContent = 'Not Configured';
      tgBadge.className = 'badge offline';
    }

    document.getElementById('priority-count-badge').textContent = `${data.priority_senders_count} configured`;
  } catch (err) {
    console.error('Failed to load stats:', err);
  }
}

// Load Emails History
async function loadEmails() {
  try {
    const res = await fetch('/api/emails');
    const data = await res.json();
    baseEmails = data.emails || [];
    allEmails = [...baseEmails];
    renderEmailTable();
  } catch (err) {
    console.error('Failed to load emails:', err);
  }
}

function getInitials(sender) {
  if (!sender) return 'EM';
  const clean = sender.replace(/<[^>]+>/g, '').trim();
  const parts = clean.split(/\s+/).filter(Boolean);
  if (parts.length >= 2) return (parts[0][0] + parts[1][0]).toUpperCase();
  if (parts.length === 1 && parts[0].length >= 2) return parts[0].substring(0, 2).toUpperCase();
  return 'EM';
}

// Render Email Explorer Feed
let inboxViewMode = 'detailed';

function setInboxViewMode(mode) {
  inboxViewMode = mode;
  const btnDetailed = document.getElementById('btn-view-detailed');
  const btnGrid = document.getElementById('btn-view-grid');
  if (btnDetailed) btnDetailed.classList.toggle('active', mode === 'detailed');
  if (btnGrid) btnGrid.classList.toggle('active', mode === 'grid');

  const container = document.getElementById('email-table-body');
  if (container) {
    container.classList.toggle('grid-mode', mode === 'grid');
  }
  renderEmailTable();
}

function renderEmailTable() {
  const container = document.getElementById('email-table-body');
  if (!container) return;
  const searchInput = document.getElementById('inbox-search');
  const search = searchInput ? searchInput.value.toLowerCase() : '';

  container.classList.toggle('grid-mode', inboxViewMode === 'grid');

  let filtered = allEmails;

  if (currentFilter !== 'ALL') {
    filtered = filtered.filter(e => e.label === currentFilter);
  }

  if (search) {
    filtered = filtered.filter(e =>
      e.subject.toLowerCase().includes(search) ||
      e.sender.toLowerCase().includes(search)
    );
  }

  if (filtered.length === 0) {
    container.innerHTML = `
      <div class="empty-feed-card" style="grid-column: 1 / -1;">
        No emails matching current filter or search criteria.
      </div>
    `;
    return;
  }

  if (inboxViewMode === 'grid') {
    // Grid Tile View Format
    container.innerHTML = filtered.map(e => `
      <div class="email-tile-card" onclick="openModal(${e.id})">
        <div class="tile-header">
          <span class="badge-pill ${e.label}">${e.label}</span>
          <span style="color: var(--text-muted); font-size: 11px;">${e.timestamp ? e.timestamp.split(' ')[1] : ''}</span>
        </div>
        <div class="tile-body">
          <div class="tile-sender-group">
            <div class="avatar-pill">${getInitials(e.sender)}</div>
            <div style="min-width: 0; flex: 1;">
              <div class="email-sender-line" style="font-weight: 600; color: var(--text-primary);">${escapeHtml(e.sender)}</div>
            </div>
          </div>
          <div class="tile-subject">${escapeHtml(e.subject)}</div>
          <div class="tile-snippet">${escapeHtml(e.body_snippet || '')}</div>
        </div>
        <div class="tile-footer">
          <span class="source-tag">${e.source}</span>
          <span class="action-tag" title="${escapeHtml(e.action)}">${escapeHtml(e.action)}</span>
        </div>
      </div>
    `).join('');
  } else {
    // Detailed List View Format
    container.innerHTML = filtered.map(e => `
      <div class="email-item-card" onclick="openModal(${e.id})">
        <div class="email-item-left">
          <div class="avatar-pill">${getInitials(e.sender)}</div>
          <div class="email-meta-info">
            <div class="email-subject-line">${escapeHtml(e.subject)}</div>
            <div class="email-sender-line">${escapeHtml(e.sender)}</div>
          </div>
        </div>
        <div class="email-item-right">
          <span class="badge-pill ${e.label}">${e.label}</span>
          <span class="source-tag">${e.source}</span>
          <span class="action-tag" title="${escapeHtml(e.action)}">${escapeHtml(e.action)}</span>
          <span style="color: var(--text-muted); font-size: 11px; white-space: nowrap;">${e.timestamp ? e.timestamp.split(' ')[1] : ''}</span>
        </div>
      </div>
    `).join('');
  }
}

// Load & Manage Ollama Models
async function loadOllamaModels() {
  try {
    const res = await fetch('/api/ollama/models');
    const data = await res.json();

    const container = document.getElementById('ollama-models-container');
    const installed = data.installed_models || [];
    const active = data.active_models || [];

    if (installed.length === 0) {
      container.innerHTML = '<span style="color: var(--text-muted); font-size: 13px;">No models detected in local Ollama instance.</span>';
      return;
    }

    container.innerHTML = installed.map(m => {
      const isChecked = active.includes(m) ? 'checked' : '';
      const activeClass = active.includes(m) ? 'active' : '';
      return `
        <label class="model-pill-item ${activeClass}">
          <input type="checkbox" value="${escapeHtml(m)}" ${isChecked} onchange="handleModelToggle()">
          <span>${escapeHtml(m)}</span>
        </label>
      `;
    }).join('');
  } catch (err) {
    console.error('Failed to load Ollama models:', err);
  }
}

async function handleModelToggle() {
  const checkboxes = document.querySelectorAll('#ollama-models-container input[type="checkbox"]');
  const selectedModels = Array.from(checkboxes).filter(cb => cb.checked).map(cb => cb.value);

  if (selectedModels.length === 0) {
    alert('At least one model must remain selected for classification.');
    loadOllamaModels();
    return;
  }

  try {
    const res = await fetch('/api/config/models', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ models: selectedModels }),
    });
    if (res.ok) {
      loadOllamaModels();
      loadSystemStats();
    }
  } catch (err) {
    console.error('Failed to update models:', err);
  }
}

// Telegram Bot Notifications Toggle
function initTelegramToggle() {
  const toggleBtn = document.getElementById('toggle-telegram-btn');
  if (!toggleBtn) return;

  toggleBtn.addEventListener('change', async () => {
    const enabled = toggleBtn.checked;
    try {
      const res = await fetch('/api/config/telegram', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ enabled }),
      });
      if (res.ok) {
        updateTelegramStatusUI(enabled);
        loadSystemStats();
      }
    } catch (err) {
      console.error('Failed to toggle Telegram:', err);
    }
  });
}

function updateTelegramStatusUI(enabled) {
  const text = document.getElementById('telegram-toggle-status-text');
  if (text) {
    text.innerHTML = enabled
      ? 'Telegram Alerts: <strong style="color: #10B981;">ENABLED</strong>'
      : 'Telegram Alerts: <strong style="color: #FF5D5D;">DISABLED</strong>';
  }
  const btn = document.getElementById('toggle-telegram-btn');
  if (btn) btn.checked = enabled;
}

// Load Configuration
async function loadConfig() {
  try {
    const res = await fetch('/api/config');
    const data = await res.json();

    // Telegram toggle status
    updateTelegramStatusUI(data.telegram_enabled !== false);

    // Priority senders list
    const list = document.getElementById('priority-senders-list');
    list.innerHTML = data.priority_senders.map(s => `
      <li class="tag-item">
        <span>${escapeHtml(s)}</span>
        <span class="tag-remove" data-sender="${escapeHtml(s)}" onclick="removePrioritySender(this.dataset.sender)">&times;</span>
      </li>
    `).join('');

    // Editable Profile Context
    const profileInput = document.getElementById('profile-text-input');
    if (profileInput) {
      profileInput.value = data.profile ? data.profile.trim() : '';
    }
  } catch (err) {
    console.error('Failed to load config:', err);
  }
}

// Save Student Profile Context
async function saveProfileContext() {
  const profileInput = document.getElementById('profile-text-input');
  const statusEl = document.getElementById('profile-save-status');
  if (!profileInput) return;

  const newProfile = profileInput.value.trim();
  if (!newProfile) {
    alert('Profile text cannot be empty.');
    return;
  }

  try {
    const res = await fetch('/api/config/profile', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ profile: newProfile }),
    });

    if (res.ok) {
      if (statusEl) {
        statusEl.textContent = '✓ Profile saved successfully!';
        setTimeout(() => { statusEl.textContent = ''; }, 3000);
      }
    } else {
      const err = await res.json();
      alert('Failed to save profile: ' + (err.detail || 'Unknown error'));
    }
  } catch (err) {
    console.error('Failed to save profile:', err);
    alert('Error connecting to backend.');
  }
}

// Priority Senders Management
async function addPrioritySender() {
  const input = document.getElementById('new-priority-input');
  const sender = input.value.trim();
  if (!sender) return;

  try {
    const res = await fetch('/api/config/priority-sender', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ sender }),
    });
    if (res.ok) {
      input.value = '';
      loadConfig();
      loadSystemStats();
    }
  } catch (err) {
    console.error('Failed to add sender:', err);
  }
}

async function removePrioritySender(sender) {
  try {
    const res = await fetch(`/api/config/priority-sender?sender=${encodeURIComponent(sender)}`, {
      method: 'DELETE',
    });
    if (res.ok) {
      loadConfig();
      loadSystemStats();
    }
  } catch (err) {
    console.error('Failed to remove sender:', err);
  }
}

// Live Classifier Single Test
async function runClassifierTest() {
  const sender = document.getElementById('test-sender').value;
  const subject = document.getElementById('test-subject').value;
  const body = document.getElementById('test-body').value;

  const btn = document.getElementById('btn-run-test');
  btn.disabled = true;
  btn.textContent = 'Evaluating with Ollama...';

  try {
    const res = await fetch('/api/test-classify', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ sender, subject, body }),
    });
    const data = await res.json();

    document.getElementById('tester-result-panel').classList.remove('hidden');
    const badge = document.getElementById('test-label-badge');
    badge.textContent = data.label;
    badge.className = `badge-pill ${data.label}`;

    document.getElementById('test-source-tag').textContent = data.source;
    document.getElementById('test-meta-priority').textContent = data.is_priority_sender ? 'Yes' : 'No';
    document.getElementById('test-meta-hard').textContent = data.hard_rule_match || 'None (LLM evaluated)';
    document.getElementById('test-meta-time').textContent = `${data.elapsed_seconds}s`;
  } catch (err) {
    alert('Test evaluation failed: ' + err.message);
  } finally {
    btn.disabled = false;
    btn.textContent = 'Run Classification Test';
  }
}

// ── Live Stream SSE Scanner ──────────────────────────────────────────────────

function startLiveScan() {
  const btn = document.getElementById('btn-scan');
  if (scanEventSource) {
    return;
  }

  btn.disabled = true;
  document.getElementById('scan-btn-text').textContent = 'Scanning...';
  document.getElementById('scan-icon').textContent = '⏳';

  const progressCard = document.getElementById('progress-container');
  progressCard.classList.remove('hidden');

  updateProgress(0, 'Connecting to Gmail IMAP...', '0 / 0');
  logTerminal('system', 'Starting live scan session via SSE stream...');

  scanEventSource = new EventSource('/api/scan/stream');

  let totalEmails = 0;
  let classifiedCount = 0;

  scanEventSource.onmessage = (event) => {
    const data = JSON.parse(event.data);

    if (data.type === 'status') {
      updateProgress(10, data.message, `${classifiedCount} / ${totalEmails}`);
      logTerminal('system', data.message);
    }
    else if (data.type === 'fetched') {
      totalEmails = data.total;
      const pct = Math.min(30, Math.round((data.index / totalEmails) * 30));
      updateProgress(pct, `Fetched headers for: ${data.subject.substring(0, 35)}...`, `${classifiedCount} / ${totalEmails}`);
      logTerminal('system', `Fetched email ${data.index}/${totalEmails}: "${data.subject.substring(0, 40)}" from ${data.sender}`);
    }
    else if (data.type === 'classified') {
      classifiedCount = data.index;
      const pct = 30 + Math.min(50, Math.round((classifiedCount / totalEmails) * 50));
      updateProgress(pct, `Classified as [${data.label}] via ${data.source}`, `${classifiedCount} / ${totalEmails}`);

      const cssClass = data.label.toLowerCase();
      logTerminal(cssClass, `[${data.label}] [${data.source}] "${data.subject.substring(0, 35)}" (${data.elapsed}s)`);
    }
    else if (data.type === 'action_applied') {
      const pct = 80 + Math.min(20, Math.round((data.index / totalEmails) * 20));
      updateProgress(pct, `Applied action: ${data.email.action}`, `${data.index} / ${totalEmails}`);

      // Add to local list and render
      allEmails.unshift(data.email);
      renderEmailTable();
      loadSystemStats();

      if (data.email.telegram_sent) {
        logTerminal('important', `✈ Telegram alert sent for: "${data.email.subject}"`);
      }
    }
    else if (data.type === 'complete') {
      updateProgress(100, data.message, `${totalEmails} / ${totalEmails}`);
      logTerminal('system', `✔ ${data.message}`);
      stopLiveScan();
    }
    else if (data.type === 'error') {
      logTerminal('error', `❌ Error: ${data.message}`);
      stopLiveScan();
    }
  };

  scanEventSource.onerror = (err) => {
    if (scanEventSource) {
      console.warn('SSE Disconnected:', err);
      logTerminal('system', 'Live stream connection closed.');
      stopLiveScan();
    }
  };
}

function stopLiveScan() {
  if (scanEventSource) {
    scanEventSource.close();
    scanEventSource = null;
  }
  const btn = document.getElementById('btn-scan');
  btn.disabled = false;
  document.getElementById('scan-btn-text').textContent = 'Scan Inbox Now';
  document.getElementById('scan-icon').innerHTML = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"></polygon></svg>';

  setTimeout(() => {
    document.getElementById('progress-container').classList.add('hidden');
  }, 4000);
}

function updateProgress(percent, detailText, countText) {
  document.getElementById('progress-bar-fill').style.width = `${percent}%`;
  document.getElementById('progress-percent-text').textContent = `${percent}%`;
  document.getElementById('progress-stage-text').textContent = detailText;
  document.getElementById('progress-count-text').textContent = countText;
}

// Console Log Utilities
function logTerminal(type, message) {
  const container = document.getElementById('console-logs');
  const now = new Date().toLocaleTimeString();

  const entry = document.createElement('div');
  entry.className = `log-entry ${type}`;
  entry.innerHTML = `
    <span class="log-time">[${now}]</span>
    <span class="log-text">${escapeHtml(message)}</span>
  `;

  container.appendChild(entry);
  container.scrollTop = container.scrollHeight;
}

function clearTerminal() {
  document.getElementById('console-logs').innerHTML = `
    <div class="log-entry system">
      <span class="log-time">[System]</span>
      <span class="log-text">Console cleared.</span>
    </div>
  `;
}

let currentModalEmailId = null;

// Modal View
function openModal(id) {
  const email = allEmails.find(e => e.id === id);
  if (!email) return;

  currentModalEmailId = id;
  document.getElementById('modal-label').textContent = email.label;
  document.getElementById('modal-label').className = `badge-pill ${email.label}`;
  document.getElementById('modal-subject').textContent = email.subject;
  document.getElementById('modal-sender').textContent = email.sender;
  document.getElementById('modal-time').textContent = email.timestamp;
  document.getElementById('modal-source').textContent = email.source;
  document.getElementById('modal-action').textContent = email.action;
  document.getElementById('modal-body-text').textContent = email.body_snippet;

  const teachSelect = document.getElementById('modal-teach-select');
  if (teachSelect) teachSelect.value = email.label;

  document.getElementById('email-modal').classList.remove('hidden');
}

async function teachModelFromModal() {
  if (!currentModalEmailId) return;
  const select = document.getElementById('modal-teach-select');
  if (!select) return;

  const correctedLabel = select.value;
  const btn = document.getElementById('modal-teach-btn');
  btn.disabled = true;
  btn.textContent = 'Training RAG...';

  try {
    const res = await fetch('/api/teach', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email_id: currentModalEmailId, corrected_label: correctedLabel }),
    });

    if (res.ok) {
      alert(`✓ Model Trained! Golden RAG vector saved for "${correctedLabel}".`);
      closeModal();
      loadEmails();
      loadSystemStats();
    } else {
      alert('Failed to train model.');
    }
  } catch (err) {
    console.error('Teach model error:', err);
  } finally {
    btn.disabled = false;
    btn.textContent = 'Train Model';
  }
}

function closeModal() {
  document.getElementById('email-modal').classList.add('hidden');
}

function escapeHtml(str) {
  return (str || '')
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#039;");
}
