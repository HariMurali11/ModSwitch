# Adding games

## Easiest: Find my games
Click **Find my games**, search for the name, then **Add this game**. It detects installed Steam, Epic Games, GOG Galaxy, Xbox / Game Pass, EA App / Origin, Ubisoft Connect, and Battle.net games.

## Any other game (GOG, standalone, etc.)
1. Click **New game…** and type the name.
2. Click **Game folder…** and pick the folder that holds the game's .exe (or the folder the mod instructions name).
3. Click **Add mod…**, select the mod, and use **Install into…** if its instructions name a subfolder.
4. Switch it **On**, then click **Apply to game**.

## Optional: set a default folder for a game
Create `custom_games.json` next to `ModSwitch.exe` (or `mod_manager.py`) (in the main ModSwitch folder):

```json
[
  {"name": "My Favourite Game", "into": "Mods", "keep": true}
]
```

- `name`: exactly as shown in the manager.
- `into`: subfolder for mods ("" for the main folder). Use forward slashes.
- `keep`: true if each mod must stay in its own folder.

Separate several games with commas. The default applies when the game is first added.

## Safety
Back up saves first. Don't mod online or anti-cheat games. Click **Restore original** before a game update.
