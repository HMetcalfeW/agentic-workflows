# Tools agentic workflows lean on. Works with Homebrew on macOS and Linux.
# Apply with: brew bundle --file=Brewfile   (bootstrap.sh does this for you)

# core
brew "git"
brew "gh"
brew "jq"
brew "gnupg"

# fast search and navigation: agents use rg/fd constantly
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
brew "node@22"

# language servers (used by the gopls/typescript/pyright Claude plugins)
brew "gopls"
brew "typescript-language-server"
brew "pyright"

# quality gates agents run
brew "pre-commit"
brew "shellcheck"
brew "golangci-lint"

if OS.mac?
  brew "pinentry-mac"   # GPG signing prompts on macOS
end
# Docker is deliberately not here: its cask needs sudo and adopts an existing Docker.app.
# Install Docker Desktop, Colima or OrbStack yourself.
