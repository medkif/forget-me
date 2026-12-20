Forget Me lists the companies that hold your personal data, from your Gmail export. It runs only on your computer.

Your computer warns you the first time you open it, because the app is not signed by Apple or Microsoft. Here is how to open it.

### Mac (Apple silicon: M1 or later)

1. Download `forget-me-macos-apple-silicon.zip` below. If it is not unzipped for you, double-click it.
2. Drag **Forget Me** into your **Applications** folder, then double-click it there.
3. macOS blocks it with a warning. Click **Done**, not **Move to Trash**.
4. Open the Apple menu → **System Settings** → **Privacy & Security** and scroll down to **Security**. Next to the message that "Forget Me" was blocked, click **Open Anyway**. If it is not there, double-click the app again and look straight away.
5. Enter your Mac password, and click **Open Anyway** again if asked.

On an Intel Mac, use the [Docker setup](https://github.com/medkif/forget-me/blob/main/INSTALL.md#docker-and-git-stricter) instead.

### Windows 10 or 11 (64-bit)

1. Download `forget-me-windows-x64.exe` below. If the browser says the file is not commonly downloaded, choose to keep it.
2. Double-click it. If Windows shows "Windows protected your PC", click **More info**, then **Run anyway**.

### After that

Forget Me opens in your web browser; it has no window of its own. To stop it, click **Quit Forget Me** on the page. You need a Gmail export from Google Takeout, which can take hours or days to arrive. The app shows you how to ask for it.

More help is in [INSTALL.md](https://github.com/medkif/forget-me/blob/main/INSTALL.md). To check a download, compare it with `SHA256SUMS.txt`, or run `gh attestation verify <file> --repo medkif/forget-me`.
