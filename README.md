# dotfiles

My personal configuration files, kept in one place and installed on each computer.

## What's inside

```
dotfiles/
└── claude/
    ├── install_claude_setup.py    # Installs, updates or removes everything below
    ├── CLAUDE.md                  # Global instructions for Claude Code
    ├── hook-settings.json         # Runs the review hook
    ├── agents/                    # The reviewer
    ├── hooks/                     # Makes Claude get its code reviewed before it finishes
    └── tools/                     # Takes screenshots so the reviewer can judge a UI
```

## Setup

You need Git, Python 3.10 or later, and Claude Code.

1. **Clone the repo:**

   ```powershell
   git clone https://github.com/wyatthoho/dotfiles.git
   cd dotfiles
   ```

2. **Install:**

   ```powershell
   python claude/install_claude_setup.py
   ```

   Existing instructions, settings and agents are kept, and backed up in `~/.claude/claude-setup/backups`. A `CLAUDE.md` that was a symlink becomes a normal file.

3. **Optional: let the reviewer see UIs.** This installs Playwright and Pillow in their own folder inside `~/.claude`:

   ```powershell
   python claude/install_claude_setup.py --screenshots
   ```

4. **claude.ai:** paste the text of `~/.claude/claude-setup/claude-ai-instructions.md` into the instructions in Settings, once per account. It is `CLAUDE.md` without the part that only applies to Claude Code.

5. **Restart Claude Code.**

## Updating

Edit files in the repo, not in `~/.claude`, then commit and push. On each computer:

```powershell
git pull
python claude/install_claude_setup.py
```

If `CLAUDE.md` changed, paste the new text into claude.ai too.

## Removing

```powershell
python claude/install_claude_setup.py --uninstall
```

This puts back what was there before the first install.

## Note

This repo is public. Never commit secrets, API keys, credentials, or anything private.
