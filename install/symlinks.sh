#!/bin/sh
#
# Core symlinks (both simple and workstation modes)
# Links essential config files to ~/.
#
cd "$(dirname "$0")/.."
DOTFILES_ROOT=$(pwd -P)

set -e

info ()    { printf "\r  [ \033[00;34m..\033[0m ] $1\n"; }
success () { printf "\r\033[2K  [ \033[00;32mOK\033[0m ] $1\n"; }

link_file () {
  local src=$1 dst=$2
  if [ "$(readlink "$dst")" = "$src" ]; then
    info "already linked $dst"
    return
  fi
  if [ -e "$dst" ] || [ -L "$dst" ]; then
    if [ -z "$FORCE" ]; then
      info "kept existing $dst (install.sh --force to replace it)"
      return
    fi
    # Never overwrite an earlier backup — that's the only copy of the original
    local bak="${dst}.backup"
    if [ -e "$bak" ] || [ -L "$bak" ]; then bak="${dst}.backup.$(date +%Y%m%d%H%M%S)"; fi
    mv "$dst" "$bak"
    success "backed up $dst to $bak"
  fi
  ln -s "$src" "$dst"
  success "linked $src to $dst"
}

info 'Installing core symlinks'

# Shell config
link_file "$DOTFILES_ROOT/system/zshrc.symlink" "$HOME/.zshrc"

# Git config
link_file "$DOTFILES_ROOT/settings/gitconfig.symlink" "$HOME/.gitconfig"
link_file "$DOTFILES_ROOT/settings/gitignore-global.symlink" "$HOME/.gitignore-global"

# Starship prompt config
link_file "$DOTFILES_ROOT/settings/starship.toml.symlink" "$HOME/.starship.toml"

# OpenCode config — keep dependencies and machine-local state outside the repo
opencode_dir="${XDG_CONFIG_HOME:-$HOME/.config}/opencode"
mkdir -p "$opencode_dir"
link_file "$DOTFILES_ROOT/settings/opencode.jsonc.symlink" "$opencode_dir/opencode.jsonc"
link_file "$DOTFILES_ROOT/settings/opencode-cli.json.symlink" "$opencode_dir/cli.json"

# Tmux config
link_file "$DOTFILES_ROOT/settings/tmux.conf.symlink" "$HOME/.tmux.conf"

# Tmux plugin manager (TPM) — required for `prefix I` to install plugins
if [ ! -d "$HOME/.tmux/plugins/tpm" ]; then
  if git clone -q https://github.com/tmux-plugins/tpm "$HOME/.tmux/plugins/tpm" 2>/dev/null; then
    success "installed TPM (tmux plugin manager)"
  else
    info "couldn't clone TPM (no network?) — run later: git clone https://github.com/tmux-plugins/tpm ~/.tmux/plugins/tpm"
  fi
else
  info "TPM already installed"
fi

# Shell profile (login shells)
link_file "$DOTFILES_ROOT/settings/zprofile.symlink" "$HOME/.zprofile"

# SSH config — only scaffold a default if none exists (preserve local host entries)
mkdir -p "$HOME/.ssh"
chmod 700 "$HOME/.ssh"
if [ ! -f "$HOME/.ssh/config" ]; then
  cp "$DOTFILES_ROOT/settings/ssh_config.symlink" "$HOME/.ssh/config"
  chmod 600 "$HOME/.ssh/config"
  success "created $HOME/.ssh/config from template"
else
  info "skipping ~/.ssh/config (already exists)"
fi

# Nuxt
link_file "$DOTFILES_ROOT/settings/nuxtrc.symlink" "$HOME/.nuxtrc"

echo '  Done!'
