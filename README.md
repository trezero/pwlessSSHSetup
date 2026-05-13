# Passwordless SSH Setup

> Configure key-based SSH from **Windows** to any **Linux**, **macOS**, or **Windows** host in a single command.

No manual `ssh-keygen`, no `ssh-copy-id`, no fiddling with `authorized_keys` permissions. Fill in a `.env` file and run the script — it handles everything.

---

## Features

- Auto-generates an Ed25519 key pair if you don't have one
- Connects once with your password to install the public key via SFTP
- Auto-detects the remote OS (Linux, macOS, Windows)
- Handles Windows Administrator accounts correctly (`administrators_authorized_keys` + required ACLs)
- Verifies the passwordless connection before declaring success
- Optionally clears the password from `.env` when done

---

## Prerequisites

| Requirement | How to check / install |
|---|---|
| Python 3.8+ | `python --version` |
| pip | bundled with Python |
| ssh-keygen | Install [Git for Windows](https://git-scm.com/download/win) or the OpenSSH Client feature |
| OpenSSH Server on the **target** | See [platform notes](#platform-notes) below |

---

## Quick start

```bash
# Clone
git clone https://github.com/trezero/pwlessSSHSetup.git
cd pwlessSSHSetup

# Install dependencies
pip install -r requirements.txt

# Configure
copy .env.example .env
# Edit .env with your target's IP, username, and password

# Run
python setup_ssh.py
```

---

## Configuration

Copy `.env.example` to `.env` and fill in your target details:

```env
TARGET_NAME=MyServer          # Friendly label (optional)
TARGET_IP=192.168.1.100       # IP address or hostname
TARGET_PORT=22                # SSH port (default: 22)
TARGET_USER=myusername        # SSH username on the remote host
TARGET_PASSWORD=yourpassword  # Used once to install the key, then can be cleared
```

> **`.env` is listed in `.gitignore` and will never be committed or pushed.**
> After a successful setup the tool prompts you to clear the password entry.

---

## Example output

```
====================================================
          Passwordless SSH Setup
====================================================

Target  : MyServer
Address : 192.168.1.100:22
User    : admin

Using existing local key: C:\Users\you\.ssh\id_ed25519
Public key (id_ed25519.pub): ssh-ed25519 AAAAC3NzaC1lZDI1...

Connecting to 192.168.1.100:22 with password...
  Connected.

Detecting remote OS...
  Detected: windows

Installing public key on remote system...
  'admin' is an Administrator -> C:\ProgramData\ssh\administrators_authorized_keys
  Key written to C:\ProgramData\ssh\administrators_authorized_keys
  Setting required ACLs on administrators_authorized_keys...
  File permissions set correctly (SYSTEM + Administrators only).

Testing passwordless connection -> admin@192.168.1.100:22 ...
  SUCCESS - passwordless SSH is working!

Remove TARGET_PASSWORD from .env for security? [y/N]: y
  TARGET_PASSWORD cleared in .env

Done.
```

---

## Platform notes

### Linux / macOS targets

Works out of the box. The tool writes to `~/.ssh/authorized_keys` over SFTP and sets `700` / `600` permissions automatically.

Confirm the remote `sshd_config` allows public key auth (enabled by default on most distros):

```
PubkeyAuthentication yes
```

### Windows targets

The remote machine must have **OpenSSH Server** installed and running.

**Install on the remote machine (run as Administrator):**

```powershell
Add-WindowsCapability -Online -Name OpenSSH.Server~~~~0.0.1.0
Start-Service sshd
Set-Service -Name sshd -StartupType Automatic
```

Windows OpenSSH uses different key file paths depending on whether the account is in the Administrators group:

| Account type | Authorized keys location |
|---|---|
| Standard user | `C:\Users\<username>\.ssh\authorized_keys` |
| Administrator | `C:\ProgramData\ssh\administrators_authorized_keys` |

The tool detects which path applies and sets the required ACLs automatically. If the ACL step fails, run this on the remote machine:

```cmd
icacls "C:\ProgramData\ssh\administrators_authorized_keys" ^
  /inheritance:r ^
  /grant "SYSTEM:(F)" ^
  /grant "BUILTIN\Administrators:(F)"
```

Also verify `%PROGRAMDATA%\ssh\sshd_config` contains:

```
PubkeyAuthentication yes
AuthorizedKeysFile __PROGRAMDATA__/ssh/administrators_authorized_keys
```

---

## Troubleshooting

**Authentication failed on initial connect**
- Re-check `TARGET_USER` and `TARGET_PASSWORD` in `.env`
- Confirm the account is not locked or disabled on the remote host

**Passwordless test fails after key installation**
- Windows: confirm `sshd` is running — `Get-Service sshd`
- Windows: restart after any `sshd_config` change — `Restart-Service sshd`
- Linux/macOS: check `sshd` logs — `journalctl -u ssh` or `/var/log/auth.log`
- Try connecting manually to see the raw error:
  ```bash
  ssh -i "%USERPROFILE%\.ssh\id_ed25519" user@host -p 22 -v
  ```

**`ssh-keygen` not found**

Enable the OpenSSH Client Windows feature:

```powershell
Add-WindowsCapability -Online -Name OpenSSH.Client~~~~0.0.1.0
```

Or install [Git for Windows](https://git-scm.com/download/win), which bundles `ssh-keygen`.

---

## Security

- `.env` is **gitignored** — credentials never leave your machine via git
- The password is used only for the initial SFTP session; clear it afterward
- Keys are Ed25519 by default (modern elliptic-curve, no weak RSA parameters)
- The tool appends to `authorized_keys` rather than overwriting, preserving existing keys
- Re-running is safe — duplicate key entries are detected and skipped

---

## License

MIT
