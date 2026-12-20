# Install Forget Me

There are two ways to run Forget Me. Both run only on your computer.

- **[The Forget Me app](#the-forget-me-app-easiest)** (easiest): download one file and open it.
  Nothing else to install. For Macs with Apple silicon (M1 or later) and Windows 10 or 11 (64-bit).
- **[Docker and Git](#docker-and-git-stricter)** (stricter, takes longer): the app runs in a container
  that the operating system cuts off from the internet. Use this on an Intel Mac, on Linux, or if
  you want that extra guarantee. [PRIVACY.md](PRIVACY.md#network) explains the difference.

Either way, get your Gmail export first. The app also shows you how, in step 2.

---

## The Forget Me app (easiest)

Downloads are on the [releases page](https://github.com/medkif/forget-me/releases). Each release
has a file for Mac, a file for Windows, and `SHA256SUMS.txt`.

The app is not signed by Apple or Microsoft, because that costs money every year. So your computer
warns you the first time you open each new version. The steps below show how to open it anyway.
If you are unsure whether a download is genuine, [check it](#check-a-download) first.

### Mac (Apple silicon, macOS 11 or later)

To see which chip your Mac has, click the Apple menu  → **About This Mac**. "Apple M1", "M2", "M3"
or later is Apple silicon. On an Intel Mac, use [Docker and Git](#docker-and-git-stricter).

1. Download `forget-me-macos-apple-silicon.zip`. Safari unzips it for you. In other browsers,
   double-click the downloaded file. You now have **Forget Me**.
2. Drag **Forget Me** into your **Applications** folder.
3. Double-click **Forget Me**. macOS says it could not verify that the app is free of malware.
   Click **Done** (on older macOS: **OK** or **Cancel**).
4. Open the Apple menu  → **System Settings** → **Privacy & Security**. Scroll down to
   **Security**. It says "Forget Me" was blocked. Click **Open Anyway**, then enter your Mac
   password.
5. Click **Open Anyway** once more in the window that appears.

   On macOS 14 or earlier you can instead right-click **Forget Me**, choose **Open**, then **Open**.

Forget Me opens in your web browser. It has no window and no Dock icon of its own: the browser
tab is the app.

### Windows 10 or 11 (64-bit)

1. Download `forget-me-windows-x64.exe`. If the browser says the file is not commonly downloaded,
   choose **Keep** (in Edge: **…** → **Keep** → **Show more** → **Keep anyway**).
2. Double-click the file. If Windows says "Windows protected your PC", click **More info**, then
   **Run anyway**.
3. The first start takes a few seconds. Then Forget Me opens in your web browser. It has no
   window of its own: the browser tab is the app.

You can move the file anywhere, for example to your Desktop or Documents folder.

If Windows says **Smart App Control** blocked the app, Windows does not let you open unsigned apps
while Smart App Control is on. Use [Docker and Git](#docker-and-git-stricter) instead. Some
antivirus programs also warn about unsigned apps. [Check the download](#check-a-download) before
you allow it.

### Using the app

- Open Forget Me and use the browser tab it opens. If you open Forget Me again while it is
  running, it brings that tab back instead of starting a second copy.
- To stop it, click **Quit Forget Me** at the bottom left of the page. If you just close the tab,
  Forget Me stops by itself after 30 minutes. It never stops while it is reading your file.
- Your decisions are saved as you go, in a folder on this computer:
  - Mac: `~/Library/Application Support/Forget Me` (in Finder: **Go** → **Go to Folder…**)
  - Windows: `%LOCALAPPDATA%\Forget Me` (paste it into the File Explorer address bar)

  When you open Forget Me again, choose your export again in step 3. Your decisions are still there.
- **A new version**: download it and replace the old app. Your decisions stay in the folder above.
  The unsigned-app warning appears once more for each new version.
- **Remove Forget Me**: delete the app, then delete the folder above to remove your decisions.
- **If nothing happens** when you open it: wait ten seconds, then open it again. If Forget Me cannot
  start, it opens a short text file, `startup-error.txt`, that says why.

### Check a download

Each release has a file called `SHA256SUMS.txt` with a fingerprint of each download. Compare it
with the fingerprint of the file you downloaded:

- Mac: open **Terminal** and run `shasum -a 256 ~/Downloads/forget-me-macos-apple-silicon.zip`
- Windows: open **PowerShell** and run `Get-FileHash $HOME\Downloads\forget-me-windows-x64.exe`

The long string of letters and numbers must match the line for that file in `SHA256SUMS.txt`.
If it does not, delete the download. With the GitHub command-line tool you can also check that the
file was built by this project: `gh attestation verify <file> --repo medkif/forget-me`.

---

## Docker and Git (stricter)

This guide is for people who have never used Docker or Git. You install two free programs,
then run Forget Me with a few copy-and-paste commands. It takes about 30 to 60 minutes the
first time, most of it waiting for downloads.

You only do this once. After that, starting Forget Me takes one command.

**Before you begin:**

- Get your Gmail export first (see the README, "Before you start: get your export"). Keep it
  wherever it is. You will choose it in the browser later.
- You need an administrator account on your computer. If you are not sure, ask whoever set
  up the computer.
- You need an internet connection for the installation. Once it is installed, Forget Me
  runs with no internet connection at all.

Pick your system: [macOS](#docker-on-macos) or [Windows](#docker-on-windows).

---

### Docker on macOS

#### 1. Install Docker Desktop

1. Go to <https://www.docker.com/products/docker-desktop/> and click **Download for Mac**.
   - If you are not sure which chip your Mac has, click the Apple menu  → **About This Mac**.
     "Apple M1", "M2", "M3" or later means **Apple silicon**. "Intel" means **Intel chip**.
     Choose the matching download.
2. Open the downloaded file (`Docker.dmg`). Drag the **Docker** icon into **Applications**.
3. Open **Applications** and double-click **Docker**. Click **Open** if macOS asks whether
   you trust it.
4. Enter your Mac password if asked. Accept the terms.
5. Docker may ask you to sign in or create a free account. You can skip this for personal
   use if the option is offered. Docker Desktop is free for personal use. Larger
   organisations may need a paid plan.
6. Wait until the whale icon in the menu bar stops animating and says **Docker Desktop is
   running**. Docker must stay running whenever you use Forget Me.

#### 2. Check that Git is installed

Git often comes with macOS already. To check:

1. Open **Terminal**: press `Cmd + Space`, type `Terminal`, press Enter.
2. Type this and press Enter:

   ```sh
   git --version
   ```

3. If you see a version number such as `git version 2.x`, Git is installed. Go on to the
   next part of this section, "Check that Docker works".
4. If a pop-up offers to install **Command Line Tools**, click **Install** and wait. Then run
   `git --version` again.
5. If that does not work, download Git from <https://git-scm.com/downloads>, open the
   installer and accept the defaults.

#### 3. Check that Docker works

In the same Terminal window, run:

```sh
docker compose version
```

You should see a line starting with `Docker Compose version`. If you see "command not found",
or an error that says Docker is not running, open Docker Desktop, wait for it to say it is
running, and try again.

#### 4. Start Forget Me

Still in Terminal, run these three lines one at a time. Each line ends with Enter.

```sh
git clone https://github.com/medkif/forget-me.git
cd forget-me
docker compose up --build
```

The first start downloads and builds the app, which can take several minutes. When it is
ready, Terminal shows a line starting with `http://127.0.0.1:8765/?t=`. Copy that whole line,
paste it into your browser and press Enter.

Keep the Terminal window open while you use Forget Me. To stop it, press `Ctrl + C` in that
window.

Continue with the README from "Run it with Docker".

---

### Docker on Windows

#### 1. Turn on WSL 2

Docker Desktop on Windows runs on WSL 2, a built-in Windows feature.

1. Click the Start button, type `PowerShell`, right-click **Windows PowerShell** and choose
   **Run as administrator**. Click **Yes**.
2. Type this and press Enter:

   ```powershell
   wsl --install
   ```

3. When it finishes, **restart the computer**.
4. After the restart, a window called Ubuntu may open and ask for a username and password.
   That is a separate Linux account that Windows installs for WSL. You can close that window.
   Docker does not need you to use it.

If `wsl --install` reports that WSL is already installed, go on to the next step.

#### 2. Install Docker Desktop

1. Go to <https://www.docker.com/products/docker-desktop/> and click **Download for Windows**.
2. Open the downloaded file (`Docker Desktop Installer.exe`) and follow the installer. Keep
   the option **Use WSL 2 instead of Hyper-V** ticked if it is shown.
3. Restart the computer if the installer asks you to.
4. Open **Docker Desktop** from the Start menu. Accept the terms.
5. Docker may ask you to sign in or create a free account. You can skip this for personal
   use if the option is offered. Docker Desktop is free for personal use. Larger
   organisations may need a paid plan.
6. Wait until Docker Desktop shows **Engine running** at the bottom left. Docker must stay
   running whenever you use Forget Me.

#### 3. Install Git

1. Go to <https://git-scm.com/download/win>. The download starts by itself.
2. Open the installer and click **Next** through each screen. The default choices are fine.
3. Finish the installer.

#### 4. Check that Git and Docker work

1. Open **PowerShell** from the Start menu (no need for administrator).
2. Type each of these and press Enter:

   ```powershell
   git --version
   docker compose version
   ```

3. You should see `git version 2.x` and `Docker Compose version`. If Docker is not found, make
   sure Docker Desktop is open and says **Engine running**, then try again.

#### 5. Start Forget Me

In PowerShell, run these three lines one at a time:

```powershell
git clone https://github.com/medkif/forget-me.git
cd forget-me
docker compose up --build
```

The first start downloads and builds the app, which can take several minutes. When it is
ready, PowerShell shows a line starting with `http://127.0.0.1:8765/?t=`. Copy that whole
line, paste it into your browser and press Enter.

Keep the PowerShell window open while you use Forget Me. To stop it, press `Ctrl + C` in that
window.

Continue with the README from "Run it with Docker".

---

### No Git? Download the ZIP instead

If you cannot install Git, open <https://github.com/medkif/forget-me>, click the green
**Code** button, then **Download ZIP**. Unzip it, open a terminal in the unzipped folder
(on Windows, open PowerShell there from the folder's address bar), and run only the last
command from the steps above:

```
docker compose up --build
```

### Every time after the first

1. Open Docker Desktop and wait until it is running.
2. Open Terminal (macOS) or PowerShell (Windows) in the `forget-me` folder.
3. Run `docker compose up`.
4. Open the `http://127.0.0.1:8765/?t=...` line it prints.

### When something goes wrong

- **"Cannot connect to the Docker daemon" or "docker: command not found"**: Docker Desktop is
  not running. Open it and wait for "running".
- **The browser page does not open**: copy the whole `http://127.0.0.1:8765/?t=...` line from
  the terminal again. The token after `?t=` is needed.
- **Something failed while building, and the message mentions a network or download error**:
  check your internet connection and run `docker compose up --build` again.
- **Anything else**: keep the error text from the terminal and ask the person who gave you
  this app. Do not paste it anywhere that is not private, because it can show folder names.

### What runs on your computer

Forget Me runs in two containers on your computer, with no route to the internet. It reads
only email headers from your export and stores your decisions on this computer. See
[PRIVACY.md](PRIVACY.md) for details.
