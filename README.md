# Passwordless SSH Setup

A simple CLI tool that configures passwordless SSH authentication from your **Windows machine** to any remote **Linux**, **macOS**, or **Windows** host.

---

## How it works

1. Reads your target system's details from `.env`
2. Uses or generates an Ed25519 SSH key pair on your local machine
3. Connects to the remote system with your password (once)
4. Installs your public key in the correct `authorized_keys` location
5. Verifies the passwordless connection works
6. Offers to clear the password from `.env` for ongoing security

---

## Prerequisites

| Requirement | Notes |
|---|---|
| **Python 3.8+** | `python --version` to check |
| **pip** | Comes with Python |
| **ssh-keygen** | Included with Git for Windows / OpenSSH for Windows |
| **OpenSSH Server** on the target | See platform notes below |

---

## Quick start

```bash
# 1. Clone the repo
git clone https://github.com/YOUR_USERNAME/pwlessSSHSetup.git
cd pwlessSSHSetup

# 2. Install Python dependencies
pip install -r requirements.txt

# 3. Create your config file
copy .env.example .env

# 4. Edit .env with your target details (see Configuration below)

# 5. Run the tool
python setup_ssh.py
```

---

## Configuration

Copy `.env.example` to `.env` and fill in your values:

```env
TARGET_NAME=MyServer          # Optional display label
TARGET_IP=192.168.1.100       # IP address or hostname
TARGET_PORT=22                # SSH port (default: 22)
TARGET_USER=myusername        # SSH username on the remote host
TARGET_PASSWORD=yourpassword  # Password — used once, can be cleared after setup
```

> **Security:** `.env` is listed in `.gitignore` and will never be pushed to GitHub.
> After a successful setup, the tool will ask if you want to clear the password entry.

---

## Platform notes

### Linux / macOS targets

No special configuration needed. The tool uses SFTP to write to `~/.ssh/authorized_keys` and sets the correct permissions automatically.

Make sure the remote `sshd` config allows public key auth (it does by default):
```
PubkeyAuthentication yes
```

### Windows targets

The target machine must have the **OpenSSH Server** Windows feature installed and the `sshd` service running.

**Install OpenSSH Server (run as Administrator on the remote machine):**
```powershell
Add-WindowsCapability -Online -Name OpenSSH.Server~~~~0.0.1.0
Start-Service sshd
Set-Service -Name sshd -StartupType Automatic
```

**Administrator accounts** use a shared key file rather than the per-user file. The tool handles this automatically:

| Account type | Key file location |
|---|---|
| Standard user | `C:\Users\<username>\.ssh\authorized_keys` |
| Administrator | `C:\ProgramData\ssh\administrators_authorized_keys` |

The `administrators_authorized_keys` file requires specific ACL settings (SYSTEM and Administrators only, no inherited permissions). The tool sets these automatically with `icacls`. If it fails for any reason, run this on the remote machine:

```cmd
icacls "C:\ProgramData\ssh\administrators_authorized_keys" ^
  /inheritance:r ^
  /grant "SYSTEM:(F)" ^
  /grant "BUILTIN\Administrators:(F)"
```

---

## Usage example

```
====================================================
          Passwordless SSH Setup
====================================================

Target  : WIN_AI_PC
Address : 172.16.1.230:22
User    : winadmin

Using existing local key: C:\Users\you\.ssh\id_ed25519
Public key (id_ed25519.pub): ssh-ed25519 AAAAC3NzaC1lZDI1...

Connecting to 172.16.1.230:22 with password...
  Connected.

Detecting remote OS...
  Detected: windows

Installing public key on remote system...
  'winadmin' is an Administrator → C:\ProgramData\ssh\administrators_authorized_keys
  Key written to C:\ProgramData\ssh\administrators_authorized_keys
  Setting required ACLs on administrators_authorized_keys...
  Permissions set correctly (SYSTEM + Administrators only).

Testing passwordless connection → winadmin@172.16.1.230:22 ...
  SUCCESS — passwordless SSH is working!

Remove TARGET_PASSWORD from .env for security? [y/N]: y
  TARGET_PASSWORD cleared in .env

Done.
```

---

## Troubleshooting

**Authentication failed on first connect**
- Double-check `TARGET_USER` and `TARGET_PASSWORD` in `.env`
- Ensure the user account is not locked or expired on the remote host

**Passwordless test fails after key installation (Windows)**
- Confirm `sshd` is running: `Get-Service sshd`
- Check `%PROGRAMDATA%\ssh\sshd_config` contains:
  ```
  PubkeyAuthentication yes
  AuthorizedKeysFile __PROGRAMDATA__/ssh/administrators_authorized_keys
  ```
- Verify ACLs on the key file (see Windows notes above)
- Restart sshd after any config change: `Restart-Service sshd`

**ssh-keygen not found**
- Install Git for Windows (includes ssh-keygen) or enable the OpenSSH Client Windows feature:
  ```powershell
  Add-WindowsCapability -Online -Name OpenSSH.Client~~~~0.0.1.0
  ```

---

## Security notes

- `.env` is **gitignored** and never pushed to the repository
- The password is only used for the initial connection; use the clear option after setup
- Generated keys use Ed25519 (modern, compact, and secure)
- The tool does not store passwords anywhere beyond `.env`
