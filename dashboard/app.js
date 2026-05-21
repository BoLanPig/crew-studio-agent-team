const $ = (selector) => document.querySelector(selector);

if ("scrollRestoration" in history) history.scrollRestoration = "manual";

let appData = null;
let activeAgentId = "crew-lead";
let activeConversationId = "";
let activeIdeaIndex = 0;
let activeRunId = "";
let csrfToken = "";
let outputEntries = [];
let runPlaybackTimer = 0;
let chatStatusTimer = 0;
let currentConversationMessages = [];
let livePlaybackEvents = [];
let pendingDeleteConversationId = "";
let deleteConversationConfirmTimer = 0;
let pendingAttachments = [];
let chatStatusHideTimer = 0;

const toast = (message) => {
  const node = $("#toast");
  node.textContent = message;
  node.classList.add("show");
  window.setTimeout(() => node.classList.remove("show"), 1800);
};

const interactiveSelector = [
  "button",
  "a",
  "summary",
  "textarea",
  ".conversation-row",
  ".agent-card",
  ".activity-card",
].join(",");

const initCursorAura = () => {
  const ring = $("#cursorRing");
  const dot = $("#cursorDot");
  const supportsFinePointer = window.matchMedia("(pointer: fine)").matches;
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (!ring || !dot || !supportsFinePointer || reduceMotion) return;

  const moveCursor = (event) => {
    const point = `translate3d(${event.clientX}px, ${event.clientY}px, 0) translate(-50%, -50%)`;
    ring.style.transform = point;
    dot.style.transform = point;
    document.body.classList.add("cursor-ready");
    document.body.classList.toggle("cursor-hover", Boolean(event.target.closest(interactiveSelector)));
  };

  window.addEventListener("pointermove", moveCursor, { passive: true });
  window.addEventListener("pointerdown", () => document.body.classList.add("cursor-down"), { passive: true });
  window.addEventListener("pointerup", () => document.body.classList.remove("cursor-down"), { passive: true });
  window.addEventListener("pointerleave", () => document.body.classList.remove("cursor-ready"), { passive: true });
};

const initButtonRipples = () => {
  document.addEventListener("pointerdown", (event) => {
    const button = event.target.closest("button");
    if (!button || button.disabled) return;
    const rect = button.getBoundingClientRect();
    const ripple = document.createElement("span");
    ripple.className = "button-ripple";
    ripple.style.left = `${event.clientX - rect.left}px`;
    ripple.style.top = `${event.clientY - rect.top}px`;
    button.append(ripple);
    window.setTimeout(() => ripple.remove(), 560);
  });
};

const initTooltips = () => {
  const tooltip = document.createElement("div");
  tooltip.className = "ui-tooltip";
  tooltip.setAttribute("role", "tooltip");
  document.body.append(tooltip);

  const show = (target) => {
    const text = target?.dataset?.tooltip || target?.getAttribute?.("aria-label") || "";
    if (!text) return;
    const rect = target.getBoundingClientRect();
    tooltip.textContent = text;
    tooltip.style.left = `${rect.left + rect.width / 2}px`;
    tooltip.style.top = `${Math.max(10, rect.top - 34)}px`;
    tooltip.classList.add("show");
  };
  const hide = () => tooltip.classList.remove("show");

  document.addEventListener("pointerover", (event) => show(event.target.closest("[data-tooltip]")));
  document.addEventListener("pointerout", (event) => {
    if (!event.relatedTarget || !event.target.closest("[data-tooltip]")?.contains(event.relatedTarget)) hide();
  });
  document.addEventListener("focusin", (event) => show(event.target.closest("[data-tooltip]")));
  document.addEventListener("focusout", hide);
};

const initNavigationSpy = () => {
  const links = [...document.querySelectorAll(".nav a")];
  const sections = links
    .map((link) => document.querySelector(link.getAttribute("href")))
    .filter(Boolean);
  if (!links.length || !sections.length || !("IntersectionObserver" in window)) return;

  const setActive = (id) => {
    links.forEach((link) => link.classList.toggle("active", link.getAttribute("href") === `#${id}`));
  };

  const observer = new IntersectionObserver(
    (entries) => {
      const visible = entries
        .filter((entry) => entry.isIntersecting)
        .sort((a, b) => b.intersectionRatio - a.intersectionRatio)[0];
      if (visible?.target?.id) setActive(visible.target.id);
    },
    { rootMargin: "-22% 0px -62% 0px", threshold: [0.05, 0.2, 0.4] },
  );
  sections.forEach((section) => observer.observe(section));
};

const initScrollState = () => {
  const update = () => document.body.classList.toggle("is-scrolled", window.scrollY > 72);
  update();
  window.addEventListener("scroll", update, { passive: true });
};

const initInteractionEffects = () => {
  initCursorAura();
  initButtonRipples();
  initTooltips();
  initNavigationSpy();
  initScrollState();
};

const resetDeleteConfirmation = () => {
  pendingDeleteConversationId = "";
  if (deleteConversationConfirmTimer) {
    window.clearTimeout(deleteConversationConfirmTimer);
    deleteConversationConfirmTimer = 0;
  }
  const deleteButton = $("#deleteConversationButton");
  if (deleteButton) deleteButton.textContent = "删除";
};

const setText = (selector, value) => {
  const node = $(selector);
  if (node) node.textContent = value || "Unavailable";
};

const escapeHtml = (value) =>
  String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");

const markdownLite = (text) => {
  const lines = String(text || "").split("\n");
  let inList = false;
  const rendered = [];
  lines.forEach((line) => {
    const trimmed = line.trim();
    if (trimmed.startsWith("- ")) {
      if (!inList) rendered.push("<ul>");
      inList = true;
      rendered.push(`<li>${escapeHtml(trimmed.slice(2))}</li>`);
      return;
    }
    if (inList) {
      rendered.push("</ul>");
      inList = false;
    }
    if (trimmed.startsWith("# ")) rendered.push(`<h3>${escapeHtml(trimmed.slice(2))}</h3>`);
    else if (trimmed.startsWith("## ")) rendered.push(`<h4>${escapeHtml(trimmed.slice(3))}</h4>`);
    else if (trimmed.startsWith("```")) rendered.push("");
    else if (!trimmed) rendered.push("<br />");
    else rendered.push(`<p>${escapeHtml(line)}</p>`);
  });
  if (inList) rendered.push("</ul>");
  return rendered.join("");
};

const copyText = async (text, label = "已复制") => {
  const value = String(text || "");
  if (!value.trim()) {
    toast("暂无可复制内容");
    return false;
  }
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(value);
      toast(label);
      return true;
    }
  } catch (error) {
    // Browser permission sandboxes can block navigator.clipboard on localhost.
  }
  const textarea = document.createElement("textarea");
  const selection = document.getSelection();
  const previousRange = selection?.rangeCount ? selection.getRangeAt(0) : null;
  textarea.value = value;
  textarea.setAttribute("readonly", "");
  textarea.style.position = "fixed";
  textarea.style.top = "-9999px";
  textarea.style.opacity = "0";
  document.body.append(textarea);
  textarea.focus();
  textarea.select();
  try {
    const copied = document.execCommand("copy");
    textarea.remove();
    if (previousRange && selection) {
      selection.removeAllRanges();
      selection.addRange(previousRange);
    }
    if (!copied) throw new Error("copy command rejected");
    toast(label);
    return true;
  } catch (error) {
    textarea.remove();
    toast("复制失败");
    return false;
  }
};

const copyButton = (text, label, title = "复制") => {
  const button = textElement("button", title);
  button.type = "button";
  button.className = "copy-action";
  button.title = label;
  button.dataset.icon = "⧉";
  button.dataset.tooltip = label;
  button.setAttribute("aria-label", label);
  button.addEventListener("click", async (event) => {
    event.stopPropagation();
    const copied = await copyText(typeof text === "function" ? text() : text, label);
    if (!copied) return;
    const original = button.textContent;
    button.textContent = "已复制";
    window.setTimeout(() => {
      button.textContent = original;
    }, 1100);
  });
  return button;
};

const agentById = (id) => appData.agents.find((agent) => agent.id === id) || appData.agents[0];
const departmentById = (id) => appData.departments.find((department) => department.id === id);

const statusContract = () =>
  appData?.contract?.statusCatalog || {
    labels: {},
    classes: {},
  };

const statusLabel = (state) => statusContract().labels?.[state] || state || "等待任务";

const statusClass = (state) => {
  const classes = statusContract().classes || {};
  const normalized = state || "waiting";
  const match = Object.entries(classes).find(([, states]) => states.includes(normalized));
  return match?.[0] || "waiting";
};

const statusSequence = () =>
  appData?.contract?.taskStatusSequence || [
    "waiting",
    "thinking",
    "assigning",
    "agent_working",
    "tool_calling",
    "streaming",
    "synthesizing",
    "reviewing",
    "saving",
    "completed",
  ];

const phaseCatalog = () => appData?.executionPhases || appData?.contract?.executionPhases || [];

const statusPhaseId = (state) => {
  if (state === "working") return "agent_working";
  if (state === "queued") return "waiting";
  if (state === "waiting_input") return "blocked";
  return state || "waiting";
};

const phaseDescription = (state) =>
  phaseCatalog().find((phase) => phase.id === state)?.description || "";

const eventAgentId = (event) => {
  if (event?.agentId) return event.agentId;
  const agent = appData?.agents?.find((item) => item.name === event?.agent);
  return agent?.id || "";
};

const activityFromEvents = (events = []) => {
  const latestByAgent = new Map();
  events.forEach((event) => {
    const agentId = eventAgentId(event);
    if (!agentId) return;
    latestByAgent.set(agentId, event);
  });
  return appData.agents.map((agent) => {
    const latest = latestByAgent.get(agent.id);
    return {
      agentId: agent.id,
      agentName: agent.name,
      department: agent.department,
      avatar: agent.avatar,
      model: agent.model,
      state: latest?.state || "waiting",
      label: latest?.label || statusLabel(latest?.state || "waiting"),
      task: latest?.task || "等待分配",
      detail: latest?.message || agent.intro,
      tool: latest?.tool || "",
      progress: latest?.progress || 0,
      time: latest?.time || "",
      runId: activeRunId,
      runName: events.length ? $("#currentRunTitle")?.textContent || "" : "",
    };
  });
};

const setRunPlayback = (events = []) => {
  if (runPlaybackTimer) {
    window.clearInterval(runPlaybackTimer);
    runPlaybackTimer = 0;
  }
  if (events.length <= 1) return;
  let index = 0;
  updateRunStatus(
    { name: "协作运行中", status: "running", progress: Math.max(12, Math.round((1 / events.length) * 100)) },
    [events[index]],
  );
  runPlaybackTimer = window.setInterval(() => {
    index += 1;
    const progress = Math.round(((index + 1) / events.length) * 100);
    updateRunStatus(
      { name: "协作运行中", status: index === events.length - 1 ? "completed" : "running", progress },
      events.slice(0, index + 1),
    );
    livePlaybackEvents = events.slice(0, index + 1);
    renderAgentActivity(livePlaybackEvents);
    if (index >= events.length - 1) {
      window.clearInterval(runPlaybackTimer);
      runPlaybackTimer = 0;
    }
  }, 460);
};

const textElement = (tagName, text, className = "") => {
  const node = document.createElement(tagName);
  if (className) node.className = className;
  node.textContent = text == null ? "" : String(text);
  return node;
};

const avatarElement = (agent, department, className = "avatar") => {
  const avatar = textElement("span", agent.avatar, className);
  avatar.style.background = department.accent;
  return avatar;
};

const metricElement = (label, value, detail) => {
  const item = document.createElement("div");
  item.append(textElement("span", label), textElement("strong", value), textElement("small", detail));
  return item;
};

const renderStatusSequence = (state = "waiting") => {
  const sequence = $("#statusSequence");
  if (!sequence) return;
  sequence.replaceChildren();
  const activeState = statusPhaseId(state);
  const activeIndex = statusSequence().indexOf(activeState);
  statusSequence().forEach((item, index) => {
    const chip = textElement("span", statusLabel(item));
    chip.title = phaseDescription(item);
    const reached = activeIndex >= 0 && index <= activeIndex;
    chip.className = `${reached || state === "completed" ? "reached" : ""} ${
      item === activeState ? "current" : ""
    }`.trim();
    sequence.append(chip);
  });
};

const renderPhaseBoard = (state = "waiting") => {
  const board = $("#phaseBoard");
  if (!board) return;
  board.replaceChildren();
  const activeState = statusPhaseId(state);
  const activeIndex = statusSequence().indexOf(activeState);
  phaseCatalog().forEach((phase, index) => {
    const item = document.createElement("article");
    const reached = activeIndex >= 0 && index <= activeIndex;
    item.className = `phase-card ${reached || activeState === "completed" ? "active" : ""} ${phase.id === activeState ? "current" : ""}`;
    item.append(
      textElement("span", `${String(index + 1).padStart(2, "0")}`),
      textElement("strong", phase.label || statusLabel(phase.id)),
      textElement("p", phase.description || ""),
    );
    board.append(item);
  });
};

const appendOutput = (title, payload) => {
  const now = new Date().toLocaleTimeString();
  const body = typeof payload === "string" ? payload : JSON.stringify(payload, null, 2);
  outputEntries.unshift({ title, body, time: now });
  outputEntries = outputEntries.slice(0, 20);
  $("#output").textContent = outputEntries
    .map((entry) => `[${entry.time}] ${entry.title}\n${entry.body}`)
    .join("\n\n");
  renderOutputLog();
};

const renderOutputLog = () => {
  const log = $("#outputLog");
  if (!log) return;
  log.replaceChildren();
  outputEntries.forEach((entry) => {
    const card = document.createElement("article");
    card.className = "output-card";
    const head = document.createElement("div");
    const copy = copyButton(entry.body, "日志已复制");
    head.append(textElement("strong", entry.title), textElement("span", entry.time), copy);
    card.append(head, textElement("pre", entry.body));
    log.append(card);
  });
};

const postJson = async (path, body) =>
  fetch(path, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-Crew-Studio-Token": csrfToken,
    },
    body: JSON.stringify(body),
  });

const deleteJson = async (path) =>
  fetch(path, {
    method: "DELETE",
    headers: {
      "X-Crew-Studio-Token": csrfToken,
    },
  });

const formatBytes = (value) => {
  const bytes = Number(value) || 0;
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
};

const attachmentLabel = (attachment) =>
  `${attachment.originalName || "upload.bin"} · ${formatBytes(attachment.size)}`;

const renderAttachmentList = (container, attachments = [], { removable = false } = {}) => {
  if (!container) return;
  container.replaceChildren();
  attachments.forEach((attachment) => {
    const item = document.createElement("span");
    item.className = "attachment-chip";
    item.title = attachment.path || attachment.originalName || "";
    item.append(textElement("strong", attachment.originalName || "upload.bin"), textElement("small", formatBytes(attachment.size)));
    if (removable) {
      const remove = textElement("button", "×");
      remove.type = "button";
      remove.dataset.tooltip = "移除附件";
      remove.addEventListener("click", () => {
        pendingAttachments = pendingAttachments.filter((item) => item.id !== attachment.id);
        renderPendingAttachments();
      });
      item.append(remove);
    }
    container.append(item);
  });
};

const renderPendingAttachments = () => {
  const container = $("#pendingAttachments");
  renderAttachmentList(container, pendingAttachments, { removable: true });
  if (container) container.classList.toggle("empty", !pendingAttachments.length);
};

const clearPendingAttachments = () => {
  pendingAttachments = [];
  renderPendingAttachments();
};

const uploadFiles = async (files, conversationId = activeConversationId) => {
  const selected = [...files];
  if (!selected.length) return;
  const conversationIdAtUploadStart = conversationId;
  const form = new FormData();
  selected.forEach((file) => form.append("files", file, file.name));
  if (conversationIdAtUploadStart) form.append("conversationId", conversationIdAtUploadStart);
  const button = $("#attachFileButton");
  if (button) {
    button.disabled = true;
    button.textContent = "上传中";
  }
  try {
    const response = await fetch("/api/uploads", {
      method: "POST",
      headers: {
        "X-Crew-Studio-Token": csrfToken,
      },
      body: form,
    });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const payload = await response.json();
    const uploadedAttachments = payload.attachments || [];
    if (conversationIdAtUploadStart !== activeConversationId) {
      appendOutput("附件上传已完成但当前对话已切换", {
        conversationId: conversationIdAtUploadStart || "(new conversation)",
        attachmentIds: uploadedAttachments.map((item) => item.id),
      });
      toast("上传完成，但当前对话已切换");
      return;
    }
    pendingAttachments = [...pendingAttachments, ...uploadedAttachments];
    renderPendingAttachments();
    toast(`已上传 ${uploadedAttachments.length} 个文件`);
  } catch (error) {
    appendOutput("附件上传失败", error.message);
    toast("附件上传失败");
  } finally {
    if (button) {
      button.disabled = false;
      button.textContent = "上传文件";
    }
    const input = $("#chatFileInput");
    if (input) input.value = "";
  }
};

const appendChatMessage = (role, text, agentName = "Crew Studio", meta = {}) => {
  const container = $("#chatMessages");
  const bubble = document.createElement("div");
  bubble.className = `chat-message ${role}`;

  const header = document.createElement("div");
  header.className = "message-header";
  const title = textElement("strong", role === "user" ? "你" : agentName);
  const detail = textElement(
    "span",
    [meta.provider, meta.model, meta.source].filter(Boolean).join(" · ") || meta.createdAt || "",
  );
  const copy = copyButton(text, "消息已复制");
  header.append(title, detail, copy);

  const body = document.createElement("div");
  body.className = "message-body";
  if (role === "assistant") body.innerHTML = markdownLite(text);
  else body.textContent = text;
  bubble.append(header, body);

  if (meta.attachments?.length) {
    const attachments = document.createElement("div");
    attachments.className = "attachment-list";
    renderAttachmentList(attachments, meta.attachments);
    bubble.append(attachments);
  }

  if (meta.suggestedCommand) {
    const command = document.createElement("div");
    command.className = "copy-command";
    command.append(
      textElement("code", meta.suggestedCommand),
      copyButton(meta.suggestedCommand, "命令已复制"),
    );
    bubble.append(command);
  }

  container.querySelector(".empty-state")?.remove();
  container.append(bubble);
  container.scrollTop = container.scrollHeight;
};

const renderEmptyChat = () => {
  $("#chatMessages").replaceChildren(
    textElement("div", "新对话已创建。输入目标后，当前 agent 会开始思考、分配上下文并返回可复制的结构化回复。", "empty-state"),
  );
};

const renderLocalHost = () => {
  setText("#localServiceHost", window.location.host || "127.0.0.1");
};

const renderDepartments = () => {
  const tree = $("#departmentTree");
  tree.replaceChildren();
  appData.departments.forEach((department) => {
    const agents = appData.agents.filter((agent) => agent.department === department.id);
    const block = document.createElement("details");
    block.open = ["product", "design", "engineering"].includes(department.id);
    const summary = document.createElement("summary");
    const marker = document.createElement("span");
    marker.style.background = department.accent;
    summary.append(marker, document.createTextNode(department.name), textElement("small", agents.length));
    const list = document.createElement("div");
    list.className = "department-agents";
    agents.forEach((agent) => {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = agent.name;
      button.addEventListener("click", () => selectAgent(agent.id));
      list.append(button);
    });
    block.append(summary, list);
    tree.append(block);
  });
};

const renderAgents = () => {
  const list = $("#agentList");
  list.replaceChildren();
  appData.agents.forEach((agent) => {
    const department = departmentById(agent.department);
    const card = document.createElement("button");
    card.type = "button";
    card.className = `agent-card ${agent.id === activeAgentId ? "active" : ""}`;
    const copy = document.createElement("span");
    copy.className = "agent-copy";
    copy.append(
      textElement("strong", agent.name),
      textElement("small", `${department.name} · ${agent.model}`),
      textElement("em", agent.intro),
    );
    card.append(avatarElement(agent, department), copy);
    card.addEventListener("click", () => selectAgent(agent.id));
    list.append(card);
  });
  setText("#agentCount", `${appData.agents.length} agents`);
};

const renderAgentActivity = (events = livePlaybackEvents) => {
  const grid = $("#agentActivityGrid");
  if (!grid) return;
  grid.replaceChildren();
  const activityItems = events.length ? activityFromEvents(events) : (appData.agentActivity || []);
  activityItems.slice(0, 8).forEach((activity) => {
    const agent = agentById(activity.agentId);
    const department = departmentById(agent.department);
    const card = document.createElement("button");
    card.type = "button";
    card.className = `activity-card ${statusClass(activity.state)}`;
    const progress = document.createElement("b");
    progress.className = "mini-progress";
    progress.append(document.createElement("i"));
    progress.querySelector("i").style.width = `${Math.max(0, Math.min(100, Number(activity.progress) || 0))}%`;
    const copy = document.createElement("span");
    copy.append(
      textElement("strong", activity.agentName),
      textElement("small", `${activity.label} · ${activity.task}`),
      textElement("em", activity.detail),
      activity.tool ? textElement("code", activity.tool) : textElement("code", "待调用工具"),
      progress,
    );
    card.append(avatarElement(agent, department, "avatar compact"), copy);
    card.addEventListener("click", () => {
      selectAgent(activity.agentId);
      if (activity.runId) selectRun(activity.runId);
    });
    grid.append(card);
  });
};

const renderActiveAgent = () => {
  const agent = agentById(activeAgentId);
  const department = departmentById(agent.department);
  const card = $("#activeAgentCard");
  const copy = document.createElement("div");
  copy.append(
    textElement("strong", agent.name),
    textElement("small", `${department.name} · ${agent.model}`),
    textElement("p", agent.intro),
  );
  card.replaceChildren(avatarElement(agent, department, "avatar large"), copy);
};

const selectAgent = (agentId) => {
  activeAgentId = agentId;
  renderAgents();
  renderActiveAgent();
  const agent = agentById(agentId);
  toast(`已切换到 ${agent.name}`);
};

const conversationSummary = (conversation) => ({
  id: conversation.id,
  title: conversation.title || "未命名对话",
  agentId: conversation.agentId || "crew-lead",
  createdAt: conversation.createdAt || "",
  updatedAt: conversation.updatedAt || "",
  messageCount: conversation.messageCount ?? conversation.messages?.length ?? 0,
});

const upsertConversation = (conversation) => {
  if (!conversation?.id) return;
  appData.conversations = appData.conversations || [];
  const summary = conversationSummary(conversation);
  const existing = appData.conversations.findIndex((item) => item.id === summary.id);
  if (existing >= 0) appData.conversations.splice(existing, 1, summary);
  else appData.conversations.unshift(summary);
  appData.conversations.sort((a, b) => String(b.updatedAt).localeCompare(String(a.updatedAt)));
};

const keepActiveConversationInList = (list) => {
  const active = list.querySelector(".conversation-row.active");
  if (!active || list.scrollHeight <= list.clientHeight) return;
  const activeTop = active.offsetTop;
  const activeBottom = activeTop + active.offsetHeight;
  const viewTop = list.scrollTop;
  const viewBottom = viewTop + list.clientHeight;
  if (activeTop < viewTop) list.scrollTop = activeTop;
  else if (activeBottom > viewBottom) list.scrollTop = activeBottom - list.clientHeight;
};

const conversationText = (conversationId = activeConversationId) => {
  const conversation = (appData.conversations || []).find((item) => item.id === conversationId);
  const messages =
    conversationId === activeConversationId
      ? currentConversationMessages
      : [];
  const header = [
    `Conversation: ${conversation?.title || conversationId || "当前对话"}`,
    `Agent: ${agentById(conversation?.agentId || activeAgentId).name}`,
    `Updated: ${conversation?.updatedAt || ""}`,
  ].join("\n");
  const body = messages
    .map((message) => {
      const speaker = message.role === "user" ? "你" : message.agentName || "Crew Studio";
      const meta = message.meta
        ? [message.meta.provider, message.meta.model, message.meta.source].filter(Boolean).join(" · ")
        : "";
      const attachments = message.meta?.attachments?.length
        ? `\n附件：\n${message.meta.attachments.map((item) => `- ${attachmentLabel(item)} ${item.path || ""}`).join("\n")}`
        : "";
      return `${speaker}${meta ? ` (${meta})` : ""}：\n${message.text}${attachments}`;
    })
    .join("\n\n");
  if (body) return `${header}\n\n${body}`;
  return `${header}\n\n该对话尚未加载消息。`;
};

const renderConversations = () => {
  const list = $("#conversationList");
  list.replaceChildren();
  const conversations = appData.conversations || [];
  if (!conversations.length) {
    list.replaceChildren(textElement("div", "暂无历史对话。点击“新对话”开始。", "empty-state compact"));
    setText("#conversationMeta", "0 个历史对话");
    return;
  }
  conversations.forEach((conversation) => {
    const agent = agentById(conversation.agentId);
    const row = document.createElement("article");
    row.className = `conversation-row ${conversation.id === activeConversationId ? "active" : ""}`;
    row.title = conversation.title || "未命名对话";
    const open = document.createElement("button");
    open.type = "button";
    open.className = "conversation-open";
    open.append(
      textElement("strong", conversation.title || "未命名对话"),
      textElement("span", `${agent.name} · ${conversation.messageCount || 0} 条消息`),
    );
    open.addEventListener("click", () => loadConversation(conversation.id));
    const actions = document.createElement("div");
    actions.className = "conversation-row-actions";
    const remove = textElement("button", "删除");
    remove.type = "button";
    remove.className = "danger-action";
    remove.dataset.icon = "×";
    remove.dataset.tooltip = "删除这条对话";
    remove.addEventListener("click", (event) => {
      event.stopPropagation();
      deleteConversation(conversation.id);
    });
    actions.append(remove);
    row.append(open, actions);
    list.append(row);
  });
  const active = conversations.find((conversation) => conversation.id === activeConversationId);
  setText(
    "#conversationMeta",
    active ? `${active.messageCount || 0} 条消息` : `${conversations.length} 个历史对话`,
  );
  keepActiveConversationInList(list);
};

const loadConversation = async (conversationId) => {
  activeConversationId = conversationId;
  pendingAttachments = [];
  renderPendingAttachments();
  renderConversations();
  try {
    const response = await fetch(`/api/conversations/${conversationId}`, { cache: "no-store" });
    const payload = await response.json();
    const conversation = payload.conversation;
    upsertConversation(conversation);
    renderConversations();
    activeAgentId = conversation.agentId || activeAgentId;
    renderAgents();
    renderActiveAgent();
    const container = $("#chatMessages");
    container.replaceChildren();
    const messages = payload.messages || conversation.messages || [];
    currentConversationMessages = messages;
    if (!messages.length) renderEmptyChat();
    messages.forEach((message) => {
      appendChatMessage(message.role, message.text, message.agentName, {
        ...(message.meta || {}),
        createdAt: message.createdAt,
      });
    });
    setText("#conversationMeta", `${conversation.messageCount || messages.length} 条消息`);
  } catch (error) {
    toast("对话读取失败");
  }
};

const createConversation = async () => {
  try {
    const agent = agentById(activeAgentId);
    const response = await postJson("/api/conversations", {
      title: `与${agent.name}的新对话`,
      agentId: activeAgentId,
    });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const payload = await response.json();
    upsertConversation(payload.conversation);
    activeConversationId = payload.conversation.id;
    currentConversationMessages = [];
    pendingAttachments = [];
    renderPendingAttachments();
    renderConversations();
    renderEmptyChat();
    toast("新对话已创建");
  } catch (error) {
    toast("新对话创建失败");
  }
};

const deleteConversation = async (conversationId = activeConversationId) => {
  if (typeof conversationId !== "string") conversationId = activeConversationId;
  if (!conversationId) return;
  const active = appData.conversations.find((conversation) => conversation.id === conversationId);
  const messageCount = active?.messageCount || 0;
  if (pendingDeleteConversationId !== conversationId) {
    pendingDeleteConversationId = conversationId;
    const deleteButton = $("#deleteConversationButton");
    if (deleteButton && conversationId === activeConversationId) deleteButton.textContent = "确认删除";
    toast(`再次点击删除「${active?.title || conversationId}」 (${messageCount} 条)`);
    if (deleteConversationConfirmTimer) window.clearTimeout(deleteConversationConfirmTimer);
    deleteConversationConfirmTimer = window.setTimeout(resetDeleteConfirmation, 2600);
    return;
  }
  resetDeleteConfirmation();
  try {
    const response = await deleteJson(`/api/conversations/${conversationId}`);
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const payload = await response.json();
    appData.conversations = payload.conversations || [];
    if (conversationId === activeConversationId) {
      activeConversationId = appData.conversations[0]?.id || "";
      currentConversationMessages = [];
    }
    renderConversations();
    if (activeConversationId) await loadConversation(activeConversationId);
    else renderEmptyChat();
    toast("历史对话已删除");
  } catch (error) {
    toast("删除失败");
  }
};

const renderIdeas = () => {
  const idea = appData.inspirations[activeIdeaIndex];
  setText("#ideaTitle", idea.title);
  setText("#ideaBody", idea.body);
  setText("#ideaProgress", `每日灵感推荐 (${idea.progress})`);
  const agent = agentById(idea.handoff);
  $("#delegateIdeaButton").textContent = `交给${agent.name}分析 ->`;
};

const renderCoverage = () => {
  const coverage = appData.coverage;
  setText("#coverageState", coverage.passes ? "PASS" : "BLOCKED");
  const grid = $("#coverageGrid");
  grid.replaceChildren();
  [
    ["总技能", coverage.total, coverage.requirements.totalSkills],
    ["Agency", coverage.agency, coverage.requirements.agencySkills],
    ["大工作流", coverage.large, coverage.requirements.largeSkills],
    ["MCP覆盖", coverage.mcp, 10],
  ].forEach(([label, value, target]) => {
    grid.append(metricElement(label, value, `target ${target}`));
  });

  const chips = $("#skillChips");
  chips.replaceChildren();
  appData.skills.forEach((skill) => {
    const chip = document.createElement("span");
    chip.className = skill.large ? "large" : skill.agency ? "agency" : "";
    chip.textContent = skill.name;
    chips.append(chip);
  });
};

const renderWorkflows = () => {
  const list = $("#workflowList");
  list.replaceChildren();
  appData.workflows.forEach((workflow) => {
    const item = document.createElement("article");
    item.className = "workflow-card";
    const head = document.createElement("div");
    head.append(textElement("strong", workflow.name), textElement("span", workflow.type));
    const stages = document.createElement("ol");
    workflow.stages.forEach((stage) => stages.append(textElement("li", stage)));
    item.append(head, stages);
    list.append(item);
  });
};

const renderActions = (actions) => {
  const grid = $("#actionGrid");
  grid.replaceChildren();
  actions.forEach((action) => {
    const card = document.createElement("article");
    card.className = `action-card ${action.id === "sync" ? "maintenance" : ""}`;
    const button = textElement("button", action.id === "sync" ? "维护执行" : "运行");
    button.type = "button";
    button.dataset.run = action.id;
    button.dataset.icon = action.id === "sync" ? "↻" : "▶";
    button.dataset.tooltip = action.title;
    button.addEventListener("click", () => runAction(action.id));
    card.append(
      textElement("strong", action.title),
      textElement("p", action.description),
      textElement("code", action.command),
      button,
    );
    grid.append(card);
  });
};

const updateRunStatus = (run, events = []) => {
  const latest = events.at(-1);
  const status = run?.currentStatus || (latest ? {
    state: latest.state || latest.type,
    label: latest.label || statusLabel(latest.state || latest.type),
    agent: latest.agent,
    task: latest.task,
    detail: latest.message,
    tool: latest.tool,
    progress: latest.progress,
    time: latest.time,
  } : null);
  const state = status?.state || run?.status || "waiting";
  const pill = $("#currentRunState");
  pill.className = `status-pill ${statusClass(state)}`;
  pill.textContent = status?.label || statusLabel(run?.status || state) || "等待任务";
  setText("#currentRunTitle", run?.name || "尚未选择运行");
  setText("#currentRunDetail", status?.detail || run?.goal || "启动协作运行后，这里会显示实时状态。");
  setText("#currentRunAgent", `Agent: ${status?.agent || "-"}`);
  setText("#currentRunTask", `Task: ${status?.task || "-"}`);
  setText("#currentRunTool", `Tool: ${status?.tool || "-"}`);
  setText("#currentRunTime", `Update: ${status?.time || "-"}`);
  setText("#currentRunProgress", `${status?.progress || run?.progress || 0}%`);
  renderStatusSequence(state);
  renderPhaseBoard(state);
};

const renderRuns = () => {
  const list = $("#runList");
  list.replaceChildren();
  appData.runs.forEach((run) => {
    const button = document.createElement("button");
    button.type = "button";
    button.className = `run-row ${run.id === activeRunId ? "active" : ""}`;
    button.dataset.tooltip = "查看运行详情";
    const copy = document.createElement("span");
    const state = run.currentStatus?.state || run.status;
    const status = textElement("span", run.currentStatus?.label || run.status, `status-pill ${statusClass(state)}`);
    const progress = document.createElement("i");
    progress.style.width = `${Math.max(0, Math.min(100, Number(run.progress) || 0))}%`;
    const bar = document.createElement("b");
    bar.className = "progress-bar";
    bar.append(progress);
    copy.append(
      textElement("strong", run.name),
      textElement("small", `${run.createdAt} · ${run.currentStatus?.agent || run.owner}`),
      bar,
    );
    button.append(copy, status, textElement("em", `${run.progress}%`));
    button.addEventListener("click", () => selectRun(run.id));
    list.append(button);
  });
  setText("#runCount", `${appData.runs.length} runs`);
};

const selectRun = async (runId) => {
  if (!runId) {
    renderEvents([]);
    renderArtifact(null);
    updateRunStatus(null, []);
    return;
  }
  activeRunId = runId;
  renderRuns();
  setText("#eventMeta", "读取事件中...");
  $("#eventTimeline").replaceChildren(textElement("div", "读取事件中...", "empty-state"));
  try {
    const response = await fetch(`/api/runs/${runId}`, { cache: "no-store" });
    const payload = await response.json();
    renderEvents(payload.events || []);
    renderArtifact(payload.artifacts?.[0]);
    updateRunStatus(payload.run, payload.events || []);
  } catch (error) {
    toast("运行详情读取失败");
  }
};

const renderEvents = (events) => {
  const timeline = $("#eventTimeline");
  timeline.replaceChildren();
  if (!events.length) {
    timeline.append(textElement("div", "暂无事件。启动一次协作运行后会显示 agent 状态切换。", "empty-state"));
    setText("#eventMeta", "0 events");
    return;
  }
  events.forEach((event) => {
    const item = document.createElement("div");
    item.className = `event-row ${statusClass(event.state || event.type)}`;
    const message = document.createElement("p");
    message.textContent = `${event.agent || "Crew Studio"}：${event.message || ""}`;
    const meta = textElement(
      "small",
      [event.label || statusLabel(event.state), event.tool, event.progress ? `${event.progress}%` : ""]
        .filter(Boolean)
        .join(" · "),
    );
    item.append(
      textElement("span", event.time || ""),
      textElement("strong", event.task || event.type || "event"),
      meta,
      message,
    );
    timeline.append(item);
  });
  setText("#eventMeta", `${events.length} events`);
};

const renderArtifact = (artifact) => {
  if (!artifact) {
    setText("#artifactMeta", "等待运行");
    $("#reportViewer").replaceChildren(
      textElement("p", "启动一次协作运行后，这里会显示结构化报告。"),
    );
    $("#copyReportButton").disabled = true;
    return;
  }
  setText("#artifactMeta", `${artifact.owner} · ${artifact.kind}`);
  $("#reportViewer").innerHTML = markdownLite(artifact.content);
  $("#copyReportButton").disabled = false;
  $("#copyReportButton").dataset.copy = artifact.content || "";
};

const renderOptimization = (status) => {
  const optimization = status.optimization || status.crewai?.optimization || {};
  setText("#optimizationSummary", optimization.summary || "本地 CrewAI 优化信息不可用");
  const scorecard = $("#optimizationScorecard");
  if (scorecard) {
    scorecard.replaceChildren();
    (optimization.scorecard || []).forEach((item) => {
      const card = document.createElement("article");
      const meter = document.createElement("b");
      meter.className = "score-meter";
      meter.append(document.createElement("i"));
      meter.querySelector("i").style.width = `${Math.max(0, Math.min(100, Number(item.score) || 0))}%`;
      card.append(
        textElement("span", item.label || item.id),
        textElement("strong", `${item.score || 0}`),
        meter,
        textElement("small", item.detail || ""),
      );
      scorecard.append(card);
    });
  }
  const lanes = $("#optimizationLanes");
  if (lanes) {
    lanes.replaceChildren();
    (optimization.lanes || []).forEach((lane) => {
      const item = document.createElement("article");
      item.className = `optimization-lane ${lane.status || "ready"}`;
      item.append(
        textElement("strong", lane.title || lane.id),
        textElement("span", lane.status || "ready"),
        textElement("p", lane.action || ""),
        textElement("small", lane.impact || ""),
      );
      lanes.append(item);
    });
  }

  const commandList = $("#commandList");
  if (commandList) {
    commandList.replaceChildren();
    (status.quickCommands || optimization.recommendedCommands || []).forEach((command) => {
      const row = document.createElement("button");
      row.type = "button";
      row.className = "command-row";
      row.append(textElement("code", command), textElement("span", "复制"));
      row.addEventListener("click", () => copyText(command, "命令已复制"));
      commandList.append(row);
    });
  }
};

const renderModels = () => {
  const models = $("#modelOptions");
  models.replaceChildren();
  appData.models.forEach((model) => {
    const item = document.createElement("div");
    item.className = "model-card";
    item.append(textElement("strong", model.name), textElement("span", model.note));
    models.append(item);
  });
  Object.values(appData.localExecution?.providers || {}).forEach((provider) => {
    const item = document.createElement("div");
    item.className = `model-card ${provider.available ? "ready" : "missing"}`;
    item.append(
      textElement("strong", provider.name),
      textElement("span", provider.available ? provider.source : `${provider.command} not found`),
    );
    models.append(item);
  });
};

const renderStatus = (status) => {
  setText("#workspacePath", status.root);
  setText(
    "#modelConfig",
    `${status.modelConfig.providerName} · ${status.modelConfig.model} · ${
      status.modelConfig.apiKeyConfigured ? "key ready" : "local fallback"
    }`,
  );
  const grid = $("#statusGrid");
  grid.replaceChildren();
  [
    ["CrewAI", status.crewai?.version || status.checks.crewai?.output || "Unavailable", "internal fast path"],
    ["Python", status.checks.python?.output || "Unavailable", "running process"],
    ["Local exec", status.localExecution?.enabled ? "Enabled" : "Disabled", status.localExecution?.permissionMode || "local"],
    ["CLI route", "Claude/Gemini/OpenClaw/Codex", "code/design/auto/default"],
    ["Capabilities", status.crewai?.capabilities?.length || 0, "planning/memory/events"],
    ["Packages", String(status.packages.length), "workspace libs"],
  ].forEach(([label, value, detail]) => {
    grid.append(metricElement(label, String(value).split("\n")[0] || "OK", detail));
  });
  renderOptimization(status);
  renderActions(status.actions || []);
  appendOutput("Workspace status", {
    root: status.root,
    coverage: status.coverage,
    crewai: status.crewai,
    diagnosticsPath: status.diagnosticsPath,
  });
};

const stopChatStatusPlayback = () => {
  if (!chatStatusTimer) return;
  window.clearInterval(chatStatusTimer);
  chatStatusTimer = 0;
};

const setChatStatusVisible = (visible) => {
  const status = $("#chatExecutionStatus");
  if (!status) return;
  status.hidden = !visible;
  status.classList.toggle("hidden", !visible);
};

const updateChatExecutionStatus = (event, run = {}) => {
  const state = event?.state || run.status || "running";
  const pill = $("#chatExecutionState");
  if (pill) {
    pill.className = `status-pill ${statusClass(state)}`;
    pill.textContent = event?.label || statusLabel(state);
  }
  setText("#chatExecutionTitle", event?.task || run.name || "Agent 正在执行");
  setText("#chatExecutionDetail", event?.message || run.goal || "正在处理当前对话任务。");
  setText("#chatExecutionAgent", `Agent: ${event?.agent || "-"}`);
  setText("#chatExecutionTask", `Task: ${event?.task || "-"}`);
  setChatStatusVisible(true);
};

const hideChatExecutionStatus = (delay = 0) => {
  if (chatStatusHideTimer) {
    window.clearTimeout(chatStatusHideTimer);
    chatStatusHideTimer = 0;
  }
  const hide = () => setChatStatusVisible(false);
  if (delay > 0) chatStatusHideTimer = window.setTimeout(hide, delay);
  else hide();
};

const chatLifecycleEvents = (agent, message, finalState = null) => {
  const time = new Date().toLocaleTimeString();
  const base = [
    {
      state: "thinking",
      label: "思考中",
      agent: agent.name,
      agentId: agent.id,
      task: "理解消息",
      message: `${agent.name} 正在理解「${message}」并选择回应路径。`,
      progress: 18,
      tool: "Agent 路由",
      time,
    },
    {
      state: "assigning",
      label: "分配任务",
      agent: "团队教练",
      agentId: "crew-lead",
      task: "分配上下文",
      message: `团队教练正在把上下文交给 ${agent.name}，并准备相关技能。`,
      progress: 34,
      tool: "Conversation state",
      time,
    },
    {
      state: "agent_working",
      label: "执行中",
      agent: agent.name,
      agentId: agent.id,
      task: "生成回复",
      message: `${agent.name} 正在进行被分配的回复任务。`,
      progress: 52,
      tool: "Agent 执行",
      time,
    },
    {
      state: "tool_calling",
      label: "调用 Agent",
      agent: agent.name,
      agentId: agent.id,
      task: "协作调用",
      message: `${agent.name} 正在检查推荐命令、专家 Agent 来源和可复制输出。`,
      progress: 68,
      tool: "专家协作",
      time,
    },
    {
      state: "streaming",
      label: "流式输出",
      agent: agent.name,
      agentId: agent.id,
      task: "输出回复",
      message: "Agent 回复正在进入对话区，稍后会清理噪声并归档。",
      progress: 82,
      tool: "Readable renderer",
      time,
    },
    {
      state: "synthesizing",
      label: "汇总中",
      agent: agent.name,
      agentId: agent.id,
      task: "清理回复",
      message: "正在清理无关符号、保存消息并准备复制入口。",
      progress: 92,
      tool: "Output cleaner",
      time,
    },
  ];
  return finalState ? [...base, { time, ...finalState }] : base;
};

const startChatStatusPlayback = (agent, message) => {
  stopChatStatusPlayback();
  hideChatExecutionStatus(0);
  const events = chatLifecycleEvents(agent, message);
  let index = 0;
  const paint = () => {
    const current = events[index];
    updateChatExecutionStatus(current, { name: `与${agent.name}对话`, goal: message, status: "running" });
    index = Math.min(index + 1, events.length - 1);
  };
  paint();
  chatStatusTimer = window.setInterval(paint, 680);
};

const sendChatMessage = async (message, attachments = []) => {
  const agent = agentById(activeAgentId);
  const sendButton = $("#sendChatButton");
  appendChatMessage("user", message, "你", { attachments });
  currentConversationMessages.push({ role: "user", text: message, agentName: "你", meta: { attachments } });
  clearPendingAttachments();
  sendButton.disabled = true;
  sendButton.textContent = "思考中";
  startChatStatusPlayback(agent, message);
  try {
    const response = await postJson("/api/chat", {
      message,
      agentId: activeAgentId,
      conversationId: activeConversationId,
      attachmentIds: attachments.map((item) => item.id),
    });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const result = await response.json();
    activeConversationId = result.conversation?.id || activeConversationId;
    if (result.conversation) {
      upsertConversation(result.conversation);
      renderConversations();
    }
    const replyText = result.reply || "没有返回内容。";
    const completed = result.ok !== false && Boolean(replyText.trim());
    appendChatMessage("assistant", replyText, agent.name, {
      source: result.source,
      provider: result.provider,
      model: result.model,
      route: result.route,
      suggestedCommand: result.suggestedCommand,
      error: result.error,
      delivery: result.delivery,
      attachments: result.attachments || [],
    });
    currentConversationMessages.push({
      role: "assistant",
      text: replyText,
      agentName: agent.name,
      meta: result,
    });
    appendOutput("Agent reply", {
      source: result.source,
      provider: result.provider,
      model: result.model,
      route: result.route,
      suggestedCommand: result.suggestedCommand,
      delivery: result.delivery,
      error: result.error,
      attachments: result.attachments || [],
    });
    stopChatStatusPlayback();
    const delivery = result.delivery || {};
    const verifiedDelivery = completed && delivery.verified === true;
    const finalEvent = {
      state: verifiedDelivery ? "completed" : completed ? "reviewing" : "failed",
      label: verifiedDelivery ? "已完成" : completed ? (delivery.label || "已回复，需验证") : "失败",
      agent: agent.name,
      agentId: agent.id,
      task: verifiedDelivery ? "交付归档" : "回复归档",
      message: verifiedDelivery
        ? "回复已清理、保存，并带有可验证交付证据。"
        : completed
          ? (delivery.message || "回复已保存到当前对话；工程完成仍需文件变化、测试或截图证据。")
        : "Agent 没有返回可用内容。",
      progress: 100,
      tool: "Conversation archive",
    };
    updateChatExecutionStatus(finalEvent, {
      name: `与${agent.name}对话`,
      goal: message,
      status: verifiedDelivery ? "completed" : completed ? "reviewing" : "failed",
    });
    hideChatExecutionStatus(900);
  } catch (error) {
    stopChatStatusPlayback();
    appendChatMessage("assistant", `对话失败：${error.message}`, agent.name);
    currentConversationMessages.push({ role: "assistant", text: `对话失败：${error.message}`, agentName: agent.name });
    const failedEvent = {
      state: "failed",
      label: "失败",
      agent: agent.name,
      agentId: agent.id,
      task: "回复失败",
      message: error.message,
      progress: 0,
      tool: "Agent 路由",
      time: new Date().toLocaleTimeString(),
    };
    updateChatExecutionStatus(failedEvent, { name: `与${agent.name}对话`, goal: message, status: "failed" });
    hideChatExecutionStatus(1400);
  } finally {
    sendButton.disabled = false;
    sendButton.textContent = "发送";
  }
};

const runAction = async (id) => {
  const button = document.querySelector(`[data-run="${id}"]`);
  if (button) {
    button.disabled = true;
    button.textContent = "运行中";
  }
  try {
    const response = await postJson("/api/run", { id });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const result = await response.json();
    appendOutput(result.ok ? "命令完成" : "命令失败", result);
    toast(result.ok ? "执行完成" : "执行失败");
  } catch (error) {
    appendOutput("执行异常", error.message);
    toast("执行异常");
  } finally {
    if (button) {
      button.disabled = false;
      button.textContent = id === "sync" ? "维护执行" : "运行";
    }
  }
};

const createRun = async (goal, agentId = activeAgentId, workflowId = "goal-to-plan", attachments = pendingAttachments) => {
  const startingAgent = agentById(agentId);
  updateRunStatus(
    { name: "新协作运行", goal, progress: 12, status: "running" },
    [{
      state: "thinking",
      label: "思考中",
      agent: startingAgent.name,
      agentId: startingAgent.id,
      task: "理解目标",
      message: "思考中：正在准备任务分配。",
      progress: 12,
      tool: "Crew Studio",
      time: new Date().toLocaleTimeString(),
    }],
  );
  try {
    const response = await postJson("/api/runs", {
      goal,
      agentId,
      workflowId,
      localExecution: true,
      attachmentIds: attachments.map((item) => item.id),
    });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const payload = await response.json();
    const completed = payload.ok !== false;
    appData.runs.unshift(payload.run);
    appData.artifacts.unshift(payload.artifact);
    appData.agentActivity = activityFromEvents(payload.events || []);
    activeRunId = payload.run.id;
    renderRuns();
    renderAgentActivity(payload.events || []);
    renderEvents(payload.events);
    renderArtifact(payload.artifact);
    playRunEvents(payload.run, payload.events);
    clearPendingAttachments();
    toast(completed ? "协作运行已完成" : "本地执行失败");
  } catch (error) {
    const failedEvent = {
      state: "failed",
      label: "失败",
      agent: "Crew Studio",
      task: "创建运行",
      message: error.message,
      progress: 0,
      tool: "Run API",
      time: new Date().toLocaleTimeString(),
    };
    updateRunStatus(
      { name: "协作运行失败", goal, progress: 0, status: "failed" },
      [failedEvent],
    );
    renderAgentActivity([failedEvent]);
    toast("运行创建失败");
  }
};

const playRunEvents = (run, events = []) => {
  if (!events.length) {
    updateRunStatus(run, []);
    return;
  }
  livePlaybackEvents = [];
  setRunPlayback(events);
  window.setTimeout(() => updateRunStatus(run, events), Math.max(events.length * 470, 600));
};

const copyConversation = () => {
  copyText(conversationText(), "对话已复制");
};

const refresh = async () => {
  $("#refreshButton").disabled = true;
  try {
    const appResponse = await fetch("/api/app", { cache: "no-store" });
    appData = await appResponse.json();
    csrfToken = appData.csrfToken || "";
    if (!appData.runs?.some((run) => run.id === activeRunId)) {
      activeRunId = appData.runs?.[0]?.id || "";
    }
    if (!appData.conversations?.some((conversation) => conversation.id === activeConversationId)) {
      activeConversationId = appData.conversations?.[0]?.id || "";
    }
    renderLocalHost();
    renderDepartments();
    renderAgents();
    renderAgentActivity();
    renderActiveAgent();
    renderConversations();
    renderIdeas();
    renderCoverage();
    renderWorkflows();
    renderRuns();
    renderModels();
    await selectRun(activeRunId);
    if (activeConversationId) await loadConversation(activeConversationId);
    else renderEmptyChat();
    const statusResponse = await fetch("/api/status", { cache: "no-store" });
    const status = await statusResponse.json();
    renderStatus(status);
  } catch (error) {
    appendOutput("刷新失败", error.message);
    toast("刷新失败");
  } finally {
    $("#refreshButton").disabled = false;
  }
};

$("#refreshButton").addEventListener("click", refresh);
$("#startRunButton").addEventListener("click", () => {
  createRun("复刻一个可运行、可验证、可交付的本地 CrewAI Agent Team 控制台。");
});
$("#newConversationButton").addEventListener("click", createConversation);
$("#deleteConversationButton").addEventListener("click", () => deleteConversation());
$("#copyOutputButton").addEventListener("click", () => copyText($("#output").textContent, "日志已复制"));
$("#copyReportButton").addEventListener("click", () => copyText($("#copyReportButton").dataset.copy || $("#reportViewer").textContent, "报告已复制"));
document.querySelector('[data-copy-surface="report"]').addEventListener("click", () => {
  copyText($("#copyReportButton").dataset.copy || $("#reportViewer").textContent, "报告已复制");
});
document.querySelector('[data-copy-surface="log"]').addEventListener("click", () => {
  copyText($("#output").textContent, "日志已复制");
});
document.querySelector('[data-copy-surface="conversation"]').addEventListener("click", copyConversation);
$("#prevIdeaButton").addEventListener("click", () => {
  activeIdeaIndex = (activeIdeaIndex - 1 + appData.inspirations.length) % appData.inspirations.length;
  renderIdeas();
});
$("#nextIdeaButton").addEventListener("click", () => {
  activeIdeaIndex = (activeIdeaIndex + 1) % appData.inspirations.length;
  renderIdeas();
});
$("#delegateIdeaButton").addEventListener("click", () => {
  const idea = appData.inspirations[activeIdeaIndex];
  selectAgent(idea.handoff);
  createRun(idea.title, idea.handoff, idea.id === "market-report" ? "trend-to-report" : "goal-to-plan");
});
$("#attachFileButton").addEventListener("click", () => $("#chatFileInput").click());
$("#chatFileInput").addEventListener("change", (event) => uploadFiles(event.target.files));
const initChatDragAndDrop = () => {
  const dropZone = $("#conversationDropZone");
  if (!dropZone) return;
  const hasFiles = (event) => Array.from(event.dataTransfer?.types || []).includes("Files");
  ["dragenter", "dragover"].forEach((eventName) => {
    dropZone.addEventListener(eventName, (event) => {
      if (!hasFiles(event)) return;
      event.preventDefault();
      dropZone.classList.add("drag-over");
    });
  });
  ["dragleave", "dragend"].forEach((eventName) => {
    dropZone.addEventListener(eventName, (event) => {
      if (eventName === "dragleave" && dropZone.contains(event.relatedTarget)) return;
      dropZone.classList.remove("drag-over");
    });
  });
  dropZone.addEventListener("drop", (event) => {
    if (!hasFiles(event)) return;
    event.preventDefault();
    dropZone.classList.remove("drag-over");
    uploadFiles(event.dataTransfer.files);
  });
};
$("#chatForm").addEventListener("submit", (event) => {
  event.preventDefault();
  const input = $("#chatInput");
  const attachments = [...pendingAttachments];
  let message = input.value.trim();
  if (!message && !attachments.length) {
    toast("先输入目标或上传文件");
    return;
  }
  if (!message) message = "请根据上传的文件继续处理。";
  input.value = "";
  sendChatMessage(message, attachments);
});
$("#chatInput").addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    $("#chatForm").requestSubmit();
  }
});

initInteractionEffects();
initChatDragAndDrop();
refresh();
;
