# Bangla AI: Windows tray app design

Status: user approve korechhen (2026-12-21). Proof er folafol onujayi duita jinish thik kora hoyeche, niche
"Proof e ja jana gelo" dekhun.
Jeta user nije bole ni, seta "(amar prostab)" diye chinho kora.

## Uddesho

Windows er jekono app e Banglish type kore Bangla lekha, ar lekhar somoy **Claude er suggestion** pawa,
nijer Anthropic API key diye. User er kothay Claude suggestion i main priority. Ekhonkar project shudhu
Linux (IBus) e chole.

## Goals

- Type korar sathe sathe popup e offline Bangla candidate.
- Type thamle Claude er word ar porer kotha **nije theke** popup e ashe, notun key chapte hoy na.
  Lokkho: thamar prai 1 second er moddhe (amar prostab).
- API key nirapode Windows Credential Manager e.
- Linux version ager motoi chole.

## Non-goals (prothom version e na)

- Windows er language list e keyboard hishebe add hoya.
- App er bhetore gray inline text.
- Admin hishebe chola app e type kora.
- Mac, touch keyboard, auto-update, code signing.

## Anti-goals

- Type kora letter hariye jawa ba ulto order e bosha.
- Password Claude e pathano (jotodur chena jay).
- Type kora lekha ba API key log e lekha.
- Claude slow ba offline hole typing atke jawa.

## User ja dekhben

```
┌───────────────────────────────┐
│ bhalo                         │  ja type korchen
│ ▸1  ভালো ✦                     │  selected, Space chaple bose
│  2  ভাল                        │
│  3  ভালোবাসি                    │
│ Tab ⇥  আছি, তুমি কেমন আছো       │  ভালো er porer kotha, Claude er
└───────────────────────────────┘
```

- **On/off:** `Ctrl+Alt+B`, ba tray icon er menu (amar prostab). VS Code e eta side bar er shortcut, tai
  config e bodlano jabe. App chalu hole off thake, jate password ba English lekhar somoy hothat Bangla na hoy.
- **Composing:** letter gulo app e jay na, popup e joma hoy. Word bosale tobei app e Bangla jay.
- **Key gulo README er table er moto:** Space, 1-9, ↑↓, PgUp/PgDn, Tab, Esc, Backspace, `.` → `।`.
  Mouse e candidate click o cholbe.
- **Porer kotha:** word bosanor por composing na thakleo popup e shudhu Tab line ta ashte pare.
  Tab chaple bose, onno key chaple chole jay. Popup na thakle Tab app er nijer Tab.
- **Shortcut, Alt+Tab, Win key:** composing word age bose, tarpor key ta app e jay.
- **Mouse click:** popup er baire click korle composing word ta **age nijer jaygay bose, tarpor click ta app e
  jay**. Jemon WhatsApp e shesh word er por Space na diye Send e click korle word ta shoho message jabe.
  Linux version eo onno jaygay gele word ta theke jay. (amar prostab)
- **Nije theke onno window samne ashle** (jemon kono dialog): word ta popup ei thake. Tarpor Space chaple
  jekhane cursor ache sekhane bose. Enter, Esc, Tab, arrow ba click oi window tei jay, word ta te haat pore na;
  nijer window te ferot gele word ta abar okhanei. Oi window password field hole word ta bad jay. (amar prostab)
- **Start menu, Search ar kono khola menu:** key gulo jemon ache temon jay, karon Windows okhane popup dekhay na.
- **Status:** key nei, key bhul, credit sesh, rate limit ba offline hole popup e chhoto kore lekha, typing cholte
  thake. "Credit sesh" ta notun: notun key te credit na thakle eta i prothom samne ashbe. (amar prostab)
- **Tray menu:** Bangla on/off, Claude suggestion on/off, Porer kotha on/off, API key set/muchun,
  Settings file kholo, Windows er sathe chalu, Bondho.
- **Prothom bar:** key na thakle API key er chhoto window ashe (lekha `•••` dekhay). Cancel korle
  offline e chole.

## Claude er speed ar khoroch

Anthropic er docs onujayi (2026-12-21 e dekha):

- Default model `claude-haiku-5-5` shobcheye druto. Kintu eta protita request e uttor er age "thinking" korte
  pare, ar seta nije thekei on. `claude.py` ekhon shudhu `effort: low` dey, thinking off kore na.
- Haiku 5.5 e `thinking: {"type": "disabled"}` dewa jay (effort `high` porjonto). Opus 5.5 ar Sonnet 5.5 e eta
  dile error ashe, tai eta shudhu Haiku te jabe.
- Docs er poramorsho: age `low` effort e mepe dekha, tarpor o dhire hole thinking off kora.

Tai dhap 1 e user er key diye mapa hobe: 30 ta Banglish word, thinking on ar off duibhabei, palta palti kore.
Dekha hobe moddhom somoy, shobcheye dhire 10% er somoy, ar Claude er prothom word koyta thik.

- Ekhonkar request i lokkho r moddhe thakle kichu bodlano hobe na.
- Na thakle, ar thinking off e thik word er sonkha na komle, Windows app thinking off rakhbe. Linux er request
  eki thakbe.
- Dui bhabei beshi dhire hole user ke sonkha dekhiye jiggesh kora hobe. Nije theke model bodlano hobe na.
- Ek somoy ekta request i jay, tai ekta dhire request porer gulo ke atke rakhe. `request_timeout_seconds`
  (ekhon 8) Windows e koto hobe, seta o ei mapa theke thik hobe.

**Khoroch:** Haiku 5.5 e 10 lakh input token $0.10, 10 lakh output token $0.50. Andaj: ekta request e prai 1,000
input ar 120-400 output token, mane **1,000 ta suggestion e $0.15-0.30**. Asol token dhap 1 e dekha jabe. Speed
test er 60 ta request e 5 cent er kom.

**Rate limit:** Haiku 5.5 e Start tier e minute e 4,000 request, ei app er jonno jothesto. Ekdom notun account e
limit er cheye kom thakte pare.

## Proof e ja jana gelo (2026-12-21, ei machine e)

- Hook er bhetor theke lekha pathale letter haray na, order thik thake. Dictionary lookup shorboccho 0.2 ms.
- Popup kokhono focus ney na (Tkinter diye 67 bar dekhiye mapa).
- Cursor er jayga: Edge, VS Code, Windows er EDIT ar RichEdit, shob e pawa jay (1-16 ms).
- Password field: Windows er box e sathe sathe, Edge e prothom bar "jani na" (Pane) ase, porer bar theke thik.
- Cursor er ager lekha: Edge ar RichEdit dey, purono EDIT box dey na (sekhane nijer record).
- Word likhte likhte **onno window te click** korle Tk ar Edge word er beshirbhag harato, karon ager window lekha
  ta porar agei focus chole jeto. Tai oi window "porechhi" na bola porjonto (25-65 ms) click ta dhore rakha hoy.
- Edge e page er kono message e click korle UI Automation oi message er lekha dey. Oi lekha "read-only" bola thake,
  tai shudhu bodlano jay emon lekha pora hoy.
- User er PC te Avro Keyboard cholche. Amader hook pore boshe bole age key pay, tobe Avro Bangla mode e thakle
  duita ek sathe gondogol korte pare. README te lekha thakbe.

## Constraints

- Windows 10/11. User er machine e Python 3.15.2 (64-bit) ar tkinter ache.
- `anthropic` (project er pin `>=1.17,<2`), `pystray`, `Pillow`, `comtypes`, `pyinstaller` ar egulor dependency:
  PyPI te 3.15 er 64-bit Windows build ache. Ekhono kichu install kora hoyni.
- Keyboard hook er callback druto ferot na dile Windows hook ta na janiye bad diye dey. Tai callback e network,
  disk ba UI kaj hobe na, `anthropic` load hobar por hook on hobe, ar hook bad pore gele app nije theke abar
  lagabe.
- Linux ekhane test kora jay na. Tai `engine.py`, `app.py` e haat deya hobe na.

## Approaches

| Rasta | Bhalo | Kharap |
|---|---|---|
| **Tray app + keyboard hook (user bechhechen)** | Popup jekono somoy update hoy, C++ lage na, code reuse | Password chena puro nishchit na, admin app e chole na, antivirus sondeho korte pare |
| PIME | Asol Windows input method | Key chapa charai update dekhano jay na, tai Claude er jonno C++ bodlate hoto |
| Nijer TSF input method | Shobcheye bhalo integration | C++/COM, onek boro kaj |

## Bhetorer bhag

Notun code `bangla_ai/windows/` e. Protita file er ekta kaj:

| File | Kaj |
|---|---|
| `composer.py` | Pure Python: buffer, candidate, ghost, context. Key event nei, action ferot dey. Windows API nei, tai unit test kora jay |
| `hook.py` | ctypes diye keyboard ar mouse hook, nijer thread e. Key ba click gila hobe kina druto thik kore |
| `sender.py` | `SendInput` diye Unicode lekha pathano, nijer pathano event e marker |
| `keys.py`, `win32.py` | Key er nam ar letter ber kora; shobar jonno Windows er function er shonga |
| `focus.py` | Cursor er jayga, cursor er ager lekha, password field kina (UI Automation) |
| `popup.py` | Tkinter window: shobar upore, focus ney na |
| `tray.py` | Tray icon, menu, API key window |
| `app.py` | Shob jora deya, ekta i copy cholte deya, shuru ar bondho |

`composer.py` te `engine.py` er niyom notun kore lekha hobe, share kora hobe na, karon `engine.py` IBus er sathe
jora. Khoti: porey kono niyom bodlale dui jaygay bodlate hobe.

Shared code e bodol:

- `claude.py`: `GLib.idle_add` er bodole bahir theke deya "main loop e chalao" function, na dile ager moto GLib.
  Sathe ekta option, jeta Windows app dile Haiku te thinking off hoy. "Credit sesh" er alada status.
- `keystore.py`: Windows e Credential Manager (ctypes `CredWriteW`/`CredReadW`/`CredDeleteW`), Linux e ager moto.
- `config.py`: Windows e `%APPDATA%\bangla-ai-ime` (config) ar `%LOCALAPPDATA%\bangla-ai-ime` (dictionary, log).
  Notun setting `toggle_hotkey`.
- `__main__.py`: notun `--tray`. `--set-key` ar `--clear-key` Windows eo chole.

## Ekta key er poth

1. Hook thread key pay. Bangla off thakle, password field hole, ba nijer pathano key hole chhere dey.
2. Composer sathe sathe thik kore: gila hobe na chhara hobe. Local kaj, network nei.
3. Popup update, lekha bosano ar Claude request queue te jay. Hook ferot ashe.
4. Word bosanor por je key app er pawar kotha (jemon Enter), hook tar ager muhurte Bangla lekha pathay, tarpor
   key ta chhere dey, jate order thik thake.
5. Click o tai: composing cholle hook age lekha pathay, tarpor asol click ta chhere dey. Click nije pathano hoy
   na, karon tate Windows prai 1 second atke thake ar double-click bhenge jay (proof e dekha geche).
6. Claude er uttor worker thread theke ashe. Majhkhane notun key chapa hole (generation number mele na)
   uttor bad.

## Context ar privacy

- App UI Automation e lekha dile cursor er ager shesh `context_chars` (120) character. Na dile ei keyboard
  diye type kora lekha.
- Shudhu je box e type korchen tar lekha neya hoy. Chat er moto box e browser page er onno lekha o dey (jemon
  onno manush er message), seta bad dite hobe.
- UI Automation dhire hote pare, tai eta alada thread e, timeout soho. Uttor na ashle nijer record.
- Password field (`IsPassword`) dhora porle hook shob key chhere dey, Claude e kichu jay na.
- Notun field e gele password check er uttor asha porjonto Claude e kichu pathano hoy na. App somoy moto uttor
  na dile Claude chole, noile oi app e suggestion kokhonoi ashto na (amar prostab). Tai shob password field
  dhora porbe na, README te spashto kore lekha thakbe.
- Claude off korle kichui network e jay na.

## Kaj er order

1. **Jachai:** package install, `keystore.py` er Windows ongsho, tarpor user nije `--set-key` diye key set kore.
   Claude er speed test. Hook, lekha bosano, popup ar click atkano (drag ar double-click soho) Notepad, Chrome,
   VS Code ar WhatsApp e. Ekhane kichu na chole gele user ke janiye tarpor age jawa.
2. `composer.py`, test age likhe.
3. Hook, sender, popup, tray jora: offline typing chole.
4. Claude jora: **ekhane user er main priority puron hoy**.
5. App theke context ar password check.
6. Windows er sathe chalu, PyInstaller diye `.exe`, README.

## Test

- Unit test: composer (README er protita key, ar click ba Alt+Tab e word na harano), config path, Credential
  Manager (alada test nam diye, sheshe muche).
- `tests/test_claude.py` er 14 ta test ekhon Windows e skip hoy, karon GLib lage. Bodol er por ekhaneo cholbe.
- `tests/test_userdict.py` er `0o600` check Windows e skip (ekhon ei machine e fail kore, karon Windows e oi
  permission nei).
- Nijer haate: Notepad, Chrome, VS Code, WhatsApp/Messenger, Word. Druto type kore letter harano dekha.

## Builder er upor chhara

Popup er font, rong ar size; tray icon er chhobi; thread er moddhe queue kibhabe lekha hobe.
