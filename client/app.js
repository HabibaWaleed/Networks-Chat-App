// Member 3 frontend. Uses the HTTP API, WebSocket, and SSE endpoints
// implemented by the other team members.

const API_BASE = "";
const loginScreen = document.getElementById("login-screen");
const chatListScreen = document.getElementById("chat-list-screen");
const chatScreen = document.getElementById("chat-screen");

const loginForm = document.getElementById("login-form");
const loginError = document.getElementById("login-error");
const registerForm = document.getElementById("register-form");
const registerError = document.getElementById("register-error");
const showRegisterButton = document.getElementById("show-register-button");
const showLoginButton = document.getElementById("show-login-button");
const authTitle = document.getElementById("auth-title");
const authSubtitle = document.getElementById("auth-subtitle");
const chatList = document.getElementById("chat-list");
const listError = document.getElementById("list-error");

const chatTitle = document.getElementById("chat-title");
const messagesArea = document.getElementById("messages");
const messageForm = document.getElementById("message-form");
const messageInput = document.getElementById("message-input");
const chatError = document.getElementById("chat-error");

const backButton = document.getElementById("back-button");
const logoutButton = document.getElementById("logout-button");
const createGroupButton = document.getElementById("create-group-button");
const typingIndicator = document.getElementById("typing-indicator");
const protocolSelect = document.getElementById("protocol-select");
const connectionStatus = document.getElementById("connection-status");

let token = null;
let userId = null;
let currentChat = null;
let chats = [];
let users = [];
let socket = null;
let eventSource = null;
let selectedProtocol = "websocket";
let reconnectTimer = null;
let reconnectDelay = 1000;
let ssePingTimer = null;
let sseRetryTimer = null;
let typingTimer = null;
let typingSendTimer = null;
let lastSequence = 0;
let outgoingQueue = [];
let outgoingInFlight = new Set();
let outgoingRetryTimer = null;
let isLoggingOut = false;

let chatMessages = {};

function storageKey(name) {
    return `networks-chat-${userId}-${name}`;
}

function createMessageId() {
    if (crypto.randomUUID) return crypto.randomUUID();

    // Fallback for browsers that do not expose randomUUID on a local network.
    return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, character => {
        const random = Math.random() * 16 | 0;
        const value = character === "x" ? random : (random & 3 | 8);
        return value.toString(16);
    });
}

function loadLocalState() {
    try {
        lastSequence = Number(localStorage.getItem(storageKey("last-seq")) || 0);
        const saved = JSON.parse(localStorage.getItem(storageKey("messages")) || "{}");
        chatMessages = {};
        for (const chatId of Object.keys(saved)) {
            chatMessages[chatId] = saved[chatId].map(message => ({
                ...message,
                time: new Date(message.time)
            }));
        }
    } catch (error) {
        lastSequence = 0;
        chatMessages = {};
    }
}

function saveLocalState() {
    if (userId === null) return;
    try {
        localStorage.setItem(storageKey("last-seq"), String(lastSequence));
        localStorage.setItem(storageKey("messages"), JSON.stringify(chatMessages));
    } catch (error) {
        console.warn("Could not save local chat history:", error);
    }
}

function setConnectionStatus(text, connected) {
    connectionStatus.textContent = text;
    connectionStatus.className = connected ? "connected" : "disconnected";
}

async function apiRequest(path, options = {}) {
    const headers = { ...(options.headers || {}) };
    if (token) headers.Authorization = `Bearer ${token}`;
    if (options.body !== undefined) headers["Content-Type"] = "application/json";

    const response = await fetch(`${API_BASE}${path}`, {
        ...options,
        headers
    });

    let data = {};
    try {
        data = await response.json();
    } catch (error) {
        // The endpoint may return an empty response.
    }

    if (!response.ok) {
        throw new Error(data.error || `Request failed (${response.status})`);
    }
    return data;
}

function setScreen(screen) {
    loginScreen.hidden = screen !== "login";
    chatListScreen.hidden = screen !== "list";
    chatScreen.hidden = screen !== "chat";
}

function normalizeChat(chat) {
    return {
        id: chat.id,
        name: chat.name,
        type: chat.type,
        online: false
    };
}

async function loadChats() {
    listError.textContent = "";
    const [usersResult, groupsResult] = await Promise.all([
        apiRequest("/api/users"),
        apiRequest("/api/groups")
    ]);

    users = (usersResult.users || []).filter(user => Number(user.id) !== Number(userId));
    chats = [];

    for (const user of users) {
        chats.push(normalizeChat({
            id: `user:${user.id}`,
            name: user.username,
            type: "person"
        }));
    }

    for (const group of (groupsResult.groups || [])) {
        chats.push(normalizeChat({
            id: `group:${group.id}`,
            name: group.name,
            type: "group"
        }));
    }

    showChats();
}

function showChats() {
    chatList.innerHTML = "";

    if (chats.length === 0) {
        const empty = document.createElement("li");
        empty.textContent = "No other users or groups yet.";
        chatList.appendChild(empty);
        return;
    }

    for (const chat of chats) {
        const item = document.createElement("li");
        const name = document.createElement("span");
        name.className = "chat-name";
        name.textContent = chat.name;
        item.appendChild(name);

        if (chat.type === "person") {
            const status = document.createElement("span");
            status.className = chat.online ? "online-dot" : "offline-dot";
            status.textContent = chat.online ? "Online" : "Offline";
            item.appendChild(status);
        }

        item.addEventListener("click", () => openChat(chat));
        chatList.appendChild(item);
    }
}

function updatePresence(message) {
    const chat = chats.find(item => item.id === `user:${message.from}`);
    if (chat) {
        chat.online = message.body === "online";
        showChats();
    }
}

function localChatIdForMessage(message) {
    // The server stores direct messages under the recipient's inbox id.
    // On the receiving phone, the conversation is named after the sender.
    if (typeof message.chat === "string" &&
        message.chat.startsWith("user:") &&
        Number(message.from) !== Number(userId)) {
        return `user:${message.from}`;
    }
    return message.chat;
}

function updateLastSequence(message) {
    const seq = Number(message.seq);
    if (Number.isFinite(seq) && seq > lastSequence) {
        lastSequence = seq;
        saveLocalState();
    }
}

function addMessageIfNew(chatId, newMessage) {
    if (!chatMessages[chatId]) chatMessages[chatId] = [];

    const existing = chatMessages[chatId].find(message => message.id === newMessage.id);
    if (existing) {
        Object.assign(existing, newMessage);
        saveLocalState();
        return existing;
    }

    chatMessages[chatId].push(newMessage);
    chatMessages[chatId].sort((a, b) => {
        const aSeq = Number(a.seq || 0);
        const bSeq = Number(b.seq || 0);
        if (aSeq && bSeq && aSeq !== bSeq) return aSeq - bSeq;
        return new Date(a.time) - new Date(b.time);
    });
    saveLocalState();
    return newMessage;
}

function updateMessageStatus(messageId, status, seq) {
    for (const chatId of Object.keys(chatMessages)) {
        const message = chatMessages[chatId].find(item => item.id === messageId);
        if (message) {
            message.status = status;
            if (seq !== undefined && seq !== null) message.seq = Number(seq);
            break;
        }
    }
    if (seq !== undefined && seq !== null) updateLastSequence({ seq });
    saveLocalState();
    if (currentChat) showMessages();
}

function scheduleOutgoingRetry() {
    clearTimeout(outgoingRetryTimer);
    outgoingRetryTimer = setTimeout(() => {
        if (selectedProtocol === "sse" && eventSource) {
            flushOutgoingQueue();
        }
    }, 2000);
}

function sendProtocolMessage(message) {
    if (outgoingInFlight.has(message.id)) return true;

    if (selectedProtocol === "websocket") {
        if (socket && socket.readyState === WebSocket.OPEN) {
            try {
                socket.send(JSON.stringify(message));
                outgoingInFlight.add(message.id);
                return true;
            } catch (error) {
                console.error("WebSocket send failed:", error);
                return false;
            }
        }
        return false;
    }

    if (eventSource) {
        // Keep the message in outgoingQueue until its server ACK arrives.
        // A failed POST removes only the in-flight marker, so it can be retried.
        outgoingInFlight.add(message.id);
        apiRequest("/api/send", {
            method: "POST",
            body: JSON.stringify(message)
        }).catch(error => {
            outgoingInFlight.delete(message.id);
            chatError.textContent = `Message not sent. Retrying... (${error.message})`;
            scheduleOutgoingRetry();
        });
        return true;
    }
    return false;
}

function flushOutgoingQueue() {
    if (selectedProtocol === "websocket" &&
        (!socket || socket.readyState !== WebSocket.OPEN)) return;
    if (selectedProtocol === "sse" && !eventSource) return;

    for (const message of [...outgoingQueue]) {
        if (!outgoingInFlight.has(message.id)) {
            sendProtocolMessage(message);
        }
    }
}

function queueMessage(message) {
    if (!outgoingQueue.some(item => item.id === message.id)) {
        outgoingQueue.push(message);
    }
    flushOutgoingQueue();
}

function handleIncomingMessage(message) {
    if (!message || typeof message !== "object") return;

    if (message.type === "msg") {
        const isMine = Number(message.from) === Number(userId);
        const chatId = localChatIdForMessage(message);
        const savedMessage = {
            id: message.id,
            text: message.body,
            sentByMe: isMine,
            time: new Date(Number(message.ts) || Date.now()),
            from: Number(message.from),
            seq: message.seq,
            status: message.status || (isMine ? "sent" : "received")
        };

        addMessageIfNew(chatId, savedMessage);
        updateLastSequence(message);

        if (!isMine && currentChat && currentChat.id === chatId) {
            sendReadReceipt(message);
        }
        if (currentChat && currentChat.id === chatId) showMessages();
        return;
    }

    if (message.type === "ack") {
        outgoingQueue = outgoingQueue.filter(item => item.id !== message.id);
        outgoingInFlight.delete(message.id);
        updateMessageStatus(message.id, "sent", message.seq);
        return;
    }

    if (message.type === "delivered") {
        updateMessageStatus(message.id, "delivered");
        return;
    }

    if (message.type === "read") {
        updateMessageStatus(message.id, "read");
        return;
    }

    if (message.type === "presence") {
        updatePresence(message);
        return;
    }

    if (message.type === "typing") {
        const typingChatId = localChatIdForMessage(message);
        if (currentChat && currentChat.id === typingChatId &&
            Number(message.from) !== Number(userId)) {
            const sender = users.find(user => Number(user.id) === Number(message.from));
            const senderName = sender ? sender.username : "Someone";
            typingIndicator.textContent = `${senderName} is typing...`;
            clearTimeout(typingTimer);
            typingTimer = setTimeout(() => {
                typingIndicator.textContent = "";
            }, 1800);
        }
        return;
    }

    if (message.type === "error") {
        chatError.textContent = message.body || "Server error";
    }
}

function sendReadReceipt(message) {
    // The server routes a read receipt to the user id in chat.
    // For a direct message, route it back to the original sender.
    const senderId = Number(message.from);
    if (!senderId || senderId === Number(userId)) return;
    sendProtocolMessage({
        type: "read",
        id: message.id,
        chat: `user:${senderId}`
    });
}

function connectWebSocket() {
    if (isLoggingOut || !token || selectedProtocol !== "websocket") return;
    clearTimeout(reconnectTimer);

    if (socket) {
        socket.onclose = null;
        socket.close();
    }

    const scheme = location.protocol === "https:" ? "wss:" : "ws:";
    const url = `${scheme}//${location.host}/ws?token=${encodeURIComponent(token)}&lastSeq=${encodeURIComponent(lastSequence)}`;
    socket = new WebSocket(url);
    setConnectionStatus("Connecting...", false);

    socket.onopen = () => {
        reconnectDelay = 1000;
        outgoingInFlight.clear();
        setConnectionStatus("Connected (WebSocket)", true);
        flushOutgoingQueue();
    };

    socket.onmessage = event => {
        try {
            handleIncomingMessage(JSON.parse(event.data));
        } catch (error) {
            console.error("Invalid WebSocket message:", error);
        }
    };

    socket.onerror = () => {
        setConnectionStatus("Connection problem", false);
    };

    socket.onclose = () => {
        outgoingInFlight.clear();
        setConnectionStatus("Reconnecting (WebSocket)...", false);
        if (!isLoggingOut && selectedProtocol === "websocket") {
            reconnectTimer = setTimeout(() => {
                connectWebSocket();
            }, reconnectDelay);
            reconnectDelay = Math.min(reconnectDelay * 2, 10000);
        }
    };
}

function closeWebSocket() {
    clearTimeout(reconnectTimer);
    if (socket) {
        socket.onclose = null;
        socket.close();
        socket = null;
    }
}

function closeSSE() {
    clearInterval(ssePingTimer);
    clearTimeout(sseRetryTimer);
    if (eventSource) {
        eventSource.close();
        eventSource = null;
    }
}

function connectSSE() {
    if (isLoggingOut || !token || selectedProtocol !== "sse") return;
    closeSSE();

    const url = `/api/stream?token=${encodeURIComponent(token)}&lastSeq=${encodeURIComponent(lastSequence)}`;
    eventSource = new EventSource(url);
    setConnectionStatus("Connecting (SSE)...", false);

    eventSource.onopen = () => {
        reconnectDelay = 1000;
        // Retry unacknowledged messages after every SSE reconnection.
        outgoingInFlight.clear();
        setConnectionStatus("Connected (SSE)", true);
        flushOutgoingQueue();
    };

    eventSource.onmessage = event => {
        try {
            handleIncomingMessage(JSON.parse(event.data));
        } catch (error) {
            console.error("Invalid SSE message:", error);
        }
    };

    eventSource.onerror = () => {
        setConnectionStatus("Reconnecting (SSE)...", false);
        if (eventSource) {
            eventSource.close();
            eventSource = null;
        }
        if (!isLoggingOut && selectedProtocol === "sse") {
            sseRetryTimer = setTimeout(connectSSE, reconnectDelay);
            reconnectDelay = Math.min(reconnectDelay * 2, 10000);
        }
    };

    // The server closes an SSE stream if it has not received a ping for 10 seconds.
    ssePingTimer = setInterval(async () => {
        try {
            await apiRequest("/api/ping", { method: "POST" });
        } catch (error) {
            // The stream's error handler will reconnect when the connection is lost.
        }
    }, 4000);
}

function connectSelectedProtocol() {
    closeWebSocket();
    closeSSE();
    outgoingInFlight.clear();
    reconnectDelay = 1000;
    if (selectedProtocol === "websocket") connectWebSocket();
    else connectSSE();
}

function openChat(chat) {
    currentChat = chat;
    chatTitle.textContent = chat.name;
    chatError.textContent = "";
    setScreen("chat");
    showMessages();

    // Mark visible incoming direct messages as read.
    const messages = chatMessages[chat.id] || [];
    for (const message of messages) {
        if (!message.sentByMe && message.id && chat.id.startsWith("user:")) {
            sendReadReceipt({
                id: message.id,
                from: message.from
            });
        }
    }
}

function showMessages() {
    if (!currentChat) return;
    messagesArea.innerHTML = "";
    const messages = chatMessages[currentChat.id] || [];

    for (const message of messages) {
        const messageElement = document.createElement("div");
        messageElement.className = message.sentByMe
            ? "message message-sent"
            : "message message-received";

        const textElement = document.createElement("div");
        textElement.textContent = message.text;
        messageElement.appendChild(textElement);

        const info = document.createElement("span");
        info.className = "message-status";
        const time = new Date(message.time).toLocaleTimeString([], {
            hour: "2-digit",
            minute: "2-digit"
        });

        let statusText = "";
        if (message.sentByMe) {
            if (message.status === "read") statusText = " ✓✓";
            else if (message.status === "delivered") statusText = " ✓✓";
            else if (message.status === "sent") statusText = " ✓";
            else statusText = " Sending...";
        }
        info.textContent = time + statusText;
        messageElement.appendChild(info);
        messagesArea.appendChild(messageElement);
    }

    messagesArea.scrollTop = messagesArea.scrollHeight;
}

async function createGroup() {
    const name = prompt("Enter a name for the group:");
    if (!name || !name.trim()) return;

    const memberNames = prompt(
        "Enter usernames to add, separated by commas (you will be added automatically):"
    );
    if (memberNames === null) return;

    const wantedNames = memberNames.split(",").map(value => value.trim()).filter(Boolean);
    const memberIds = [];

    for (const memberName of wantedNames) {
        const user = users.find(item => item.username.toLowerCase() === memberName.toLowerCase());
        if (!user) {
            listError.textContent = `User "${memberName}" was not found.`;
            return;
        }
        if (!memberIds.includes(Number(user.id))) memberIds.push(Number(user.id));
    }

    try {
        await apiRequest("/api/groups", {
            method: "POST",
            body: JSON.stringify({ name: name.trim(), member_ids: memberIds })
        });
        await loadChats();
    } catch (error) {
        listError.textContent = error.message;
    }
}

loginForm.addEventListener("submit", async event => {
    event.preventDefault();
    loginError.textContent = "";

    const username = document.getElementById("username").value.trim();
    const password = document.getElementById("password").value;

    try {
        const result = await fetch("/api/login", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ username, password })
        });
        const data = await result.json();
        if (!result.ok) throw new Error(data.error || "Login failed.");

        token = data.token;
        userId = Number(data.user_id);
        isLoggingOut = false;
        loadLocalState();
        await loadChats();

        setScreen("list");
        selectedProtocol = protocolSelect.value;
        connectSelectedProtocol();
    } catch (error) {
        loginError.textContent = error.message;
    }
});

registerForm.addEventListener("submit", async event => {
    event.preventDefault();
    registerError.textContent = "";

    const username = document.getElementById("register-username").value.trim();
    const password = document.getElementById("register-password").value;

    try {
        const result = await fetch("/api/register", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ username, password })
        });
        const data = await result.json();
        if (!result.ok) throw new Error(data.error || "Registration failed.");

        registerError.textContent = "Account created. You can now log in.";
        document.getElementById("username").value = username;
        document.getElementById("password").value = "";
        registerForm.reset();
        registerForm.hidden = true;
        loginForm.hidden = false;
        loginScreen.classList.remove("is-registering");
        authTitle.textContent = "Welcome back";
        authSubtitle.textContent = "Sign in to continue your conversations.";
    } catch (error) {
        registerError.textContent = error.message;
    }
});

showRegisterButton.addEventListener("click", () => {
    loginScreen.classList.add("is-registering");
    authTitle.textContent = "Join the conversation";
    authSubtitle.textContent = "Create an account and connect with your people.";
    loginForm.hidden = true;
    registerForm.hidden = false;
    loginError.textContent = "";
    registerError.textContent = "";
});

showLoginButton.addEventListener("click", () => {
    loginScreen.classList.remove("is-registering");
    authTitle.textContent = "Welcome back";
    authSubtitle.textContent = "Sign in to continue your conversations.";
    registerForm.hidden = true;
    loginForm.hidden = false;
    registerError.textContent = "";
});

backButton.addEventListener("click", () => {
    currentChat = null;
    typingIndicator.textContent = "";
    setScreen("list");
});

messageInput.addEventListener("keydown", event => {
    if (event.key === "Enter" && !event.shiftKey) {
        event.preventDefault();
        if (messageForm.requestSubmit) messageForm.requestSubmit();
        else messageForm.dispatchEvent(new Event("submit", { cancelable: true }));
    }
    // Shift+Enter is left untouched so the browser inserts a newline.
});

messageForm.addEventListener("submit", event => {
    event.preventDefault();
    if (!currentChat) return;

    const body = messageInput.value;
    if (!body.trim()) return;

    const message = {
        id: createMessageId(),
        type: "msg",
        from: userId,
        chat: currentChat.id,
        ts: Date.now(),
        body,
        seq: null
    };

    addMessageIfNew(currentChat.id, {
        id: message.id,
        text: body,
        sentByMe: true,
        time: new Date(message.ts),
        status: "sending"
    });

    queueMessage(message);
    messageInput.value = "";
    chatError.textContent = "";
    showMessages();
});

messageInput.addEventListener("input", () => {
    if (!currentChat) return;
    if (typingSendTimer) return;

    sendProtocolMessage({
        type: "typing",
        chat: currentChat.id
    });

    typingSendTimer = setTimeout(() => {
        typingSendTimer = null;
    }, 1000);
});

protocolSelect.addEventListener("change", () => {
    selectedProtocol = protocolSelect.value;
    connectSelectedProtocol();
});

createGroupButton.addEventListener("click", createGroup);

logoutButton.addEventListener("click", () => {
    isLoggingOut = true;
    closeWebSocket();
    closeSSE();
    token = null;
    userId = null;
    currentChat = null;
    chats = [];
    users = [];
    chatMessages = {};
    outgoingQueue = [];
    outgoingInFlight.clear();
    clearTimeout(outgoingRetryTimer);
    lastSequence = 0;
    setScreen("login");
    loginForm.reset();
    loginError.textContent = "";
    registerError.textContent = "";
});

window.addEventListener("beforeunload", () => {
    isLoggingOut = true;
    closeWebSocket();
    closeSSE();
});
