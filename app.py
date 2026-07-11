from __future__ import annotations

import json
import os
import re
import secrets
import urllib.error
import urllib.request
from typing import Any

from flask import Flask, jsonify, render_template, request, session


def load_env_file(filename: str = ".env") -> None:
    """Load simple KEY=VALUE settings from a local .env file."""
    if not os.path.exists(filename):
        return

    with open(filename, "r", encoding="utf-8") as file:
        for raw_line in file:
            line = raw_line.strip()

            if not line or line.startswith("#") or "=" not in line:
                continue

            key, value = line.split("=", 1)
            os.environ.setdefault(
                key.strip(),
                value.strip().strip('"').strip("'"),
            )


load_env_file()

MESH_API_KEY = os.getenv("MESH_API_KEY", "").strip()
TEXT_MODEL = os.getenv(
    "MESH_TEXT_MODEL",
    "google/gemini-2.5-pro",
).strip()
IMAGE_MODEL = os.getenv(
    "MESH_IMAGE_MODEL",
    "google/gemini-3-pro-image",
).strip()

CHAT_API_URL = "https://api.meshapi.ai/v1/chat/completions"
IMAGE_API_URL = "https://api.meshapi.ai/v1/images/generations"

app = Flask(__name__)
app.secret_key = os.getenv(
    "FLASK_SECRET_KEY",
    secrets.token_hex(32),
)

# Each browser gets its own in-memory game.
# This is ideal for local development and a hackathon demo.
GAMES: dict[str, dict[str, Any]] = {}


def get_visitor_id() -> str:
    visitor_id = session.get("visitor_id")

    if not visitor_id:
        visitor_id = secrets.token_urlsafe(24)
        session["visitor_id"] = visitor_id

    return visitor_id


def get_game() -> dict[str, Any] | None:
    return GAMES.get(get_visitor_id())


def save_game(game: dict[str, Any]) -> None:
    GAMES[get_visitor_id()] = game


def clean_text(value: Any, maximum_length: int = 3000) -> str:
    if not isinstance(value, str):
        return ""
    return value.strip()[:maximum_length]


def safe_integer(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def clamp(value: Any, minimum: int, maximum: int) -> int:
    number = safe_integer(value, minimum)
    return max(minimum, min(maximum, number))


def clean_string_list(
    value: Any,
    maximum_items: int,
    maximum_length: int,
) -> list[str]:
    if not isinstance(value, list):
        return []

    result: list[str] = []

    for raw_item in value[:maximum_items]:
        item = clean_text(raw_item, maximum_length)
        if item:
            result.append(item)

    return result


def extract_json_object(raw_text: str) -> dict[str, Any]:
    """Read a JSON object even when the model wraps it in code fences."""
    if not isinstance(raw_text, str):
        raise ValueError("The AI response was not text.")

    text = raw_text.strip()

    if not text:
        raise ValueError("The AI returned an empty response.")

    text = re.sub(
        r"^```(?:json)?\s*",
        "",
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(r"\s*```$", "", text)

    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass

    decoder = json.JSONDecoder()

    for index, character in enumerate(text):
        if character != "{":
            continue

        try:
            parsed, _ = decoder.raw_decode(text[index:])
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            continue

    raise ValueError(
        "The AI did not return a complete JSON object."
    )


def send_text_request(
    messages: list[dict[str, str]],
    *,
    max_tokens: int,
    temperature: float,
) -> tuple[str, dict[str, Any]]:
    if not MESH_API_KEY:
        raise RuntimeError(
            "MESH_API_KEY is missing from the .env file."
        )

    payload = {
        "model": TEXT_MODEL,
        "messages": messages,
        "reasoning_effort": "low",
        "temperature": temperature,
        "max_tokens": max_tokens,
    }

    api_request = urllib.request.Request(
        CHAT_API_URL,
        data=json.dumps(
            payload,
            ensure_ascii=False,
        ).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {MESH_API_KEY}",
            "Content-Type": "application/json",
        },
        method="POST",
    )

    with urllib.request.urlopen(
        api_request,
        timeout=240,
    ) as response:
        api_result = json.loads(
            response.read().decode("utf-8")
        )

    try:
        choice = api_result["choices"][0]
        raw_content = choice["message"]["content"]
    except (KeyError, IndexError, TypeError) as error:
        print(
            json.dumps(
                api_result,
                indent=2,
                ensure_ascii=False,
            )
        )
        raise RuntimeError(
            "MeshAPI returned an unexpected text response."
        ) from error

    finish_reason = choice.get("finish_reason")

    print("\n========== TEXT MODEL ==========")
    print("Model:", TEXT_MODEL)
    print("Finish reason:", finish_reason)
    print("Usage:", api_result.get("usage", {}))
    print("================================\n")

    if finish_reason == "length":
        raise RuntimeError(
            "The AI response was cut off."
        )

    if not isinstance(raw_content, str) or not raw_content.strip():
        raise RuntimeError(
            "The AI returned an empty response."
        )

    return raw_content, api_result.get("usage", {})


def generate_map_image(map_prompt: str) -> str:
    if not MESH_API_KEY:
        raise RuntimeError(
            "MESH_API_KEY is missing from the .env file."
        )

    image_prompt = f"""
Create an illustrated adventure map for this game.

Keep the wording and labels simple.

The map should:
- Match the story and genre.
- Show the starting location.
- Show the important places that may appear later.
- Connect places naturally with roads, rivers, mountains, tunnels,
  oceans, space routes, or anything else that fits the world.
- Use short readable labels.
- Include a compass symbol.
- Use a wide horizontal layout.
- Look polished and original.
- Include no buttons, menus, logos, watermarks, or long paragraphs.

World details:
{map_prompt}
""".strip()

    payload = {
        "model": IMAGE_MODEL,
        "prompt": image_prompt,
        "n": 1,
        "response_format": "url",
        "size": "1536x1024",
        "aspect_ratio": "16:9",
        "resolution": "2K",
    }

    api_request = urllib.request.Request(
        IMAGE_API_URL,
        data=json.dumps(
            payload,
            ensure_ascii=False,
        ).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {MESH_API_KEY}",
            "Content-Type": "application/json",
        },
        method="POST",
    )

    with urllib.request.urlopen(
        api_request,
        timeout=300,
    ) as response:
        result = json.loads(
            response.read().decode("utf-8")
        )

    data = result.get("data")

    if not isinstance(data, list) or not data:
        print(json.dumps(result, indent=2, ensure_ascii=False))
        raise RuntimeError("The image model returned no map.")

    first = data[0]

    if not isinstance(first, dict):
        raise RuntimeError("The image response format was invalid.")

    image_url = first.get("url")
    if isinstance(image_url, str) and image_url.strip():
        return image_url.strip()

    base64_image = first.get("b64_json") or first.get("image")
    if isinstance(base64_image, str) and base64_image.strip():
        return "data:image/png;base64," + base64_image.strip()

    raise RuntimeError(
        "The map response contained no usable image."
    )


CAMPAIGN_PROMPT = """
Create a brand-new tabletop adventure.

Use clear, medium-level English.

Invent:
- The campaign title
- The genre
- The theme
- The player character
- The player's role or class
- Starting health
- Starting inventory
- The world
- The main mission
- The first objective
- The starting location
- The current time and environment
- Important characters
- The main threat
- A hidden mystery
- Important places
- A possible ending
- A detailed description for the map

The adventure should feel different every time.

It may be fantasy, science fiction, cyberpunk, mystery, horror,
pirate, steampunk, mythological, post-apocalyptic, historical,
space-based, underwater, desert-based, or another original genre.

Rules:
1. Do not copy famous worlds or characters.
2. Do not always use forests, kings, goblins, or magic stones.
3. Give the player 2 to 5 useful starting items.
4. The player begins free, awake, and able to act.
5. Start in the middle of something interesting.
6. Do not give a list of choices.
7. Do not end with "What do you do?"
8. Do not reveal the full mystery at the start.
9. The map must match the adventure.
10. The opening scene should be 120 to 180 words.

Return only one complete JSON object.
Do not use Markdown.
Do not use code fences.
Do not write anything outside the JSON.

Use this structure:

{
  "campaign_title": "Original title",
  "genre": "Genre",
  "theme": "Short theme",

  "player": {
    "name": "Character name",
    "class": "Role or class",
    "hp": 20,
    "max_hp": 20,
    "inventory": [
      "Item one",
      "Item two"
    ]
  },

  "world": {
    "location": "Starting location",
    "time": "Current time",
    "weather": "Current environment"
  },

  "main_quest": "Long-term mission",
  "current_objective": "Immediate objective",

  "campaign_plan": {
    "central_conflict": "Main conflict",
    "opposing_force": "Main threat",
    "secret": "Hidden truth",
    "important_locations": [
      "Location one",
      "Location two",
      "Location three",
      "Location four"
    ],
    "possible_finale": "Possible ending"
  },

  "map_prompt": "Detailed map description",

  "story_summary": "Short summary of the story so far",

  "current_scene": "Opening scene",

  "player_condition": "Free and alert",

  "scene_facts": [
    "Important fact",
    "Important fact"
  ],

  "active_dangers": [
    "Current danger"
  ],

  "item_states": {
    "Item one": "Current state",
    "Item two": "Current state"
  },

  "characters": {
    "character_id": {
      "name": "Character name",
      "role": "Character role",
      "status": "Current status",
      "attitude": "Attitude toward the player",
      "memory": []
    }
  }
}

Health must be from 10 to 30.
Starting hp must equal max_hp.

The opening scene must:
- Use "you".
- Introduce the character naturally.
- Put the player in a real situation.
- Leave the player able to act.
- Not suggest actions.
- Not ask a generic question.

The map description must:
- Name the starting place.
- Include the important future places.
- Explain where the places are.
- Explain how they connect.
- Match the genre.
- Not reveal the hidden mystery.
""".strip()


def validate_campaign(
    campaign: dict[str, Any],
) -> dict[str, Any]:
    player_data = campaign.get("player", {})
    if not isinstance(player_data, dict):
        player_data = {}

    maximum_hp = clamp(
        player_data.get("max_hp", 20),
        10,
        30,
    )

    inventory = clean_string_list(
        player_data.get("inventory", []),
        maximum_items=5,
        maximum_length=70,
    ) or ["Basic Utility Tool"]

    world_data = campaign.get("world", {})
    if not isinstance(world_data, dict):
        world_data = {}

    plan_data = campaign.get("campaign_plan", {})
    if not isinstance(plan_data, dict):
        plan_data = {}

    characters = campaign.get("characters", {})
    if not isinstance(characters, dict):
        characters = {}

    locations = clean_string_list(
        plan_data.get("important_locations", []),
        maximum_items=8,
        maximum_length=160,
    )

    raw_item_states = campaign.get("item_states", {})
    item_states: dict[str, str] = {}

    for item in inventory:
        state = "Carried"

        if isinstance(raw_item_states, dict):
            state = clean_text(
                raw_item_states.get(item, "Carried"),
                120,
            ) or "Carried"

        item_states[item] = state

    map_prompt = clean_text(
        campaign.get("map_prompt"),
        2500,
    )

    if not map_prompt:
        map_prompt = (
            f"Starting place: "
            f"{clean_text(world_data.get('location'), 150)}. "
            f"Important places: {', '.join(locations)}."
        )

    return {
        "campaign_title": (
            clean_text(campaign.get("campaign_title"), 120)
            or "Untitled Adventure"
        ),
        "genre": (
            clean_text(campaign.get("genre"), 100)
            or "Adventure"
        ),
        "theme": (
            clean_text(campaign.get("theme"), 300)
            or "Discovery and consequence"
        ),
        "player": {
            "name": (
                clean_text(player_data.get("name"), 70)
                or "The Wanderer"
            ),
            "class": (
                clean_text(player_data.get("class"), 100)
                or "Adventurer"
            ),
            "hp": maximum_hp,
            "max_hp": maximum_hp,
            "inventory": inventory,
        },
        "world": {
            "location": (
                clean_text(world_data.get("location"), 150)
                or "Unknown location"
            ),
            "time": (
                clean_text(world_data.get("time"), 80)
                or "Unknown time"
            ),
            "weather": (
                clean_text(world_data.get("weather"), 120)
                or "Still"
            ),
        },
        "main_quest": (
            clean_text(campaign.get("main_quest"), 600)
            or "Discover what is happening."
        ),
        "current_objective": (
            clean_text(campaign.get("current_objective"), 400)
            or "Investigate the current situation."
        ),
        "campaign_plan": {
            "central_conflict": clean_text(
                plan_data.get("central_conflict"),
                800,
            ),
            "opposing_force": clean_text(
                plan_data.get("opposing_force"),
                500,
            ),
            "secret": clean_text(
                plan_data.get("secret"),
                800,
            ),
            "important_locations": locations,
            "possible_finale": clean_text(
                plan_data.get("possible_finale"),
                800,
            ),
        },
        "map_prompt": map_prompt,
        "map_url": "",
        "story_summary": (
            clean_text(campaign.get("story_summary"), 1600)
            or "A new adventure has begun."
        ),
        "current_scene": (
            clean_text(campaign.get("current_scene"), 5000)
            or (
                "You stand at the beginning of a new adventure "
                "as something unexpected happens nearby."
            )
        ),
        "player_condition": (
            clean_text(campaign.get("player_condition"), 180)
            or "Free and alert"
        ),
        "scene_facts": clean_string_list(
            campaign.get("scene_facts", []),
            maximum_items=15,
            maximum_length=180,
        ),
        "active_dangers": clean_string_list(
            campaign.get("active_dangers", []),
            maximum_items=8,
            maximum_length=180,
        ),
        "item_states": item_states,
        "characters": characters,
        "turn": 0,
        "recent_events": [],
    }


def generate_campaign() -> tuple[
    dict[str, Any],
    dict[str, Any],
    str | None,
]:
    raw_content, usage = send_text_request(
        [
            {
                "role": "system",
                "content": CAMPAIGN_PROMPT,
            },
            {
                "role": "user",
                "content": (
                    "Create a completely new adventure now. "
                    "Choose all details yourself. Return JSON only."
                ),
            },
        ],
        max_tokens=5000,
        temperature=0.95,
    )

    campaign = validate_campaign(
        extract_json_object(raw_content)
    )

    map_error: str | None = None

    try:
        campaign["map_url"] = generate_map_image(
            campaign["map_prompt"]
        )
    except Exception as error:
        map_error = str(error)
        campaign["map_url"] = ""
        print("\nMAP GENERATION ERROR")
        print(type(error).__name__, str(error))

    return campaign, usage, map_error


GAME_MASTER_PROMPT = """
You are the Game Master.

Continue the story from exactly where it stopped.

The player has already performed the new action.
Do not repeat the action.

Instead:
- Show what happens because of it.
- Move the story forward.
- Keep the world consistent.
- Remember earlier events.
- Remember characters and relationships.
- Remember locations.
- Remember item states.
- Use the campaign plan to keep the story connected.
- Let the player's decisions change the story.

Rules:
1. Never restart the story.
2. Never repeat an earlier event.
3. Start with the result of the player's action.
4. Every important action should change or reveal something.
5. Do not force one fixed path.
6. Do not choose the player's next action.
7. Do not give a list of choices.
8. Do not end with "What do you do?"
9. End with a clear situation where the player can still act.

Player control:
- Do not suddenly make the player fully helpless.
- Failure should usually create a problem, danger, delay,
  injury, or worse position.
- Do not instantly capture or knock out the player.
- If the player becomes trapped or restrained, there must still
  be a way to resist, speak, observe, trick someone, or escape.

Hidden game checks:
- You may use a D20 internally when a result is uncertain.
- Never mention the D20 or the result type in the narration.
- Simple actions do not need a roll.
- Low rolls create trouble.
- Medium rolls create partial or normal success.
- High rolls create strong success.
- Do not reduce health without a real reason.

Inventory:
- Add an item only when the player truly receives it.
- Information and clues are not inventory items.
- Remove an item only when it is used up, lost, given away,
  or destroyed.
- Update the item state when it is lit, drawn, broken,
  opened, or activated.

Narration:
- Use "you".
- Write 90 to 150 words.
- Use clear, medium-level English.
- Do not repeat the player's action.
- Finish all sentences.
- End with a real ongoing situation.
- Do not mention AI, prompts, JSON, dice, or models.

Return only one complete JSON object.
Do not use Markdown.
Do not use code fences.
Do not write anything outside the JSON.

Use this structure:

{
  "narration": "Complete story continuation",
  "hidden_outcome": "success",
  "dice_used": false,
  "dice_roll": null,
  "hp_change": 0,
  "inventory_add": [],
  "inventory_remove": [],
  "new_location": null,
  "new_time": null,
  "new_weather": null,
  "new_objective": null,
  "new_player_condition": null,
  "scene_facts_add": [],
  "scene_facts_remove": [],
  "active_dangers": [],
  "item_state_updates": {},
  "story_summary": "Updated story summary, maximum 100 words",
  "event_summary": "One short sentence about this turn",
  "character_updates": {}
}

Allowed hidden_outcome values:
- success
- partial_success
- failure
- neutral
""".strip()


def build_game_context(
    game: dict[str, Any],
    player_action: str,
) -> dict[str, Any]:
    return {
        "campaign_title": game["campaign_title"],
        "genre": game["genre"],
        "theme": game["theme"],
        "player": game["player"],
        "player_condition": game["player_condition"],
        "world": game["world"],
        "main_quest": game["main_quest"],
        "current_objective": game["current_objective"],
        "campaign_plan": game["campaign_plan"],
        "story_summary": game["story_summary"],
        "current_scene": game["current_scene"],
        "scene_facts": game["scene_facts"],
        "active_dangers": game["active_dangers"],
        "item_states": game["item_states"],
        "characters": game["characters"],
        "recent_events": game["recent_events"][-10:],
        "next_turn_number": game["turn"] + 1,
        "current_player_action": player_action,
    }


def call_game_master(
    game: dict[str, Any],
    player_action: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    raw_content, usage = send_text_request(
        [
            {
                "role": "system",
                "content": GAME_MASTER_PROMPT,
            },
            {
                "role": "user",
                "content": (
                    "Continue this exact adventure.\n"
                    "The player action happens after all recorded events.\n"
                    "Do not repeat earlier actions.\n"
                    "Return complete JSON only.\n\n"
                    + json.dumps(
                        build_game_context(
                            game,
                            player_action,
                        ),
                        ensure_ascii=False,
                        separators=(",", ":"),
                    )
                ),
            },
        ],
        max_tokens=4000,
        temperature=0.60,
    )

    return extract_json_object(raw_content), usage


def apply_ai_decision(
    game: dict[str, Any],
    decision: dict[str, Any],
    player_action: str,
) -> dict[str, Any]:
    narration = clean_text(
        decision.get("narration"),
        5000,
    )

    if len(narration) < 40:
        raise ValueError(
            "The AI returned incomplete narration."
        )

    hidden_outcome = clean_text(
        decision.get("hidden_outcome"),
        30,
    )

    if hidden_outcome not in {
        "success",
        "partial_success",
        "failure",
        "neutral",
    }:
        hidden_outcome = "neutral"

    dice_used = bool(
        decision.get("dice_used", False)
    )

    dice_roll = None

    if dice_used:
        dice_roll = clamp(
            decision.get("dice_roll"),
            1,
            20,
        )

    hp_change = clamp(
        decision.get("hp_change", 0),
        -10,
        10,
    )

    player = game["player"]

    player["hp"] = clamp(
        player["hp"] + hp_change,
        0,
        player["max_hp"],
    )

    items_added: list[str] = []
    items_removed: list[str] = []

    for item in clean_string_list(
        decision.get("inventory_add", []),
        2,
        70,
    ):
        if item not in player["inventory"]:
            player["inventory"].append(item)
            game["item_states"][item] = "Carried"
            items_added.append(item)

    for item in clean_string_list(
        decision.get("inventory_remove", []),
        2,
        70,
    ):
        if item in player["inventory"]:
            player["inventory"].remove(item)
            game["item_states"].pop(item, None)
            items_removed.append(item)

    world_updates = {
        "location": clean_text(
            decision.get("new_location"),
            150,
        ),
        "time": clean_text(
            decision.get("new_time"),
            80,
        ),
        "weather": clean_text(
            decision.get("new_weather"),
            120,
        ),
    }

    for field, value in world_updates.items():
        if value:
            game["world"][field] = value

    new_objective = clean_text(
        decision.get("new_objective"),
        400,
    )

    if new_objective:
        game["current_objective"] = new_objective

    new_condition = clean_text(
        decision.get("new_player_condition"),
        180,
    )

    if new_condition:
        game["player_condition"] = new_condition

    for fact in clean_string_list(
        decision.get("scene_facts_remove", []),
        8,
        180,
    ):
        if fact in game["scene_facts"]:
            game["scene_facts"].remove(fact)

    for fact in clean_string_list(
        decision.get("scene_facts_add", []),
        8,
        180,
    ):
        if fact not in game["scene_facts"]:
            game["scene_facts"].append(fact)

    game["scene_facts"] = game["scene_facts"][-18:]

    game["active_dangers"] = clean_string_list(
        decision.get("active_dangers", []),
        8,
        180,
    )

    item_updates = decision.get(
        "item_state_updates",
        {},
    )

    if isinstance(item_updates, dict):
        for raw_item, raw_state in list(
            item_updates.items()
        )[:10]:
            item = clean_text(str(raw_item), 70)
            state = clean_text(raw_state, 140)

            if (
                item
                and state
                and item in player["inventory"]
            ):
                game["item_states"][item] = state

    character_updates = decision.get(
        "character_updates",
        {},
    )

    if isinstance(character_updates, dict):
        for raw_key, raw_update in list(
            character_updates.items()
        )[:8]:
            character_key = clean_text(
                str(raw_key),
                80,
            )

            if (
                not character_key
                or not isinstance(raw_update, dict)
            ):
                continue

            existing = game["characters"].get(
                character_key,
                {},
            )

            if not isinstance(existing, dict):
                existing = {}

            game["characters"][character_key] = {
                **existing,
                **raw_update,
            }

    story_summary = clean_text(
        decision.get("story_summary"),
        1600,
    )

    if story_summary:
        game["story_summary"] = story_summary

    event_summary = clean_text(
        decision.get("event_summary"),
        350,
    ) or f"{player['name']} attempted: {player_action}"

    game["turn"] += 1
    game["current_scene"] = narration

    game["recent_events"].append({
        "turn": game["turn"],
        "player_action": player_action,
        "hidden_outcome": hidden_outcome,
        "dice_used": dice_used,
        "dice_roll": dice_roll,
        "hp_change": hp_change,
        "items_added": items_added,
        "items_removed": items_removed,
        "summary": event_summary,
    })

    game["recent_events"] = game["recent_events"][-12:]
    save_game(game)

    return {
        "narration": narration,
        "hp_change": hp_change,
        "items_added": items_added,
        "items_removed": items_removed,
    }


def public_state(
    game: dict[str, Any],
) -> dict[str, Any]:
    player = game["player"]
    world = game["world"]

    return {
        "campaign_title": game["campaign_title"],
        "genre": game["genre"],
        "theme": game["theme"],
        "player": player["name"],
        "player_class": player["class"],
        "hp": player["hp"],
        "max_hp": player["max_hp"],
        "inventory": player["inventory"],
        "item_states": game["item_states"],
        "location": world["location"],
        "time": world["time"],
        "weather": world["weather"],
        "main_quest": game["main_quest"],
        "current_objective": game["current_objective"],
        "player_condition": game["player_condition"],
        "active_dangers": game["active_dangers"],
        "turn": game["turn"],
        "current_scene": game["current_scene"],
        "map_url": game.get("map_url", ""),
        "map_available": bool(game.get("map_url")),
    }


@app.route("/")
def home():
    get_visitor_id()
    return render_template("index.html")


@app.route("/api/state", methods=["GET"])
def state():
    game = get_game()

    if not game:
        return jsonify({"exists": False})

    return jsonify({
        "exists": True,
        "state": public_state(game),
    })


@app.route("/api/new-game", methods=["POST"])
def new_game():
    try:
        campaign, usage, map_error = generate_campaign()
        save_game(campaign)

        return jsonify({
            "message": "Adventure created.",
            "state": public_state(campaign),
            "usage": usage,
            "text_model": TEXT_MODEL,
            "image_model": IMAGE_MODEL,
            "map_error": map_error,
        })

    except urllib.error.HTTPError as error:
        body = error.read().decode(
            "utf-8",
            errors="replace",
        )

        print("\nMeshAPI HTTP error:", error.code)
        print(body)

        return jsonify({
            "error": f"MeshAPI returned HTTP {error.code}."
        }), 502

    except Exception as error:
        print(
            "\nCampaign generation error:",
            type(error).__name__,
            str(error),
        )

        return jsonify({
            "error": (
                "The world could not be generated. "
                "Please try again."
            )
        }), 500


@app.route("/api/action", methods=["POST"])
def action():
    game = get_game()

    if not game:
        return jsonify({
            "error": "Begin an adventure first."
        }), 400

    body = request.get_json(silent=True) or {}

    player_action = clean_text(
        body.get("action"),
        700,
    )

    if not player_action:
        return jsonify({
            "error": "Describe what your character does."
        }), 400

    if game["player"]["hp"] <= 0:
        return jsonify({
            "error": (
                "This character cannot continue. "
                "Begin a new adventure."
            )
        }), 400

    try:
        decision, usage = call_game_master(
            game,
            player_action,
        )

        result = apply_ai_decision(
            game,
            decision,
            player_action,
        )

        return jsonify({
            **result,
            "state": public_state(game),
            "usage": usage,
            "model": TEXT_MODEL,
        })

    except urllib.error.HTTPError as error:
        body = error.read().decode(
            "utf-8",
            errors="replace",
        )

        print("\nMeshAPI HTTP error:", error.code)
        print(body)

        return jsonify({
            "error": f"MeshAPI returned HTTP {error.code}."
        }), 502

    except Exception as error:
        print(
            "\nGame Master error:",
            type(error).__name__,
            str(error),
        )

        return jsonify({
            "error": (
                "The Game Master gave an incomplete response. "
                "Try the action again."
            )
        }), 500


if __name__ == "__main__":
    app.run(
        debug=True,
        use_reloader=False,
    )
