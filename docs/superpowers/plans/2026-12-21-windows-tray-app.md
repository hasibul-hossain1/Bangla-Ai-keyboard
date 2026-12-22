# Windows Tray App Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Windows er jekono app e Banglish type kore Bangla lekha, popup e offline candidate ar Claude er suggestion soho.

**Architecture:** Ekta "input thread" shob typing er malik: keyboard/mouse hook, timer ar composer oi ek thread ei chole, tai kono lock lage na. Tkinter main thread e popup aanke; UI Automation (caret, context, password) ar Claude request nijer nijer thread e, uttor `post()` diye input thread e ferot ashe. Typing er niyom pure Python `composer.py` te, tai Windows charai test hoy.

**Tech Stack:** Python 3.15 (3.10+), ctypes (user32), Tkinter, comtypes (UI Automation), pystray + Pillow, anthropic 1.x, unittest, PyInstaller.

**Spec:** `docs/superpowers/specs/2026-12-21-windows-tray-app-design.md`

## Global Constraints

- `bangla_ai/engine.py` ar `bangla_ai/app.py` e haat deya hobe na. Linux er behaviour bodlabe na.
- `anthropic>=1.17,<2`; onno package `requirements-windows.txt` e. Shob test: `.venv/Scripts/python -m unittest discover -s tests -t .`
- Hook er callback e network, disk ba Tk call na. Input thread e shudhu chhoto kaj.
- Type kora lekha ba API key kokhono log e na.
- Code, comment, docstring English e; user ja dekhe ta Banglish/Bangla te (ager code er moto).
- User na bola porjonto commit ba push na. Task er sheshe commit er bodole shob test chalano.
- Je test er jonno window samne lage, seta shudhu nijer test window samne thakle key pathabe, noile theme jabe.

## Review Focus

1. App duibar chalu kora: duita hook e protita letter duibar ashbe. Ditiyo copy nije bondho hobe (Task 8).
2. Composing cholakalin nije theke onno window samne asha: word harabe na, popup e thakbe (Task 4).
3. Key thik kintu account e credit nei: popup e "API credit sesh" (Task 2).
4. `Ctrl+Alt+B` onno program niye rekhechhe: chup kore thakbe na, tray message dibe (Task 8).
5. Screen er niche ba dan dhare type kora: popup puro dekha jabe (Task 6).

---

### Task 1: Windows path ar API key

**Files:** Modify `bangla_ai/config.py`, `bangla_ai/keystore.py`, `bangla_ai/__main__.py`, `tests/test_userdict.py`; Create `bangla_ai/windows/__init__.py`, `bangla_ai/windows/credentials.py`; Test `tests/test_windows_storage.py`

**Interfaces — Produces:**
- `config.CONFIG_DIR` = `%APPDATA%\bangla-ai-ime`; `DATA_DIR` = `CACHE_DIR` = `%LOCALAPPDATA%\bangla-ai-ime`; shudhu Windows e `DEFAULTS["toggle_hotkey"] = "ctrl+alt+b"`.
- `credentials.read(target) -> str | None`, `write(target, user, secret) -> None`, `delete(target) -> bool`
- `keystore.load_api_key() / store_api_key(key) -> str / clear_api_key()` ager moto; Windows e target `BanglaAI/anthropic-api-key`.

- [x] Test (Windows charai skip): write→read ek i lekha dey (`"sk-ant-পরীক্ষা"`), delete er por `None`, na thakle delete `False`. Test target `BanglaAI/unit-test`, `addCleanup` e delete.
- [x] Test: subprocess e `APPDATA`/`LOCALAPPDATA` bodle `CONFIG_DIR`, `DATA_DIR` thik jaygay; `toggle_hotkey` DEFAULTS e ache. `import bangla_ai.keystore` `gi` charai chole.
- [x] Fail dekha, tarpor lekha: ctypes `CredReadW`/`CredWriteW`/`CredDeleteW`/`CredFree`, `CRED_TYPE_GENERIC`, `CRED_PERSIST_LOCAL_MACHINE`, blob UTF-16-LE. `keystore.py` te Linux er ongsho `if sys.platform != "win32"` er moddhe eki thakbe.
- [x] `__main__.py`: `--set-key` er sheshe Windows e "app ta cholte thakle abar chalu korun". `test_userdict.py` er `0o600` check Windows e na.
- [x] Shob test pass.

### Task 2: Claude layer Windows e

**Files:** Modify `bangla_ai/claude.py`, `tests/test_claude.py`; Create `bangla_ai/windows/suggester.py`; Test `tests/test_windows_suggester.py`

**Interfaces**
- Consumes: `keystore.load_api_key()`.
- Produces: `Suggester` e tinta seam, default behaviour eki: `_call_back(callback, result)` (GLib idle), `_params(context, roman) -> dict`, `_error_status(error) -> (seconds, status)` (default `(10, "error")`).
- `WindowsSuggester(config, post, thinking=True)`; `post(fn)` input thread er; `.key_changed()` client, backoff ar status muche dey; notun status `"no-credit"`.

- [x] `tests/test_claude.py`: GLib na thakle queue diye uttor newa ekta subclass, jate 14 ta test i Windows e chole; Linux e ager moto GLib.
- [x] Test: `thinking=False` ar Haiku → body te `{"thinking": {"type": "disabled"}}`; `thinking=True`, ba `claude-opus-5-5` → `thinking` nei.
- [x] Test: 400 + "Your credit balance is too low to access the Anthropic API..." → status `"no-credit"`, backoff ≥ 55 s; onno 400 → `"error"`.
- [x] Test: `key_changed()` er por `status is None` ar sathe sathe notun request jay. Uttor `post` diyei ashe.
- [x] Fail dekha, lekha, shob test pass.

### Task 3: Claude er speed mapa

**Files:** Create `tools/claude_speed_test.py`

**Interfaces — Consumes:** `WindowsSuggester._params`, `keystore.load_api_key`, `claude._clean`.

- [x] 30 ta Banglish word (context, roman, thik uttor gulo) er list; duibhabe (`thinking=True/False`) palta palti, ek i client, `max_retries=0`. Prothom request (connection khola) alada, hishabe na.
- [x] Print: protita bhabe moddhom ar 90% er somoy, prothom word koyta thik, gorhe input/output token, mot khoroch ($0.10/$0.50 per MTok). Key na thakle: ki command chalate hobe. Key ba error er bhetore key kokhono print na.
- [ ] **User key set korar por** chalano. Niyom spec er moto: on e ≤ ~1 s hole kichu bodlabe na; na hole off, jodi thik word na kome; duitai dhire hole user ke jiggesh. Windows er `request_timeout_seconds` o ei mapa theke.

### Task 4: Composer

**Files:** Create `bangla_ai/windows/composer.py`; Test `tests/test_composer.py` (shob OS e chole)

**Interfaces**
- Consumes: `Dictionary.candidates`, `UserDict.exact/completions/learn`, `context.before_cursor`, `phonetic`.
- Produces:
```python
class Key(NamedTuple):   name: str; char: str = ""
# name: "char" (space o), "digit" (upor er 1-9), "backspace", "enter", "tab", "escape",
#       "up", "down", "pageup", "pagedown", "other"
class Reply(NamedTuple): swallow: bool; text: str = ""      # text age app e jabe
class View(NamedTuple):  roman: str = ""; rows: tuple = (); selected: int = 0
                         ghost: str = ""; note: str = ""; page: tuple = (1, 1)   # rows: ((word, is_claude), ...)
class Composer:
    def __init__(self, config, dictionary, userdict, host)
    def key(self, key, shortcut=False, moved=False) -> Reply
    def modifier(self) -> Reply      # Ctrl/Alt/Win chapa
    def click(self) -> Reply         # popup er baire click
    def pick(self, row) -> Reply     # popup er row te click
    def accept(self) -> Reply        # ghost line e click
    def finish(self) -> Reply        # Bangla off
    def password(self) -> Reply      # password field: Latin letter i ferot
    def left(self) -> None           # nije theke onno window
    def set_option(self, name, value) -> None
```
- `host`: `later(ms, fn) -> id`, `cancel(id)`, `look(callback(before: str | None))`, `ask(context, roman, callback) -> bool`, `show(view)`, `learned()`, `status`.

- [x] Test, `FakeHost` diye (timer haate chalano), protita `engine.py` er niyom:
  - `ami` + space → `Reply(True, "আমি ")`; `bhalo` + `2` → `"ভাল"`; ↓ + space → ditiyo word; `Tak` → `টাক` age.
  - Esc → Latin `"ami"`; Backspace shesh letter e popup bondho; `.` → `"আমি।"`; number er por `.` → app er nijer; `du:kho` → `দুঃখ`.
  - Enter/arrow composing e → `Reply(False, "আমি")`; idle letter chhara shob key app e jay.
  - 9 er beshi candidate: PgDn, page `(2, n)`, number oi page er.
- [x] Test, Claude: 300 ms por `look` tarpor `ask("আমি ", "bhalo")`; uttor e Claude er prothom word selected, `✦` row; age shekha word selected thakle Claude bodlay na; ↓ er por selection bodlay na; notun key er por purono uttor bad; `claude_enabled=False` e kono `look`/`ask` na. `note`: opekkhay `✦ …`, `status` "no-key", "auth", "no-credit", "rate-limit", "offline", "error" er protitar alada lekha.
- [x] Test, ghost: Tab → word + ghost; Tab ghost charai → `Reply(False, word)`; Esc shudhu ghost bad dey; ghost `" আছি"` te space → baki ta thake; onno key te chole jay; Bangla na thakle porer kotha chawa hoy na.
- [x] Test, word na harano: `modifier()`, `click()`, `finish()` → selected word; `left()` er por view e word ache, space e bose; `password()` → `"ami"`, kichu shekhe na; `moved=True` e purono context jay na.
- [x] Fail dekha, lekha, shob test pass.

### Task 5: Key, lekha pathano ar input thread

**Files:** Create `bangla_ai/windows/win32.py`, `keys.py`, `sender.py`, `hook.py`; Test `tests/test_windows_input.py`

**Interfaces — Produces:**
- `keys.read(vk, scan, shift, caps, layout) -> Key | None` (`None` = Shift, Caps, volume er moto key, chhere dite hobe); `keys.is_modifier(vk)` (Ctrl/Alt/Win); `keys.shift_held()`, `caps_on()`, `shortcut_held()`, `clicked()`; `keys.parse_hotkey(text) -> (mods, vk)`, bhul hole `ValueError`.
- `sender.type_text(text) -> None`; `sender.MARK`; `sender.events(text) -> list[INPUT]`
- `hook.InputThread(on_key, on_button, on_front)`: `on_key(vk, scan, up) -> bool`, `on_button(x, y, down) -> bool` (`True` = gila), `on_front(hwnd)`; `start()`, `stop()`, `post(fn)`, `later(ms, fn) -> int`, `cancel(id)`, `hook_keys(on)`, `hook_mouse(on)`, `set_hotkey(mods, vk, fn) -> bool`.

- [x] Test keys: A–Z shift/caps soho; `VK_OEM_PERIOD` → `.`; numpad 1 → `Key("char", "1")`, upor er 1 → `Key("digit", "1")`; Shift+1 → `!`; F5 → `other`; VK_PACKET, volume, Shift → `None`; layout Bangla holeo letter Latin.
- [x] Test hotkey: `ctrl+alt+b`, `Ctrl + F9` thik; `b`, `ctrl+`, `ctrl+xyz` → `ValueError`.
- [x] Test sender: `"ক😀"` → 6 event (down/up, surrogate soho), shob `KEYEVENTF_UNICODE` ar `MARK`.
- [x] Test InputThread: `post` onno thread theke order thik rekhe chole; `later`/`cancel`; callback e exception hole thread beche thake ar key chhere dey; `stop()` er por hook nei.
- [x] Callback: nijer `MARK` hole chhere dey; mouse move sathe sathe ferot. Mouse hook shudhu popup khola thakle. Keyboard hook 10 s por por notun kore lagano (age notun, pore purono bad).
- [x] Fail dekha, lekha, shob test pass.

### Task 6: Popup

**Files:** Create `bangla_ai/windows/popup.py`; Test `tests/test_windows_popup.py`

**Interfaces**
- Consumes: `View`.
- Produces: `place(caret, size, area) -> (x, y)`; `Ui()` (Tk root): `post(fn)` jekono thread theke, `run()`, `quit()`; `Popup(ui)`: `show(view)`, `move(caret)`, `flash(text)`, `hit(x, y) -> ("row", i) | ("ghost", 0) | ("popup", 0) | None`. `caret` = `(x, y, height)`, physical pixel.

- [x] Test `place`: shadharon e caret er niche; niche jayga na thakle upore; dan dhare screen er bhetore; screen er cheye boro hole ba-upore theke.
- [x] Test (Windows): `show` + `move` er por foreground window bodlay na; `hit` prothom row te `("row", 0)`, baire `None`; `show(View())` te `hit` `None`.
- [x] Popup `move` na pawa porjonto dekha jay na. Font "Nirmala UI", light/dark system onujayi, DPI onujayi size.
- [x] Fail dekha, lekha, shob test pass; ekta screenshot dekhe rup thik kora.

### Task 7: Focus

**Files:** Create `bangla_ai/windows/focus.py`; Test `tests/test_windows_focus.py`

**Interfaces — Produces:** `FocusInfo(password: bool | None = None, before: str | None = None, caret: tuple | None = None)`; `FocusReader(chars, read_text)`: `start()`, `look(callback)` (callback reader thread e; ekta cholte thakle shudhu shesh request thake), `stop()`.

- [x] Test (Windows), nijer Tk window: caret pawa jay; `callback` er exception e thread more na; ager look sesh hoyar age duita chaile shudhu shesh ta chole.
- [x] Niyom: caret MSAA `OBJID_CARET`, na pele `GetGUIThreadInfo`, na pele window er niche majhkhane. Control type Pane/Window hole `password=None`. Password hole lekha pora hoy na. `before` focused element er nijer range er bhetore clamp (proof er chat box er somossa). UIA timeout 300 ms.
- [x] Fail dekha, lekha, shob test pass.

### Task 8: Shob jora

**Files:** Create `bangla_ai/windows/app.py`, `bangla_ai/windows/tray.py`, `run_windows.pyw`, `tests/e2e_windows.py`; Modify `bangla_ai/__main__.py`; Test `tests/test_windows_app.py`

**Interfaces**
- Consumes: upor er shob.
- Produces: `app.run() -> int`; `App(config, dictionary, userdict, suggester, popup, focus, accepts=None)`: `composer` er `host`; `toggle()`, `set_on(bool)`; `tray.Tray(app)`; `tray.ask_for_key(ui, done)`; `python -m bangla_ai --tray`.

- [x] Test (nokol thread, popup, focus diye): password dhora porle Latin letter ferot jay, tarpor key gila hoy na, field bodlale abar chalu; password "jani na" hole ask er age 200 ms por por shorboccho 3 bar dekhe, tarpor oi window te ar opekkha na; nijer window te kichu dhore na; row te click → word, baire click → word + click app e.
- [x] Test: ditiyo copy `False` pay (named mutex); hotkey na pele `toggle` tray theke chole ar message jay.
- [x] `tests/e2e_windows.py`: alada Tk window te asol key: 3 speed e 12 word, Enter, click, double-click, nokol Claude er uttor nije theke popup e, Tab, off korle English. `--edge` dile Edge er textarea, chat box ar password o.
- [x] Tray: Bangla, Claude, porer kotha (checkmark), API key set/muchun, Settings file, Windows er sathe chalu, Bondho. Icon e "অ": on hole rongin, off hole dhushor. On/off e chhoto `flash`. Chalu hobar somoy key na thakle `ask_for_key` ashe (lekha `•••`), Cancel korle offline e chole.
- [x] Fail dekha, lekha, unit ar e2e pass.

### Task 9: Auto-start, .exe, README

**Files:** Create `bangla_ai/windows/autostart.py`, `tools/build_windows_exe.py`; Modify `README.md`, `.gitignore`; Test `tests/test_windows_storage.py`

- [x] Test: alada registry key te `autostart.set_on(True)` → `is_on()`; `False` → na; command e space thakle quote.
- [x] PyInstaller one-folder, `--noconsole`, `words.txt` soho, `dist/BanglaAI/BanglaAI.exe`. Toiri exe chaliye tray ar typing dekha.
- [x] README: Windows er install, key, shortcut, shimabaddhota (password, Avro, admin app, gray lekha nei), test.

### Task 10: Shesh jachai

- [x] Shob unit test, e2e (`--edge` soho), VS Code e haate.
- [x] Alada reviewer diye puro bodol pora, asol somossa thik kora.
- [ ] User key set korar por asol Claude diye ekbar typing.

## Kaj er somoy neya siddhanto

Bracket e: bhul hole ki hobe.

- User na bola porjonto kono commit kora hoyni; shob `windows-tray-app` branch e (ekta boro commit hobe).
- Click atke rekhe abar pathano hoy na, asol click tai jete deya hoy: nije pathale Windows 1 second atke thake.
- Word likhte likhte click, Ctrl, Alt ba Win chaple app lekha ta pora porjonto (shorboccho 0.2 second) opekkha
  (click ta ektu deri te jay).
- Onno window nije theke samne ashle word ta nijer window r jonno opekkha kore, ar oi window r lekha Claude er
  jonno pora hoy na (ferot giye ekta letter na chapa porjonto notun suggestion ashe na).
- Je lekha "bodlano jay" bole app janay na, seta pora hoy na (oi app e context shudhu ei keyboard er lekha).
- Start menu, Search ar khola menu te Bangla cholbe na (okhane Bangla lekhar upay nei).
- Popup khule 90 ms por cursor er jayga abar dekha hoy (word proti ekta barti proshno).
- App 1 pixel cursor bolle line ta 20 pixel dhora hoy (popup ektu niche boste pare).
- Settings file e bhul thakle menu theke deya option file e lekha hoy na, file ta user er jonno rekhe deya hoy.
- `UserDict.save` ke `dump` ar `write` e bhag kora hoyeche, jate disk er kaj typing atkay na (Linux o ei code
  byabohar kore; test pass).
- `.exe` bananor pore script ta seta ekbar chalay, jate antivirus er scan tokhoni shesh hoy (build e deri).
- Reviewer er 12 ta kotha i mana hoyeche. 5 nombor e word fele deyar bodole rekhe deya hoy, 7 nombor e file abar
  lekhar bodole chhere deya hoy.
