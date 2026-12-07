#!/usr/bin/env python3
"""One-shot installer for the voice-clone-video-maker skill and its two engines.

  python scripts/setup.py              interactive: asks before each step
  python scripts/setup.py --yes        no prompts
  python scripts/setup.py --dry-run    print what would run, change nothing
  python scripts/setup.py --workspace  install the skill into ./.agent/skills instead of ~/.gemini/antigravity/skills
  python scripts/setup.py --only skill|deps|voicestudio|hyperframes

Steps: (1) copy this skill into Antigravity's skills folder, (2) Node 22.19+ & FFmpeg,
(3) VoiceStudio (local voice cloning), (4) HeyGen HyperFrames skills, (5) preflight check.
"""
import argparse
import os
import platform
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL_DIR = os.path.dirname(HERE)
SKILL_NAME = os.path.basename(SKILL_DIR)
SYSTEM = platform.system()  # Windows / Darwin / Linux
A = argparse.ArgumentParser()
A.add_argument("--yes", "-y", action="store_true")
A.add_argument("--dry-run", action="store_true")
A.add_argument("--workspace", action="store_true")
A.add_argument("--only", choices=["skill", "deps", "voicestudio", "hyperframes"])
ARGS = A.parse_args()


def say(msg=""):
    print(msg, flush=True)


def ask(question):
    if ARGS.yes or ARGS.dry_run:
        return True
    return input(f"{question} [y/N] ").strip().lower() in ("y", "yes")


def sh(cmd, shell=False):
    shown = cmd if isinstance(cmd, str) else " ".join(cmd)
    say(f"  $ {shown}")
    if ARGS.dry_run:
        return 0
    return subprocess.call(cmd, shell=shell)


def want(step):
    return ARGS.only in (None, step)


# ---------------------------------------------------------------- 1. skill
def install_skill():
    say("\n[1/5] Install the skill into Antigravity")
    base = os.path.abspath(".agent/skills") if ARGS.workspace else os.path.expanduser("~/.gemini/antigravity/skills")
    dest = os.path.join(base, SKILL_NAME)
    if os.path.abspath(dest) == SKILL_DIR:
        say("  already in place.")
        return
    say(f"  target: {dest}")
    if not ask("  Copy the skill there?"):
        return
    if not ARGS.dry_run:
        os.makedirs(base, exist_ok=True)
        shutil.copytree(SKILL_DIR, dest, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    say("  done. Restart/refresh Antigravity so it re-indexes skills.")


# ---------------------------------------------------------------- 2. deps
def node_ok():
    n = shutil.which("node")
    if not n:
        return False
    try:
        v = subprocess.check_output(["node", "--version"], text=True, shell=(os.name == "nt")).strip().lstrip("v")
        major, minor = (int(x) for x in v.split(".")[:2])
        return (major, minor) >= (22, 19)
    except Exception:
        return False


def install_deps():
    say("\n[2/5] Node.js 22.19+ and FFmpeg (needed by HyperFrames and the audio tools)")
    need_node, need_ff = not node_ok(), not (shutil.which("ffmpeg") and shutil.which("ffprobe"))
    if not (need_node or need_ff):
        say("  already installed.")
        return
    if SYSTEM == "Windows" and shutil.which("winget"):
        cmds = ([["winget", "install", "-e", "--id", "OpenJS.NodeJS"]] if need_node else []) + \
               ([["winget", "install", "-e", "--id", "Gyan.FFmpeg"]] if need_ff else [])
    elif SYSTEM == "Darwin" and shutil.which("brew"):
        pk = (["node"] if need_node else []) + (["ffmpeg"] if need_ff else [])
        cmds = [["brew", "install"] + pk]
    elif SYSTEM == "Linux" and shutil.which("apt-get"):
        say("  On Debian/Ubuntu install FFmpeg with:  sudo apt-get install -y ffmpeg")
        if need_node:
            say("  Node 22.19+: use https://nodejs.org or nvm (`nvm install 22`) - distro packages are often too old.")
        return
    else:
        say("  Install manually: Node.js 22.19+ (https://nodejs.org) and FFmpeg (https://ffmpeg.org/download.html)")
        return
    if ask("  Run the install commands above?"):
        for c in cmds:
            sh(c)
        say("  Open a NEW terminal afterwards so PATH updates apply.")


# ---------------------------------------------------------------- 3. VoiceStudio
def install_voicestudio():
    say("\n[3/5] VoiceStudio (local voice cloning) - https://github.com/debpalash/VoiceStudio")
    if SYSTEM == "Darwin":
        say("  macOS (Apple Silicon; Intel Macs can't run the local backend):")
        if ask("  Install via Homebrew?"):
            sh(["brew", "tap", "debpalash/tap"])
            sh(["brew", "trust", "--cask", "debpalash/tap/voicestudio"])
            sh(["brew", "install", "--cask", "debpalash/tap/voicestudio"])
            say("  First launch: right-click the app -> Open (one-time approval).")
    elif SYSTEM == "Linux":
        say("  Linux one-command installer (downloads the AppImage, checks SHA256):")
        if ask("  Run `curl -fsSL https://voicestudio.sh/install | sh`?"):
            sh("curl -fsSL https://voicestudio.sh/install | sh", shell=True)
    else:
        say("  Windows: download the installer from https://github.com/debpalash/voicestudio/releases")
        say("  (or https://voicestudio.sh), run it, then launch VoiceStudio.")
        say("  Headless/GPU alternative: docker pull ghcr.io/debpalash/voicestudio:stable (see the project's Docker docs).")
    say("  After install: open the app once so it can set up its local runtime, then check")
    say("  http://localhost:3900/health. The first speech generation downloads models (can take a while).")


# ---------------------------------------------------------------- 4. HyperFrames
def install_hyperframes():
    say("\n[4/5] HeyGen HyperFrames skills (HTML -> MP4) - https://github.com/heygen-com/hyperframes")
    if not shutil.which("npx"):
        say("  npx not found - finish step 2 first.")
        return
    if not ask("  Install the HyperFrames skills for Antigravity?"):
        return
    rc = sh(["npx", "--yes", "skills", "add", "heygen-com/hyperframes", "--skill", "*", "-a", "antigravity", "-y"],
            shell=(os.name == "nt"))
    if rc != 0:
        say("  Non-interactive install didn't work on this CLI version; falling back to the interactive picker.")
        say("  Choose Antigravity as the agent and select the HyperFrames skills.")
        sh(["npx", "--yes", "skills", "add", "heygen-com/hyperframes"], shell=(os.name == "nt"))
    say("  (`npx hyperframes init <name>` also installs the skills into a project automatically.)")


# ---------------------------------------------------------------- 5. verify
def verify():
    say("\n[5/5] Preflight check")
    sh([sys.executable, os.path.join(HERE, "preflight.py")])


if __name__ == "__main__":
    say(f"voice-clone-video-maker setup ({SYSTEM}){'  [dry run]' if ARGS.dry_run else ''}")
    if want("skill"):
        install_skill()
    if want("deps"):
        install_deps()
    if want("voicestudio"):
        install_voicestudio()
    if want("hyperframes"):
        install_hyperframes()
    if ARGS.only is None:
        verify()
    say("\nDone. In Antigravity, say: \"make a video\" - the skill starts by asking for your reference video.")
