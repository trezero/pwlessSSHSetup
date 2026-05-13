#!/usr/bin/env python3
"""Passwordless SSH Setup — install your public key on a remote Linux, macOS, or Windows host."""

import os
import sys
import subprocess
from pathlib import Path

try:
    import paramiko
except ImportError:
    print("Error: paramiko not installed.  Run: pip install -r requirements.txt")
    sys.exit(1)

try:
    from dotenv import load_dotenv, set_key, dotenv_values
except ImportError:
    print("Error: python-dotenv not installed.  Run: pip install -r requirements.txt")
    sys.exit(1)


ENV_FILE = Path(__file__).parent / '.env'
LOCAL_SSH_DIR = Path.home() / '.ssh'

# ──────────────────────────────────────────────
# Config
# ──────────────────────────────────────────────

def banner():
    line = "=" * 52
    print(line)
    print("  Passwordless SSH Setup".center(52))
    print(line)
    print()


def load_config():
    if not ENV_FILE.exists():
        print("Error: .env not found.")
        print("       Copy .env.example to .env and fill in your target details.")
        sys.exit(1)

    load_dotenv(ENV_FILE)

    # Accept both TARGET_ (preferred) and legacy SYSTEM_ prefix
    ip       = os.getenv('TARGET_IP')       or os.getenv('SYSTEM_IP')
    user     = os.getenv('TARGET_USER')     or os.getenv('SYSTEM_USER')
    password = os.getenv('TARGET_PASSWORD') or os.getenv('SYSTEM_PASSWORD')
    name     = os.getenv('TARGET_NAME')     or os.getenv('SYSTEM_NAME') or ip
    port     = int(os.getenv('TARGET_PORT') or os.getenv('SYSTEM_PORT') or '22')

    missing = [label for label, val in
               [('TARGET_IP', ip), ('TARGET_USER', user), ('TARGET_PASSWORD', password)]
               if not val]
    if missing:
        print(f"Error: Missing required .env values: {', '.join(missing)}")
        sys.exit(1)

    if not password.strip():
        print("Error: TARGET_PASSWORD is empty in .env.")
        print("       A password is required for the initial key installation.")
        sys.exit(1)

    return dict(name=name, ip=ip, user=user, password=password, port=port)


# ──────────────────────────────────────────────
# Local SSH key
# ──────────────────────────────────────────────

def ensure_local_key():
    LOCAL_SSH_DIR.mkdir(exist_ok=True)

    for stem in ('id_ed25519', 'id_rsa', 'id_ecdsa'):
        key = LOCAL_SSH_DIR / stem
        pub = LOCAL_SSH_DIR / f'{stem}.pub'
        if key.exists() and pub.exists():
            print(f"Using existing local key: {key}")
            return key

    key = LOCAL_SSH_DIR / 'id_ed25519'
    print("No local SSH key found — generating a new Ed25519 key pair...")
    result = subprocess.run(
        ['ssh-keygen', '-t', 'ed25519', '-f', str(key), '-N', ''],
        capture_output=True, text=True
    )
    if result.returncode != 0:
        print(f"ssh-keygen failed:\n{result.stderr}")
        sys.exit(1)
    print(f"Key pair created: {key}")
    return key


# ──────────────────────────────────────────────
# SSH connection helpers
# ──────────────────────────────────────────────

def connect(ip, port, user, *, password=None, key_path=None):
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    kwargs = dict(
        hostname=ip, port=port, username=user,
        timeout=15, look_for_keys=False, allow_agent=False
    )
    if password:
        kwargs['password'] = password
    if key_path:
        kwargs['key_filename'] = str(key_path)
        kwargs['look_for_keys'] = False
    try:
        client.connect(**kwargs)
        return client
    except paramiko.AuthenticationException:
        return None
    except (paramiko.SSHException, OSError) as exc:
        print(f"Connection error: {exc}")
        sys.exit(1)


def run(client, cmd, timeout=12):
    """Run a command, return (stdout, stderr, exit_code)."""
    _, out, err = client.exec_command(cmd, timeout=timeout)
    exit_code = out.channel.recv_exit_status()
    return out.read().decode('utf-8', errors='replace'), err.read().decode('utf-8', errors='replace'), exit_code


def sftp_read(sftp, path):
    try:
        with sftp.open(path, 'r') as fh:
            return fh.read().decode('utf-8', errors='replace')
    except IOError:
        return ''


def sftp_write(sftp, path, content):
    with sftp.open(path, 'w') as fh:
        fh.write(content)


# ──────────────────────────────────────────────
# OS detection
# ──────────────────────────────────────────────

def detect_os(client):
    stdout, _, _ = run(client, 'uname -s 2>/dev/null', timeout=8)
    uname = stdout.strip()
    if uname == 'Darwin':
        return 'macos'
    if uname in ('Linux', 'FreeBSD'):
        return 'linux'

    stdout, _, _ = run(client, 'ver', timeout=8)
    if 'Windows' in stdout or 'Microsoft' in stdout:
        return 'windows'

    return 'linux'  # safe default


# ──────────────────────────────────────────────
# Key installation — Linux / macOS
# ──────────────────────────────────────────────

def install_key_unix(client, sftp, public_key):
    stdout, _, _ = run(client, 'echo $HOME', timeout=8)
    home = stdout.strip()
    ssh_dir = f'{home}/.ssh'
    auth_keys = f'{ssh_dir}/authorized_keys'

    try:
        sftp.mkdir(ssh_dir)
    except IOError:
        pass
    sftp.chmod(ssh_dir, 0o700)

    existing = sftp_read(sftp, auth_keys)
    if public_key in existing:
        print("  Key already present in authorized_keys — nothing to do.")
        return

    new_content = (existing.rstrip('\n') + '\n' + public_key + '\n').lstrip('\n')
    sftp_write(sftp, auth_keys, new_content)
    sftp.chmod(auth_keys, 0o600)
    print(f"  Key installed -> {auth_keys}")


# ──────────────────────────────────────────────
# Key installation — Windows
# ──────────────────────────────────────────────

def is_windows_admin(client, username):
    stdout, _, _ = run(client, 'net localgroup Administrators', timeout=10)
    # Member list appears after the dashes separator line
    after_dashes = stdout.split('---')[-1] if '---' in stdout else stdout
    return username.lower() in after_dashes.lower()


def fix_windows_acl(client, win_path):
    """Remove inheritance and grant Full Control to SYSTEM and Administrators only."""
    acl_cmd = (
        f'icacls "{win_path}" /inheritance:r '
        f'/grant "SYSTEM:(F)" '
        f'/grant "BUILTIN\\Administrators:(F)"'
    )
    stdout, stderr, code = run(client, acl_cmd, timeout=15)
    if code != 0:
        print(f"  Warning: ACL fix returned code {code}.")
        if stderr.strip():
            print(f"  {stderr.strip()}")
        print("  You can fix permissions manually on the remote machine:")
        print(f"    {acl_cmd}")
    else:
        print("  File permissions set correctly (SYSTEM + Administrators only).")


def install_key_windows(client, sftp, username, public_key):
    admin = is_windows_admin(client, username)

    if admin:
        sftp_path = 'C:/ProgramData/ssh/administrators_authorized_keys'
        win_path  = r'C:\ProgramData\ssh\administrators_authorized_keys'
        print(f"  '{username}' is an Administrator -> {win_path}")
        run(client, r'if not exist "C:\ProgramData\ssh" mkdir "C:\ProgramData\ssh"', timeout=10)
    else:
        stdout, _, _ = run(client, 'echo %USERPROFILE%', timeout=8)
        home_win  = stdout.strip()
        home_posix = home_win.replace('\\', '/')
        sftp_path = f'{home_posix}/.ssh/authorized_keys'
        win_path  = f'{home_win}\\.ssh\\authorized_keys'
        ssh_dir_win = f'{home_win}\\.ssh'
        print(f"  '{username}' is a standard user → {win_path}")
        run(client, f'if not exist "{ssh_dir_win}" mkdir "{ssh_dir_win}"', timeout=10)

    existing = sftp_read(sftp, sftp_path)
    if public_key in existing:
        print("  Key already present — nothing to do.")
    else:
        new_content = (existing.rstrip('\n') + '\n' + public_key + '\n').lstrip('\n')
        sftp_write(sftp, sftp_path, new_content)
        print(f"  Key written to {win_path}")

    if admin:
        print("  Setting required ACLs on administrators_authorized_keys...")
        fix_windows_acl(client, win_path)


# ──────────────────────────────────────────────
# Test & cleanup
# ──────────────────────────────────────────────

def test_passwordless(ip, port, user, key_path):
    print(f"\nTesting passwordless connection -> {user}@{ip}:{port} ...")
    client = connect(ip, port, user, key_path=key_path)
    if client is None:
        print("  FAILED — key-based authentication was rejected.")
        return False
    stdout, _, _ = run(client, 'echo PWLESS_OK', timeout=8)
    client.close()
    if 'PWLESS_OK' in stdout:
        print("  SUCCESS - passwordless SSH is working!")
        return True
    print(f"  Unexpected response: {stdout!r}")
    return False


def clear_password_from_env():
    vals = dotenv_values(ENV_FILE)
    cleared = False
    for key in ('TARGET_PASSWORD', 'SYSTEM_PASSWORD'):
        if vals.get(key):
            set_key(str(ENV_FILE), key, '')
            print(f"  {key} cleared in .env")
            cleared = True
    if not cleared:
        print("  No password entry found to clear.")


# ──────────────────────────────────────────────
# Main
# ──────────────────────────────────────────────

def main():
    banner()

    cfg = load_config()
    print(f"Target  : {cfg['name']}")
    print(f"Address : {cfg['ip']}:{cfg['port']}")
    print(f"User    : {cfg['user']}")
    print()

    # 1. Ensure local key pair
    key_path = ensure_local_key()
    pub_key_path = Path(str(key_path) + '.pub')
    public_key = pub_key_path.read_text().strip()
    short_key = public_key[:56] + '...'
    print(f"Public key ({pub_key_path.name}): {short_key}")
    print()

    # 2. Connect with password
    print(f"Connecting to {cfg['ip']}:{cfg['port']} with password...")
    client = connect(cfg['ip'], cfg['port'], cfg['user'], password=cfg['password'])
    if client is None:
        print("  Authentication failed — verify TARGET_USER and TARGET_PASSWORD in .env")
        sys.exit(1)
    print("  Connected.")

    # 3. Detect remote OS
    print("\nDetecting remote OS...")
    remote_os = detect_os(client)
    print(f"  Detected: {remote_os}")

    # 4. Install public key
    print("\nInstalling public key on remote system...")
    sftp = client.open_sftp()
    try:
        if remote_os == 'windows':
            install_key_windows(client, sftp, cfg['user'], public_key)
        else:
            install_key_unix(client, sftp, public_key)
    finally:
        sftp.close()
        client.close()

    # 5. Verify passwordless connection
    success = test_passwordless(cfg['ip'], cfg['port'], cfg['user'], key_path)

    # 6. Optionally remove password
    if success:
        print()
        try:
            answer = input("Remove TARGET_PASSWORD from .env for security? [y/N]: ").strip().lower()
        except (KeyboardInterrupt, EOFError):
            answer = 'n'
        if answer == 'y':
            clear_password_from_env()
        else:
            print("  Password kept. Remove it manually from .env once you no longer need it.")
    else:
        print("\nSetup may not have fully succeeded. Try connecting manually:")
        print(f"  ssh -i \"{key_path}\" {cfg['user']}@{cfg['ip']} -p {cfg['port']}")
        if remote_os == 'windows':
            print("\nWindows checklist:")
            print("  • OpenSSH Server feature is installed and the sshd service is running")
            print("  • sshd_config has 'PubkeyAuthentication yes'")
            print(r"  • For admins: sshd_config has 'AuthorizedKeysFile __PROGRAMDATA__/ssh/administrators_authorized_keys'")
            print(r"  • administrators_authorized_keys has correct ACLs (SYSTEM + Administrators only)")

    print("\nDone.")


if __name__ == '__main__':
    main()
