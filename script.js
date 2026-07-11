const landingScreen = document.getElementById("landing-screen");
const loadingScreen = document.getElementById("loading-screen");
const gameScreen = document.getElementById("game-screen");

const beginButton = document.getElementById("begin-button");
const newAdventureButton = document.getElementById("new-adventure-button");

const loadingTitle = document.getElementById("loading-title");
const loadingMessage = document.getElementById("loading-message");

const campaignTitle = document.getElementById("campaign-title");
const genreLabel = document.getElementById("genre-label");
const themeLabel = document.getElementById("theme-label");

const locationText = document.getElementById("location");
const worldTime = document.getElementById("world-time");
const weatherText = document.getElementById("weather");
const objectiveText = document.getElementById("objective");

const narration = document.getElementById("narration");

const playerName = document.getElementById("player-name");
const playerClass = document.getElementById("player-class");
const hpText = document.getElementById("hp-text");
const healthBar = document.getElementById("health-bar");
const inventoryList = document.getElementById("inventory-list");
const turnNumber = document.getElementById("turn-number");

const form = document.getElementById("action-form");
const actionInput = document.getElementById("action");
const sendButton = document.getElementById("send-button");

const itemNotice = document.getElementById("item-notice");

const mapButton = document.getElementById("map-button");
const mapModal = document.getElementById("map-modal");
const mapBackdrop = document.getElementById("map-backdrop");
const closeMapButton = document.getElementById("close-map-button");
const mapImage = document.getElementById("map-image");
const mapTitle = document.getElementById("map-title");
const mapUnavailable = document.getElementById("map-unavailable");

const loadingStages = [
    ["Creating your world...", "Choosing the setting and theme."],
    ["Creating your character...", "Giving your character a role and items."],
    ["Building the story...", "Adding people, dangers, and secrets."],
    ["Drawing the map...", "Turning the world into a visible map."],
    ["Starting the adventure...", "The opening scene is almost ready."]
];

let loadingInterval = null;
let currentMapUrl = "";


function showOnly(screen) {
    landingScreen.classList.add("hidden");
    loadingScreen.classList.add("hidden");
    gameScreen.classList.add("hidden");
    screen.classList.remove("hidden");
}


function startLoadingAnimation() {
    let index = 0;

    loadingTitle.textContent = loadingStages[0][0];
    loadingMessage.textContent = loadingStages[0][1];

    loadingInterval = setInterval(() => {
        index = (index + 1) % loadingStages.length;
        loadingTitle.textContent = loadingStages[index][0];
        loadingMessage.textContent = loadingStages[index][1];
    }, 2200);
}


function stopLoadingAnimation() {
    if (loadingInterval) {
        clearInterval(loadingInterval);
        loadingInterval = null;
    }
}


function escapeHtml(value) {
    const element = document.createElement("div");
    element.textContent = String(value);
    return element.innerHTML;
}


function updateMap(state) {
    currentMapUrl = state.map_url || "";
    mapTitle.textContent = state.campaign_title || "Campaign Map";

    if (state.map_available && currentMapUrl) {
        mapImage.src = currentMapUrl;
        mapImage.classList.remove("hidden");
        mapUnavailable.classList.add("hidden");
        mapButton.classList.remove("hidden");
    } else {
        mapImage.src = "";
        mapImage.classList.add("hidden");
        mapUnavailable.classList.remove("hidden");
        mapButton.classList.add("hidden");
    }
}


function updateState(state) {
    campaignTitle.textContent = state.campaign_title;
    genreLabel.textContent = state.genre;
    themeLabel.textContent = state.theme;

    locationText.textContent = state.location;
    worldTime.textContent = state.time;
    weatherText.textContent = state.weather;
    objectiveText.textContent = state.current_objective;

    narration.textContent = state.current_scene;

    playerName.textContent = state.player;
    playerClass.textContent = state.player_class;
    hpText.textContent = `${state.hp} / ${state.max_hp}`;

    const percentage = state.max_hp > 0
        ? (state.hp / state.max_hp) * 100
        : 0;

    healthBar.style.width = `${percentage}%`;
    turnNumber.textContent = state.turn;

    inventoryList.innerHTML = "";

    if (!state.inventory.length) {
        const emptyItem = document.createElement("li");
        emptyItem.textContent = "Empty";
        emptyItem.className = "muted-item";
        inventoryList.appendChild(emptyItem);
    } else {
        state.inventory.forEach(item => {
            const listItem = document.createElement("li");
            const itemState = state.item_states?.[item] || "Carried";

            listItem.innerHTML = `
                <strong>${escapeHtml(item)}</strong>
                <small>${escapeHtml(itemState)}</small>
            `;

            inventoryList.appendChild(listItem);
        });
    }

    updateMap(state);
}


function showItemChanges(added, removed) {
    const messages = [];

    if (Array.isArray(added) && added.length) {
        messages.push(`Received: ${added.join(", ")}`);
    }

    if (Array.isArray(removed) && removed.length) {
        messages.push(`Removed: ${removed.join(", ")}`);
    }

    if (!messages.length) {
        itemNotice.classList.add("hidden");
        itemNotice.textContent = "";
        return;
    }

    itemNotice.textContent = messages.join(" • ");
    itemNotice.classList.remove("hidden");
}


function openMap() {
    if (!currentMapUrl) {
        return;
    }

    mapModal.classList.remove("hidden");
    mapModal.setAttribute("aria-hidden", "false");
    document.body.classList.add("modal-open");
}


function closeMap() {
    mapModal.classList.add("hidden");
    mapModal.setAttribute("aria-hidden", "true");
    document.body.classList.remove("modal-open");
}


async function createAdventure() {
    closeMap();
    showOnly(loadingScreen);
    startLoadingAnimation();

    beginButton.disabled = true;
    newAdventureButton.disabled = true;

    try {
        const response = await fetch("/api/new-game", {
            method: "POST"
        });

        const data = await response.json();

        if (!response.ok) {
            throw new Error(
                data.error || "The world could not be generated."
            );
        }

        stopLoadingAnimation();
        updateState(data.state);
        itemNotice.classList.add("hidden");
        showOnly(gameScreen);

        actionInput.value = "";
        actionInput.focus();

        if (data.map_error) {
            console.warn("Map generation warning:", data.map_error);
        }

    } catch (error) {
        stopLoadingAnimation();

        loadingTitle.textContent = "The world could not be created";
        loadingMessage.textContent = error.message;

        setTimeout(() => {
            showOnly(landingScreen);
        }, 2800);

    } finally {
        beginButton.disabled = false;
        newAdventureButton.disabled = false;
    }
}


async function submitAction(action) {
    sendButton.disabled = true;
    actionInput.disabled = true;
    sendButton.textContent = "The world is responding...";
    itemNotice.classList.add("hidden");

    try {
        const response = await fetch("/api/action", {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify({ action })
        });

        const data = await response.json();

        if (!response.ok) {
            throw new Error(
                data.error || "The action could not be completed."
            );
        }

        updateState(data.state);
        narration.textContent = data.narration;

        showItemChanges(
            data.items_added,
            data.items_removed
        );

        actionInput.value = "";
        actionInput.focus();

    } catch (error) {
        narration.textContent = error.message;

    } finally {
        sendButton.disabled = false;
        actionInput.disabled = false;
        sendButton.textContent = "Continue";
    }
}


async function loadExistingGame() {
    try {
        const response = await fetch("/api/state");
        const data = await response.json();

        if (data.exists) {
            updateState(data.state);
            showOnly(gameScreen);
        } else {
            showOnly(landingScreen);
        }

    } catch {
        showOnly(landingScreen);
    }
}


beginButton.addEventListener("click", createAdventure);

newAdventureButton.addEventListener("click", () => {
    const confirmed = window.confirm(
        "Create a completely new adventure?"
    );

    if (confirmed) {
        createAdventure();
    }
});

form.addEventListener("submit", event => {
    event.preventDefault();

    const action = actionInput.value.trim();

    if (action) {
        submitAction(action);
    }
});

actionInput.addEventListener("keydown", event => {
    if (
        event.key === "Enter"
        && !event.shiftKey
        && !sendButton.disabled
    ) {
        event.preventDefault();

        const action = actionInput.value.trim();

        if (action) {
            submitAction(action);
        }
    }
});

mapButton.addEventListener("click", openMap);
closeMapButton.addEventListener("click", closeMap);
mapBackdrop.addEventListener("click", closeMap);

document.addEventListener("keydown", event => {
    if (
        event.key === "Escape"
        && !mapModal.classList.contains("hidden")
    ) {
        closeMap();
    }
});

loadExistingGame();
