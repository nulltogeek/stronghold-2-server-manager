# Stronghold 2 Host Manager

Run a Stronghold 2 game client on a Linux Docker host and control it from a browser.
Start, stop, and restart the game from the dashboard. The browser game screen
lets you operate the game's menus with a mouse and keyboard.

## Multiplayer compatibility

The Persian v1.0 build from [MagBaazi](https://www.magbaazi.ir/166/stronghold-2/)
starts under Wine. Its **Multiplayer** menu opens the legacy GameSpy lobby
and reports that online support is unavailable. A LAN lobby could not be
created with this build. The retail v1.2 update asked for Disc 2 during
testing.

Use a game build with working multiplayer on the Linux host and both
Windows 11 PCs. If the build supports LAN, put all three machines on the same
LAN or a bridged VPN that carries LAN discovery traffic. The Linux client
takes a player slot, so choose a map with room for the host and both players.
[Firefly's disc edition support page](https://firefly-studios.helpshift.com/hc/en/10-stronghold-2/faq/358-disc-version-only---stronghold-2-and-stronghold-legends-multiplayer-problems/)
covers GameRanger on Windows.

### ModernDL v1.2 LAN options

Select **Allow computer lords** before **Start game**. Under **Multiplayer →
Local Network**, host a lobby on a map with enough slots. The crossed sword and
shield in the lobby opens the lord picker. This option uses a temporary copy
of the supported ModernDL executable for the Linux host. The installed game
files stay mounted read-only. Guests can use their regular ModernDL v1.2
installation.

During a match, **LAN speed diagnostics** samples the Linux host's simulation
and network counters for 30 seconds. Raising the host scheduler to 60 in a LAN
test with a stock guest left the shared simulation pacing near the stock
baseline. Shared speed and the v7 last-team-standing rule rely on changes in
the participants' game clients.

## Start the manager on Linux

1. Use an x86-64 Linux host with Docker Engine and Docker Compose. Put your
   installed game directory at `./game-files`, with `Stronghold2.exe` and
   the game's data files at the top level. You can also set `GAME_FILES` to
   an absolute path in `.env`. The container runs as UID 1000 and needs read
   access to those files and traversal access to their directories. Game files
   stay on your host. The Docker image contains the manager and Wine.
2. Create a `.env` file in the repository. Set `ADMIN_PASSWORD` to a password
   of at least 12 characters.

   ```dotenv
   ADMIN_PASSWORD='replace-with-your-password'
   ```

3. Build and start the manager.

   ```sh
   docker compose up -d --build
   ```

4. From Windows PowerShell, forward the manager's loopback port over SSH.
   Keep the terminal open. Open `http://127.0.0.1:8082` in your browser and
   sign in as `admin`.

   ```powershell
   ssh -N -L 8082:127.0.0.1:8082 user@linux-host
   ```

5. Click **Start game**. The first start initializes the Wine profile. If
   the graphics dialog appears, select **Low** and click **Play**.

Wine settings and saved data written to the Wine profile persist in the
`stronghold-state` Compose volume. Game output appears in the dashboard and
manager startup output is available with `docker compose logs stronghold`.

Compose uses host networking on Linux so the game can send and receive LAN
discovery traffic on the host's network when the game build supports it. The
SSH tunnel carries the dashboard only.

## Run without dashboard sign-in

Set `MANAGER_AUTH=disabled` in the manager container environment when access is
restricted by a trusted network or reverse proxy. Anyone who can reach the
manager can operate the game. The Compose setup above uses password
authentication by default.

## Extract the Persian installer on Linux

For the Persian archive, extract the three installer files with UnRAR and
unpack the installed game directory with `innoextract`.

```sh
unrar e Stronghold_2_Farsi_www.MaGBazi.ir.rar 'Stronghold_2_Farsi_www.MaGBazi.ir/setup*' installer/
innoextract --extract --output-dir extracted installer/setup.exe
mv extracted/app game-files
```

Enter the archive password shown on the download page when prompted.
