# Tools the agentic workflows use, for Homebrew on macOS and Linux.
# Install with: brew bundle install --no-upgrade --file=Brewfile (bootstrap.sh does it for you)

# core
brew "git"
brew "gh"
brew "jq"
brew "gnupg"

# search and navigation: agents use rg and fd constantly
brew "ripgrep"
brew "fd"
brew "fzf"
brew "tree"

# parallel sessions and per-directory environments
brew "tmux"
brew "direnv"

# toolchains
brew "mise"        # one version manager for node, go, python, ...
brew "uv"          # fast python envs and tools
brew "go"
brew "node"        # pin versions with mise

# language servers (gopls and pyright back their Claude plugins; the typescript plugin is off)
brew "gopls"
brew "typescript-language-server"
brew "pyright"

# GNU timeout (coreutils) and pdftotext (poppler): neither ships with macOS
brew "coreutils"
brew "poppler"

# gates agents run
brew "pre-commit"
brew "shellcheck"
brew "golangci-lint"

if OS.mac?
  brew "pinentry-mac"   # GPG signing prompts on macOS
end
# Docker is left out on purpose: its cask needs sudo and takes over an existing Docker.app.
# Install Docker Desktop, Colima or OrbStack yourself.
