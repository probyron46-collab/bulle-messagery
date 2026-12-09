(() => {
  const STORAGE_KEY = "bulle_auth_token";
  const AVATAR_COLORS = [
    "#6366F1", "#10B981", "#F59E0B", "#EC4899",
    "#3B82F6", "#8B5CF6", "#14B8A6", "#EF4444"
  ];

  const state = {
    token: localStorage.getItem(STORAGE_KEY) || null,
    me: null,
    users: [],
    generalLastMessage: null,
    totalUsers: 0,
    activeTab: "chats", // chats | members | profile
    activeChat: null,   // null | { type: "general" } | { type: "dm", userId: number }
    messages: [],
    searchQuery: "",
    ws: null,
    heartbeatTimer: null,
    reconnectTimer: null,
    reconnectDelay: 1000,
    typingUsers: new Map(), // key -> timeoutId
    typingSent: false,
    typingStopTimer: null,
    deferredInstallPrompt: null,
    selectedColor: "#6366F1"
  };

  // DOM helpers
  const $ = (id) => document.getElementById(id);
  const authScreen = $("auth-screen");
  const appShell = $("app-shell");
  const tabLogin = $("tab-login");
  const tabRegister = $("tab-register");
  const loginForm = $("login-form");
  const registerForm = $("register-form");
  const loginError = $("login-error");
  const registerError = $("register-error");

  const topTitle = $("top-title");
  const connStatus = $("connection-status");
  const searchWrap = $("search-wrap");
  const searchInput = $("search-input");

  const viewChats = $("view-chats");
  const viewMembers = $("view-members");
  const viewProfile = $("view-profile");
  const chatListEl = $("chat-list");
  const membersListEl = $("members-list");
  const membersCountEl = $("members-count");
  const onlineCountLabel = $("online-count-label");
  const navUnreadBadge = $("nav-unread-badge");

  const chatEmpty = $("chat-empty");
  const chatActive = $("chat-active");
  const chatHeaderAvatar = $("chat-header-avatar");
  const chatHeaderTitle = $("chat-header-title");
  const chatHeaderSub = $("chat-header-sub");
  const messagesContainer = $("messages-container");
  const typingBar = $("typing-bar");
  const composerForm = $("composer-form");
  const messageInput = $("message-input");
  const btnBack = $("btn-back");

  const profileAvatar = $("profile-avatar");
  const profileNamePreview = $("profile-name-preview");
  const profileUsernamePreview = $("profile-username-preview");
  const profileDisplayInput = $("profile-display-input");
  const profileBioInput = $("profile-bio-input");
  const profileForm = $("profile-form");
  const profileStatus = $("profile-status");
  const colorPicker = $("color-picker");
  const btnLogout = $("btn-logout");
  const btnInstallTop = $("btn-install-top");
  const btnInstallProfile = $("btn-install-profile");
  const toastEl = $("toast");

  let toastTimer = null;

  // --- Utilities ---
  function initials(name) {
    const parts = (name || "?").trim().split(/\s+/);
    if (parts.length >= 2) return (parts[0][0] + parts[1][0]).toUpperCase();
    return (name || "?").slice(0, 2).toUpperCase();
  }

  function formatTime(iso) {
    if (!iso) return "";
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return "";
    return d.toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" });
  }

  function formatDateLabel(iso) {
    const d = new Date(iso);
    const today = new Date();
    const yest = new Date();
    yest.setDate(today.getDate() - 1);
    const sameDay = (a, b) =>
      a.getFullYear() === b.getFullYear() &&
      a.getMonth() === b.getMonth() &&
      a.getDate() === b.getDate();
    if (sameDay(d, today)) return "Aujourd'hui";
    if (sameDay(d, yest)) return "Hier";
    return d.toLocaleDateString("fr-FR", { day: "numeric", month: "long" });
  }

  function formatListTime(iso) {
    if (!iso) return "";
    const d = new Date(iso);
    const now = new Date();
    if (d.toDateString() === now.toDateString()) {
      return formatTime(iso);
    }
    return d.toLocaleDateString("fr-FR", { day: "2-digit", month: "2-digit" });
  }

  function showToast(text, onClick) {
    toastEl.textContent = text;
    toastEl.classList.remove("hidden");
    toastEl.onclick = () => {
      toastEl.classList.add("hidden");
      if (onClick) onClick();
    };
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => toastEl.classList.add("hidden"), 3800);
  }

  async function api(path, options = {}) {
    const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
    if (state.token) {
      headers.Authorization = `Bearer ${state.token}`;
    }
    const res = await fetch(path, { ...options, headers });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      if (res.status === 401 && state.token) {
        clearAuth();
      }
      throw new Error(data.detail || "Une erreur est survenue.");
    }
    return data;
  }

  function setConnectionBadge(status) {
    connStatus.className = `conn-pill ${status}`;
    if (status === "online") connStatus.textContent = "En ligne";
    else if (status === "offline") connStatus.textContent = "Hors ligne — reconnexion…";
    else connStatus.textContent = "Connexion…";
  }

  // --- Auth ---
  function switchAuthTab(mode) {
    loginError.classList.add("hidden");
    registerError.classList.add("hidden");
    if (mode === "login") {
      tabLogin.classList.add("active");
      tabRegister.classList.remove("active");
      loginForm.classList.remove("hidden");
      registerForm.classList.add("hidden");
    } else {
      tabRegister.classList.add("active");
      tabLogin.classList.remove("active");
      registerForm.classList.remove("hidden");
      loginForm.classList.add("hidden");
    }
  }

  tabLogin.addEventListener("click", () => switchAuthTab("login"));
  tabRegister.addEventListener("click", () => switchAuthTab("register"));

  loginForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    loginError.classList.add("hidden");
    try {
      const data = await api("/api/login", {
        method: "POST",
        body: JSON.stringify({
          username: $("login-username").value.trim(),
          password: $("login-password").value
        })
      });
      await enterApp(data.token, data.user);
    } catch (err) {
      loginError.textContent = err.message;
      loginError.classList.remove("hidden");
    }
  });

  registerForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    registerError.classList.add("hidden");
    try {
      const data = await api("/api/register", {
        method: "POST",
        body: JSON.stringify({
          display_name: $("reg-display").value.trim(),
          username: $("reg-username").value.trim(),
          password: $("reg-password").value
        })
      });
      await enterApp(data.token, data.user);
    } catch (err) {
      registerError.textContent = err.message;
      registerError.classList.remove("hidden");
    }
  });

  function clearAuth() {
    state.token = null;
    state.me = null;
    state.activeChat = null;
    state.messages = [];
    localStorage.removeItem(STORAGE_KEY);
    if (state.ws) {
      try { state.ws.close(); } catch (_) {}
      state.ws = null;
    }
    clearInterval(state.heartbeatTimer);
    clearTimeout(state.reconnectTimer);
    appShell.classList.add("hidden");
    appShell.classList.remove("mobile-chat-open");
    authScreen.classList.remove("hidden");
  }

  btnLogout.addEventListener("click", async () => {
    try {
      await api("/api/logout", { method: "POST" });
    } catch (_) {}
    clearAuth();
  });

  async function enterApp(token, user) {
    state.token = token;
    state.me = user;
    localStorage.setItem(STORAGE_KEY, token);
    authScreen.classList.add("hidden");
    appShell.classList.remove("hidden");
    renderProfile();
    await loadDirectory();
    connectWebSocket();
  }

  // --- Directory & Navigation ---
  async function loadDirectory() {
    const data = await api("/api/users");
    state.users = data.users || [];
    state.generalLastMessage = data.general ? data.general.last_message : null;
    state.totalUsers = data.total_users || (state.users.length + 1);
    renderLists();
    updateActiveChatHeader();
  }

  function findUser(userId) {
    return state.users.find((u) => u.id === userId) || null;
  }

  function setActiveTab(tab) {
    state.activeTab = tab;
    document.querySelectorAll(".nav-btn").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.tab === tab);
    });
    viewChats.classList.toggle("hidden", tab !== "chats");
    viewMembers.classList.toggle("hidden", tab !== "members");
    viewProfile.classList.toggle("hidden", tab !== "profile");
    searchWrap.classList.toggle("hidden", tab === "profile");
    topTitle.textContent =
      tab === "chats" ? "Discussions" : tab === "members" ? "Tous les membres" : "Mon profil";
  }

  document.querySelectorAll(".nav-btn").forEach((btn) => {
    btn.addEventListener("click", () => setActiveTab(btn.dataset.tab));
  });

  searchInput.addEventListener("input", () => {
    state.searchQuery = searchInput.value.trim().toLowerCase();
    renderLists();
  });

  function renderLists() {
    const q = state.searchQuery;

    // Total unread badge
    const totalUnread = state.users.reduce((acc, u) => acc + (u.unread_count || 0), 0);
    navUnreadBadge.textContent = totalUnread > 99 ? "99+" : String(totalUnread);
    navUnreadBadge.classList.toggle("hidden", totalUnread === 0);

    // Online counters
    const onlineOthers = state.users.filter((u) => u.online).length;
    membersCountEl.textContent = `${state.totalUsers} membre${state.totalUsers > 1 ? "s" : ""} inscrit${state.totalUsers > 1 ? "s" : ""}`;
    onlineCountLabel.textContent = `${onlineOthers + 1} en ligne`;

    // --- Discussions Tab ---
    chatListEl.innerHTML = "";
    const showGeneral = !q || "salon général".includes(q) || "général".includes(q) || "tous".includes(q);
    if (showGeneral) {
      const genEl = document.createElement("button");
      genEl.type = "button";
      const isSelected = state.activeChat && state.activeChat.type === "general";
      genEl.className = `chat-item${isSelected ? " selected" : ""}`;
      const preview = state.generalLastMessage
        ? `${state.generalLastMessage.sender_display_name} : ${state.generalLastMessage.content}`
        : "Parlez avec toutes les personnes sur l'application";
      const time = state.generalLastMessage ? formatListTime(state.generalLastMessage.created_at) : "";
      genEl.innerHTML = `
        <div class="avatar-wrap">
          <div class="avatar general-avatar">#</div>
        </div>
        <div class="chat-item-body">
          <div class="chat-item-row">
            <span class="chat-item-name">Salon Général</span>
            <span class="chat-item-time">${escapeHtml(time)}</span>
          </div>
          <div class="chat-item-row">
            <span class="chat-item-preview">${escapeHtml(preview)}</span>
          </div>
        </div>
      `;
      genEl.addEventListener("click", () => openGeneralChat());
      chatListEl.appendChild(genEl);
    }

    const sortedChats = [...state.users]
      .filter((u) => {
        if (!q) return true;
        return (
          u.display_name.toLowerCase().includes(q) ||
          u.username.toLowerCase().includes(q)
        );
      })
      .sort((a, b) => {
        const ta = a.last_message ? a.last_message.created_at : "";
        const tb = b.last_message ? b.last_message.created_at : "";
        if (ta !== tb) return tb.localeCompare(ta);
        if (a.online !== b.online) return a.online ? -1 : 1;
        return a.display_name.localeCompare(b.display_name, "fr");
      });

    if (sortedChats.length === 0 && !showGeneral) {
      chatListEl.innerHTML = `<div class="empty-list">Aucune discussion trouvée.</div>`;
    } else if (sortedChats.length === 0) {
      const hint = document.createElement("div");
      hint.className = "empty-list";
      hint.textContent = "Aucun autre membre inscrit pour le moment. Partagez l'application pour inviter vos amis !";
      chatListEl.appendChild(hint);
    } else {
      for (const u of sortedChats) {
        const isSelected = state.activeChat && state.activeChat.type === "dm" && state.activeChat.userId === u.id;
        const preview = u.last_message
          ? (u.last_message.sender_id === state.me.id ? "Vous : " : "") + u.last_message.content
          : (u.bio || `@${u.username} — Appuyez pour discuter`);
        const time = u.last_message ? formatListTime(u.last_message.created_at) : "";
        chatListEl.appendChild(createUserRow(u, preview, time, isSelected, true));
      }
    }

    // --- Members Tab ---
    membersListEl.innerHTML = "";
    const filteredMembers = [...state.users]
      .filter((u) => !q || u.display_name.toLowerCase().includes(q) || u.username.toLowerCase().includes(q))
      .sort((a, b) => {
        if (a.online !== b.online) return a.online ? -1 : 1;
        return a.display_name.localeCompare(b.display_name, "fr");
      });

    if (filteredMembers.length === 0) {
      membersListEl.innerHTML = `<div class="empty-list">Aucun autre membre trouvé.</div>`;
    } else {
      for (const u of filteredMembers) {
        const sub = u.bio ? `${u.bio} · @${u.username}` : `@${u.username}`;
        const statusText = u.online ? "En ligne" : "Hors ligne";
        membersListEl.appendChild(createUserRow(u, sub, statusText, false, false));
      }
    }
  }

  function createUserRow(user, preview, rightText, isSelected, showUnread) {
    const el = document.createElement("button");
    el.type = "button";
    el.className = `chat-item${isSelected ? " selected" : ""}`;
    const badge = showUnread && user.unread_count > 0
      ? `<span class="unread-pill">${user.unread_count > 99 ? "99+" : user.unread_count}</span>`
      : "";
    el.innerHTML = `
      <div class="avatar-wrap">
        <div class="avatar" style="background:${escapeHtml(user.avatar_color)}">${escapeHtml(initials(user.display_name))}</div>
        <span class="status-dot${user.online ? " online" : ""}"></span>
      </div>
      <div class="chat-item-body">
        <div class="chat-item-row">
          <span class="chat-item-name">${escapeHtml(user.display_name)}</span>
          <span class="chat-item-time">${escapeHtml(rightText)}</span>
        </div>
        <div class="chat-item-row">
          <span class="chat-item-preview">${escapeHtml(preview)}</span>
          ${badge}
        </div>
      </div>
    `;
    el.addEventListener("click", () => openDmChat(user.id));
    return el;
  }

  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  // --- Open Chats ---
  async function openGeneralChat() {
    state.activeChat = { type: "general" };
    state.typingUsers.clear();
    renderTypingIndicator();
    chatEmpty.classList.add("hidden");
    chatActive.classList.remove("hidden");
    appShell.classList.add("mobile-chat-open");
    updateActiveChatHeader();
    renderLists();

    const data = await api("/api/messages/general");
    state.messages = data.messages || [];
    renderMessages(true);
    messageInput.focus();
  }

  async function openDmChat(userId) {
    state.activeChat = { type: "dm", userId };
    state.typingUsers.clear();
    renderTypingIndicator();
    chatEmpty.classList.add("hidden");
    chatActive.classList.remove("hidden");
    appShell.classList.add("mobile-chat-open");

    const user = findUser(userId);
    if (user) user.unread_count = 0;
    updateActiveChatHeader();
    renderLists();

    const data = await api(`/api/messages/dm/${userId}`);
    state.messages = data.messages || [];
    renderMessages(true);
    messageInput.focus();
  }

  btnBack.addEventListener("click", () => {
    appShell.classList.remove("mobile-chat-open");
    state.activeChat = null;
    renderLists();
  });

  function updateActiveChatHeader() {
    if (!state.activeChat) return;
    if (state.activeChat.type === "general") {
      chatHeaderAvatar.className = "avatar general-avatar";
      chatHeaderAvatar.style.background = "";
      chatHeaderAvatar.textContent = "#";
      chatHeaderTitle.textContent = "Salon Général";
      const onlineTotal = state.users.filter((u) => u.online).length + 1;
      chatHeaderSub.textContent = `${state.totalUsers} membres · ${onlineTotal} en ligne`;
      chatHeaderSub.className = "chat-sub online";
    } else {
      const u = findUser(state.activeChat.userId);
      if (!u) return;
      chatHeaderAvatar.className = "avatar";
      chatHeaderAvatar.style.background = u.avatar_color;
      chatHeaderAvatar.textContent = initials(u.display_name);
      chatHeaderTitle.textContent = u.display_name;
      if (u.online) {
        chatHeaderSub.textContent = "En ligne";
        chatHeaderSub.className = "chat-sub online";
      } else {
        chatHeaderSub.textContent = `@${u.username} · Hors ligne`;
        chatHeaderSub.className = "chat-sub";
      }
    }
  }

  function renderMessages(scrollToBottom) {
    messagesContainer.innerHTML = "";
    if (state.messages.length === 0) {
      messagesContainer.innerHTML = `<div class="empty-list">Aucun message ici pour l'instant. Envoyez le premier !</div>`;
      return;
    }

    let lastDate = "";
    for (const msg of state.messages) {
      const label = formatDateLabel(msg.created_at);
      if (label !== lastDate) {
        const div = document.createElement("div");
        div.className = "date-divider";
        div.textContent = label;
        messagesContainer.appendChild(div);
        lastDate = label;
      }
      messagesContainer.appendChild(createMessageNode(msg));
    }

    if (scrollToBottom) {
      messagesContainer.scrollTop = messagesContainer.scrollHeight;
    }
  }

  function createMessageNode(msg) {
    const isMe = msg.sender_id === state.me.id;
    const isGeneral = msg.recipient_id === null;
    const row = document.createElement("div");
    row.className = `msg-row ${isMe ? "me" : "other"}`;
    row.dataset.msgId = String(msg.id);

    const avatarHtml = !isMe && isGeneral
      ? `<div class="avatar avatar-sm" style="background:${escapeHtml(msg.sender.avatar_color)}">${escapeHtml(initials(msg.sender.display_name))}</div>`
      : "";

    const senderHtml = !isMe && isGeneral
      ? `<div class="msg-sender" style="color:${escapeHtml(msg.sender.avatar_color)}">${escapeHtml(msg.sender.display_name)}</div>`
      : "";

    const readHtml = isMe && !isGeneral
      ? `<span class="read-check${msg.read_at ? " read" : ""}">${msg.read_at ? "✓✓" : "✓"}</span>`
      : "";

    row.innerHTML = `
      ${avatarHtml}
      <div class="msg-bubble">
        ${senderHtml}
        <div class="msg-text">${escapeHtml(msg.content)}</div>
        <div class="msg-meta">
          <span>${escapeHtml(formatTime(msg.created_at))}</span>
          ${readHtml}
        </div>
      </div>
    `;
    return row;
  }

  function appendMessageToView(msg) {
    const emptyEl = messagesContainer.querySelector(".empty-list");
    if (emptyEl) emptyEl.remove();

    const lastMsg = state.messages[state.messages.length - 1];
    const newDate = formatDateLabel(msg.created_at);
    const prevDate = lastMsg ? formatDateLabel(lastMsg.created_at) : "";
    if (newDate !== prevDate) {
      const div = document.createElement("div");
      div.className = "date-divider";
      div.textContent = newDate;
      messagesContainer.appendChild(div);
    }
    state.messages.push(msg);
    messagesContainer.appendChild(createMessageNode(msg));
    messagesContainer.scrollTop = messagesContainer.scrollHeight;
  }

  // --- Sending & Typing ---
  function sendWs(payload) {
    if (state.ws && state.ws.readyState === WebSocket.OPEN) {
      state.ws.send(JSON.stringify(payload));
      return true;
    }
    return false;
  }

  composerForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!state.activeChat) return;
    const content = messageInput.value.trim();
    if (!content) return;

    const recipientId = state.activeChat.type === "dm" ? state.activeChat.userId : null;
    messageInput.value = "";
    autoResizeTextarea();
    stopTypingSignal();

    const sent = sendWs({
      type: "send_message",
      recipient_id: recipientId,
      content
    });

    if (!sent) {
      try {
        await api("/api/messages", {
          method: "POST",
          body: JSON.stringify({ recipient_id: recipientId, content })
        });
      } catch (err) {
        showToast(err.message);
      }
    }
  });

  function autoResizeTextarea() {
    messageInput.style.height = "auto";
    messageInput.style.height = Math.min(messageInput.scrollHeight, 120) + "px";
  }

  messageInput.addEventListener("input", () => {
    autoResizeTextarea();
    if (!state.activeChat) return;
    const recipientId = state.activeChat.type === "dm" ? state.activeChat.userId : null;
    if (!state.typingSent) {
      state.typingSent = true;
      sendWs({ type: "typing", recipient_id: recipientId, is_typing: true });
    }
    clearTimeout(state.typingStopTimer);
    state.typingStopTimer = setTimeout(stopTypingSignal, 2000);
  });

  messageInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey && window.innerWidth > 820) {
      e.preventDefault();
      composerForm.requestSubmit();
    }
  });

  function stopTypingSignal() {
    clearTimeout(state.typingStopTimer);
    if (state.typingSent && state.activeChat) {
      state.typingSent = false;
      const recipientId = state.activeChat.type === "dm" ? state.activeChat.userId : null;
      sendWs({ type: "typing", recipient_id: recipientId, is_typing: false });
    }
  }

  function renderTypingIndicator() {
    if (state.typingUsers.size === 0) {
      typingBar.classList.add("hidden");
      typingBar.textContent = "";
      return;
    }
    const names = Array.from(state.typingUsers.keys());
    typingBar.textContent = names.length === 1
      ? `${names[0]} est en train d'écrire…`
      : `${names.join(", ")} sont en train d'écrire…`;
    typingBar.classList.remove("hidden");
  }

  // --- WebSocket ---
  function connectWebSocket() {
    if (!state.token) return;
    setConnectionBadge("connecting");
    const proto = location.protocol === "https:" ? "wss:" : "ws:";
    const ws = new WebSocket(`${proto}//${location.host}/ws?token=${encodeURIComponent(state.token)}`);
    state.ws = ws;

    ws.onopen = () => {
      state.reconnectDelay = 1000;
      setConnectionBadge("online");
      clearInterval(state.heartbeatTimer);
      state.heartbeatTimer = setInterval(() => {
        sendWs({ type: "ping" });
      }, 25000);
    };

    ws.onmessage = (event) => {
      let data;
      try {
        data = JSON.parse(event.data);
      } catch (_) {
        return;
      }
      handleWsEvent(data);
    };

    ws.onclose = (event) => {
      clearInterval(state.heartbeatTimer);
      if (event.code === 4001) {
        clearAuth();
        return;
      }
      if (!state.token) return;
      setConnectionBadge("offline");
      clearTimeout(state.reconnectTimer);
      state.reconnectTimer = setTimeout(() => {
        state.reconnectDelay = Math.min(state.reconnectDelay * 1.6, 10000);
        connectWebSocket();
      }, state.reconnectDelay);
    };
  }

  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible" && state.token) {
      if (!state.ws || state.ws.readyState === WebSocket.CLOSED) {
        connectWebSocket();
      }
      loadDirectory().catch(() => {});
    }
  });

  function handleWsEvent(data) {
    if (data.type === "connected") {
      const onlineSet = new Set(data.online_user_ids || []);
      for (const u of state.users) {
        u.online = onlineSet.has(u.id);
      }
      renderLists();
      updateActiveChatHeader();
    } else if (data.type === "presence") {
      const u = findUser(data.user_id);
      if (u) {
        u.online = Boolean(data.online);
        if (data.last_seen) u.last_seen = data.last_seen;
        renderLists();
        updateActiveChatHeader();
      }
    } else if (data.type === "user_joined") {
      if (data.user && data.user.id !== state.me.id && !findUser(data.user.id)) {
        state.users.push(data.user);
        state.totalUsers += 1;
        renderLists();
        updateActiveChatHeader();
        showToast(`${data.user.display_name} vient de rejoindre Bulle !`, () => openDmChat(data.user.id));
      }
    } else if (data.type === "user_updated") {
      if (!data.user) return;
      if (data.user.id === state.me.id) {
        state.me = data.user;
        renderProfile();
      } else {
        const u = findUser(data.user.id);
        if (u) {
          Object.assign(u, data.user);
          renderLists();
          updateActiveChatHeader();
        }
      }
    } else if (data.type === "message") {
      handleIncomingMessage(data.message);
    } else if (data.type === "typing") {
      handleIncomingTyping(data);
    } else if (data.type === "messages_read") {
      const idSet = new Set(data.message_ids || []);
      for (const m of state.messages) {
        if (idSet.has(m.id)) {
          m.read_at = new Date().toISOString();
          const el = messagesContainer.querySelector(`[data-msg-id="${m.id}"] .read-check`);
          if (el) {
            el.textContent = "✓✓";
            el.classList.add("read");
          }
        }
      }
    }
  }

  function handleIncomingMessage(msg) {
    if (!msg) return;
    const isGeneral = msg.recipient_id === null;

    if (isGeneral) {
      state.generalLastMessage = {
        id: msg.id,
        sender_id: msg.sender_id,
        sender_display_name: msg.sender.display_name,
        content: msg.content,
        created_at: msg.created_at
      };
      const viewingGeneral = state.activeChat && state.activeChat.type === "general";
      if (viewingGeneral) {
        appendMessageToView(msg);
      } else if (msg.sender_id !== state.me.id) {
        showToast(`Salon Général · ${msg.sender.display_name} : ${msg.content}`, () => openGeneralChat());
      }
      renderLists();
      return;
    }

    // Direct message
    const otherId = msg.sender_id === state.me.id ? msg.recipient_id : msg.sender_id;
    const otherUser = findUser(otherId);
    if (otherUser) {
      otherUser.last_message = {
        id: msg.id,
        sender_id: msg.sender_id,
        content: msg.content,
        created_at: msg.created_at,
        read_at: msg.read_at
      };
    }

    const viewingThisDm =
      state.activeChat && state.activeChat.type === "dm" && state.activeChat.userId === otherId;

    if (viewingThisDm) {
      appendMessageToView(msg);
      if (msg.sender_id !== state.me.id) {
        sendWs({ type: "mark_read", sender_id: msg.sender_id });
      }
    } else if (msg.sender_id !== state.me.id) {
      if (otherUser) otherUser.unread_count = (otherUser.unread_count || 0) + 1;
      showToast(`${msg.sender.display_name} : ${msg.content}`, () => openDmChat(otherId));
    }
    renderLists();
  }

  function handleIncomingTyping(data) {
    if (!state.activeChat) return;
    const matchesGeneral = state.activeChat.type === "general" && data.recipient_id === null;
    const matchesDm =
      state.activeChat.type === "dm" &&
      data.recipient_id === state.me.id &&
      data.sender_id === state.activeChat.userId;

    if (!matchesGeneral && !matchesDm) return;

    const key = data.sender_display_name;
    clearTimeout(state.typingUsers.get(key));
    if (data.is_typing) {
      const tid = setTimeout(() => {
        state.typingUsers.delete(key);
        renderTypingIndicator();
      }, 3000);
      state.typingUsers.set(key, tid);
    } else {
      state.typingUsers.delete(key);
    }
    renderTypingIndicator();
  }

  // --- Profile ---
  function renderProfile() {
    if (!state.me) return;
    state.selectedColor = state.me.avatar_color;
    profileAvatar.style.background = state.me.avatar_color;
    profileAvatar.textContent = initials(state.me.display_name);
    profileNamePreview.textContent = state.me.display_name;
    profileUsernamePreview.textContent = `@${state.me.username}`;
    profileDisplayInput.value = state.me.display_name;
    profileBioInput.value = state.me.bio || "";

    colorPicker.innerHTML = "";
    for (const hex of AVATAR_COLORS) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = `color-swatch${hex.toLowerCase() === state.selectedColor.toLowerCase() ? " active" : ""}`;
      btn.style.background = hex;
      btn.ariaLabel = `Couleur ${hex}`;
      btn.addEventListener("click", () => {
        state.selectedColor = hex;
        profileAvatar.style.background = hex;
        colorPicker.querySelectorAll(".color-swatch").forEach((s) => s.classList.remove("active"));
        btn.classList.add("active");
      });
      colorPicker.appendChild(btn);
    }
  }

  profileForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    profileStatus.classList.add("hidden");
    try {
      const data = await api("/api/me", {
        method: "PATCH",
        body: JSON.stringify({
          display_name: profileDisplayInput.value.trim(),
          bio: profileBioInput.value.trim(),
          avatar_color: state.selectedColor
        })
      });
      state.me = data.user;
      renderProfile();
      profileStatus.textContent = "Profil mis à jour !";
      profileStatus.classList.remove("hidden");
      setTimeout(() => profileStatus.classList.add("hidden"), 2500);
    } catch (err) {
      showToast(err.message);
    }
  });

  // --- PWA install & Service Worker ---
  if ("serviceWorker" in navigator) {
    window.addEventListener("load", () => {
      navigator.serviceWorker.register("/sw.js").catch(() => {});
    });
  }

  window.addEventListener("beforeinstallprompt", (e) => {
    e.preventDefault();
    state.deferredInstallPrompt = e;
    btnInstallTop.classList.remove("hidden");
    btnInstallProfile.classList.remove("hidden");
  });

  async function triggerInstall() {
    if (!state.deferredInstallPrompt) return;
    state.deferredInstallPrompt.prompt();
    await state.deferredInstallPrompt.userChoice;
    state.deferredInstallPrompt = null;
    btnInstallTop.classList.add("hidden");
    btnInstallProfile.classList.add("hidden");
  }

  btnInstallTop.addEventListener("click", triggerInstall);
  btnInstallProfile.addEventListener("click", triggerInstall);

  // --- Boot ---
  async function boot() {
    if (!state.token) {
      authScreen.classList.remove("hidden");
      return;
    }
    try {
      const data = await api("/api/me");
      await enterApp(state.token, data.user);
    } catch (_) {
      clearAuth();
    }
  }

  boot();
})();
