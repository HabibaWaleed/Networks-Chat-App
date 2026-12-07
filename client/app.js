const loginScreen = document.getElementById("login-screen");
const chatListScreen = document.getElementById("chat-list-screen");
const chatScreen = document.getElementById("chat-screen");

const loginForm = document.getElementById("login-form");
const loginError = document.getElementById("login-error");
const registerForm = document.getElementById("register-form");
const registerError = document.getElementById("register-error");
const showRegisterButton = document.getElementById("show-register-button");
const showLoginButton = document.getElementById("show-login-button");
const chatList = document.getElementById("chat-list");

const chatTitle = document.getElementById("chat-title");
const messagesArea = document.getElementById("messages");
const messageForm = document.getElementById("message-form");
const messageInput = document.getElementById("message-input");

const backButton = document.getElementById("back-button");
const logoutButton = document.getElementById("logout-button");
const typingIndicator = document.getElementById("typing-indicator");

// Temporary sample chats for testing the interface
const chats = [
    { id: "user:2", name: "Alex", type: "person", online: true, typing: true },
    { id: "user:3", name: "Sam", type: "person", online: false, typing: false },
    { id: "group:1", name: "Project Group", type: "group", online: false, typing: false }
];
// Temporary accounts for local demo testing
const demoUsers = {};

// Store messages separately for each chat
const chatMessages = {
    "user:2": [
        {
    id: crypto.randomUUID(),
    text: "Hi! This is a test message from Alex.",
    sentByMe: false,
    time: new Date()
}
    ]
};

let currentChat = null;
// Latest server sequence number received for each chat
const lastSequence = {};

function updateLastSequence(message) {
    if (message.seq === null || message.seq === undefined) {
        return;
    }

    const chatId = message.chat;

    if (
        lastSequence[chatId] === undefined ||
        message.seq > lastSequence[chatId]
    ) {
        lastSequence[chatId] = message.seq;
    }
}

// function to process an incoming message from the server.

function handleIncomingMessage(message) {
    if (message.type !== "msg") {
        return;
    }

    const chatId = message.chat;

    addMessageIfNew(chatId, {
        id: message.id,
        text: message.body,
        sentByMe: false,
        time: new Date(message.ts),
        seq: message.seq
    });

    updateLastSequence(message);

    if (currentChat !== null && currentChat.id === chatId) {
        showMessages();
    }
}


// Show the chat list after a sample login

// Log in using a temporary demo account
loginForm.addEventListener("submit", function (event) {
    event.preventDefault();

    const username = document.getElementById("username").value.trim();
    const password = document.getElementById("password").value;

    if (username === "" || password === "") {
        loginError.textContent = "Please enter your username and password.";
        return;
    }

    if (demoUsers[username] !== password) {
        loginError.textContent = "Invalid username or password.";
        return;
    }

    loginError.textContent = "";
    loginScreen.hidden = true;
    chatListScreen.hidden = false;

    showChats();
});

// Show the registration form
showRegisterButton.addEventListener("click", function () {
    loginForm.hidden = true;
    loginError.textContent = "";

    registerForm.hidden = false;
    registerError.textContent = "";
});

// Return to the login form
showLoginButton.addEventListener("click", function () {
    registerForm.hidden = true;
    registerError.textContent = "";

    loginForm.hidden = false;
    loginError.textContent = "";
});


// Handle registration in demo mode
// Handle registration in demo mode
registerForm.addEventListener("submit", function (event) {
    event.preventDefault();

    const username = document.getElementById("register-username").value.trim();
    const password = document.getElementById("register-password").value;

    if (username === "" || password === "") {
        registerError.textContent = "Please enter a username and password.";
        return;
    }

    if (demoUsers[username] !== undefined) {
        registerError.textContent = "That username is already registered.";
        return;
    }

    demoUsers[username] = password;

    registerError.textContent = "Demo account created. You can now log in.";
    document.getElementById("username").value = username;
    document.getElementById("password").value = "";

    registerForm.reset();
});



// Add the sample chats to the list
function showChats() {
    chatList.innerHTML = "";

    for (const chat of chats) {
        const item = document.createElement("li");

        const name = document.createElement("span");
        name.textContent = chat.name;
        item.appendChild(name);

        if (chat.type === "person") {
            const status = document.createElement("span");
            status.className = chat.online ? "online-dot" : "offline-dot";
            status.textContent = chat.online ? " Online" : " Offline";
            item.appendChild(status);
        }

        item.addEventListener("click", function () {
            openChat(chat);
        });

        chatList.appendChild(item);
    }
}

// Open the selected conversation
function openChat(chat) {
    currentChat = chat;

    chatTitle.textContent = chat.name;
    chatListScreen.hidden = true;
    chatScreen.hidden = false;

    showMessages();
    typingIndicator.textContent = chat.typing ? chat.name + " is typing..." : "";
}


function addMessageIfNew(chatId, newMessage) {
    if (!chatMessages[chatId]) {
        chatMessages[chatId] = [];
    }

    for (const message of chatMessages[chatId]) {
        if (message.id === newMessage.id) {
            return; // This message is already in the chat
        }
    }

    chatMessages[chatId].push(newMessage);
}

// Display messages for the selected conversation
function showMessages() {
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

        // Display the message time and temporary status
const timeElement = document.createElement("span");
timeElement.className = "message-status";

let messageInfo = message.time.toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit"
});

if (message.sentByMe) {
    messageInfo += " ✓";
}

timeElement.textContent = messageInfo;
messageElement.appendChild(timeElement);

        messagesArea.appendChild(messageElement);
    }

    messagesArea.scrollTop = messagesArea.scrollHeight;
}

// Return to the chat list
backButton.addEventListener("click", function () {
    chatScreen.hidden = true;
    chatListScreen.hidden = false;
    currentChat = null;
});

// Send a temporary local message
messageForm.addEventListener("submit", function (event) {
    event.preventDefault();

    const message = messageInput.value.trim();

    if (message === "" || currentChat === null) {
        return;
    }

    if (!chatMessages[currentChat.id]) {
        chatMessages[currentChat.id] = [];
    }

    addMessageIfNew(currentChat.id, {
    id: crypto.randomUUID(),
    text: message,
    sentByMe: true,
    time: new Date()
});

    messageInput.value = "";
    showMessages();
});

// Return to the login screen
logoutButton.addEventListener("click", function () {
    chatListScreen.hidden = true;
    chatScreen.hidden = true;
    loginScreen.hidden = false;

    loginForm.reset();
    currentChat = null;
});


