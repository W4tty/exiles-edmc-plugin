# The Exiles plugin for EDMC

The Exiles' own plugin for [Elite Dangerous Market Connector](https://github.com/EDCD/EDMarketConnector) (EDMC).
Run it while you play and the squad's [ops site](https://ops.theexiles.gg) knows what you did each tick, with
nothing for you to fill in. It also puts the squad's missions, its wars and who is in the game right inside EDMC.

It is for members of [The Exiles](https://theexiles.gg). It only talks to our own site, so it does nothing for
anyone else.

## What you get

- **A strip in EDMC's main window.** A dot that says whether you are connected, the squad's war with its day
  and score (the one in your system first), a nudge when that system needs an update, where we stand in the
  system you are in, the bonds and bounty vouchers you carry for us, a mark when new missions are out, and a word
  when your ship or suit needs one: low fuel, in danger, interdicted, wanted.
- **Missions.** The squad's current missions, with a card for every war: the day, the score and what is at stake.
- **My tick.** What you still have to hand in (combat bonds and bounty vouchers, and how much of it is for us),
  then what you have handed in since the last tick, sorted by the faction it was for, ours on top, with your
  squad XP beside it. Last tick shows the one before and the XP it paid. Copy puts the tick on the clipboard as
  text for Discord.
- **Squad.** Who is in the game right now, where, and what they are doing.
- **Every system's name is a link.** On Missions, My tick and Squad, a click on a system's name opens it on the
  ops site. Point at the name and a small ⧉ shows beside it: click that to copy the name for the galaxy map.
- **It leaves your keys with the game.** Click around the Exiles window while you play and every key still goes to
  the game. Moving or sizing the window hands it the keys, as with any window: one click on the game gives them
  back. Close the window with its ✕: Alt+F4 would go to the game too.
- **It follows your neutron route.** Plot a long trip on the ops site (Routes, then Neutron) while you are signed
  in. Each time you arrive at a stop of that trip, the name of the next stop is on your clipboard, ready to paste
  into the galaxy map, the strip says so, and the page ticks the stop by itself. Anywhere else your clipboard is
  left alone.
- **It counts for squad XP.** With the plugin running, your work is scored from your journal, whether or not you
  also run BGS-Tally.
- **Mining spots that record themselves.** Every spot you mine in the Rhino shows up in your Mining section on
  the ops site.
- **It works on GeForce Now.** There the game runs on NVIDIA's machine and writes no journal on your PC. Press
  **Turn on** under **GeForce Now** on the Settings tab, then close EDMC and open it again once: the plugin
  downloads your journal from Frontier through the ops site, a minute or two behind the game, into a folder EDMC
  reads, so BGS-Tally and this plugin work as usual. Your Frontier link on the ops site has to be on. When you
  play on this PC again, press **Turn off** and open EDMC again. More than one commander? Each is a Frontier account
  of its own: link each one on the ops site (Cmdr, Settings, Other commanders) and the plugin downloads the journal of
  whichever one you fly. In BGS-Tally, press **Latest BGS Tally** and untick **Show Detailed Trade** under Discord
  Options: Frontier keeps no market file, so BGS-Tally would put every sale at zero demand and leave purchases blank.

## What you need

- Elite Dangerous on PC with EDMC 6. The plugin is built and tested on Windows with EDMC 6.1.2. Linux is
  untested.
- To be a full member of The Exiles, with a sign in on the ops site.

It runs beside [BGS-Tally](https://github.com/aussig/BGS-Tally) and never touches it. Keep Tally if you like its
windows. The squad's database never counts the same thing twice.

## Install

1. Sign in on the [ops site](https://ops.theexiles.gg), open **Cmdr**, press **Settings** beside **Sign out**, and
   press **Download** on the **Exiles plugin** card. The plugin is for full members of the squad.
2. In EDMC open **File**, **Settings**, **Plugins** and press **Open Plugins Folder**.
3. Open the zip and drag the `EDMC_Exiles` folder in it into the plugins folder. It has to keep that exact name.
4. Restart EDMC. The Exiles strip shows in EDMC's main window and says **Not paired yet**.

When it is in the right place, this file exists:
`%LOCALAPPDATA%\EDMarketConnector\plugins\EDMC_Exiles\load.py`

## Pair it

Once on each PC. There is no key to copy.

1. Click **Pair** on the strip. It shows a code like `ABC-DEF`, good for ten minutes. **Copy code** puts it on
   your clipboard.
2. Sign in on the [ops site](https://ops.theexiles.gg), open **Cmdr**, press **Settings** beside **Sign out**,
   and type or paste the code into the **Exiles plugin** card.
3. A few seconds later the strip says **Connected**.

Only ever type a code that your own EDMC is showing you. A code somebody else hands you would pair their PC as
you.

Playing on two PCs? Install and pair it on both. Each PC gets its own key, and the Settings tab lists them.

## What it sends

There are no switches. Once paired, the plugin sends:

- **Your journal**, as the game writes it: jumps, dockings, missions, bounties, bonds, trades, scans and the
  rest. EDMC hands it to the plugin, and the plugin reads the journal file itself as well, so a line EDMC does
  not hand over still arrives.
- **Your status** while the game runs: where you are, your fuel, and whether you are docked, landed, in
  supercruise or on foot.
- **What EDMC knows about your commander**: cargo, materials, ship locker, ship and suit loadout, ranks,
  reputation and engineers, credits, Powerplay and your plotted route.
- **A heartbeat**: once a minute while the game runs and every five minutes while only EDMC is open, so the
  squad knows whether you are in the game. It carries your commander's name, where you are, and the versions of
  the game, EDMC and the plugin.

After every jump and every login the plugin also tells the ops site the system you arrived in, so the site can name
the next stop of a neutron trip you plotted there. It is the same system your journal names a few seconds later.

With **GeForce Now** turned on, the plugin also asks the ops site for your journal about once a minute. The site
reads it from Frontier with your own Frontier link, at most once in 45 seconds. With other commanders linked, the one
you fly is asked once a minute and the others every five minutes.

What never leaves your PC: **chat**, both what you send and what you receive, your **friends list**, and the
game's music cues. Nothing at all is gathered or sent before you pair.

It goes over HTTPS to the squad's own database behind the ops site. Signed in members can see who is in the
game, where they are and what they are doing, and the work you hand in counts on the squad's boards.

Pairing gives this PC a key of its own. It is kept in EDMC's settings, where BGS-Tally keeps its key too. If
you ever share EDMC's `config.toml` file, your key is in it, so do not post that file anywhere.

## Stop, update, remove

- **Stop for now:** close EDMC. The plugin sends nothing while EDMC is closed.
- **Update:** nothing to do. When a new version is out, the plugin downloads it from the ops site, checks that it
  was signed with the squad's release key, and puts it in place. It starts the next time EDMC starts, and you stay
  paired. To update by hand: download the zip from the Exiles plugin card again, close EDMC, copy the new
  `EDMC_Exiles` folder over the old one and start EDMC.
- **Remove:** click **Settings** on the strip, press **Remove** beside **This PC**, then **Really remove**.
  That ends this PC's key. Then close EDMC and delete the `EDMC_Exiles` folder.

## If something is off

- **Pair again** on the strip: this PC's key is no longer accepted. Click **Pair** and type the new code.
- **Offline:** the site could not be reached. Nothing is lost. Your journal lines are kept on your PC and sent
  when the connection is back.
- **No strip in EDMC:** check that the folder is named `EDMC_Exiles`, sits directly in the plugins folder and
  has `load.py` in it, then restart EDMC.
- **Anything else:** click **Settings** on the strip, press **Copy details** and paste it to a leader on Discord.
  No key is in it.

## What is in here

| File | What it does |
|---|---|
| `EDMC_Exiles/load.py` | EDMC's entry points |
| `EDMC_Exiles/exiles/core.py` | the hooks, the heartbeat, pairing and the read of the site's feed |
| `EDMC_Exiles/exiles/sender.py` | one worker thread that sends everything: batches, retries, and a spool on disk while offline |
| `EDMC_Exiles/exiles/journal.py` | the plugin's own read of the journal and Status files, for what EDMC does not hand over |
| `EDMC_Exiles/exiles/pairing.py` | pairing by code |
| `EDMC_Exiles/exiles/updater.py` | updates: checks a new version's signature and puts it in place |
| `EDMC_Exiles/exiles/gfn.py` | GeForce Now: downloads your journal from Frontier through the ops site into a folder EDMC reads |
| `EDMC_Exiles/exiles/route.py` | a neutron trip plotted on the ops site: tells the site where you arrived and gets the next stop to copy |
| `EDMC_Exiles/exiles/status.py` | which Status entries are worth sending |
| `EDMC_Exiles/exiles/state.py` | which parts of EDMC's commander state are sent, and when |
| `EDMC_Exiles/exiles/words.py` | every word the plugin shows |
| `EDMC_Exiles/exiles/ui.py` | the strip and the Exiles window |
| `EDMC_Exiles/version.txt` | the version, which the Settings tab shows too |

The plugin talks to two addresses, both ours: `ops.theexiles.gg` for pairing, missions, wars, your tick, the squad in
the game, the next stop of your neutron trip, its own updates and, with GeForce Now on, your journal from Frontier,
and `api.exdb.theexiles.gg`, where your journal goes. EDMC's own window never waits on the network.

## License

MIT. See [LICENSE](LICENSE).
