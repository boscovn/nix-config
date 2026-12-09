{
  homeManager.base =
    {
      config,
      lib,
      pkgs,
      ...
    }:
    let
      # Through nh (base/nix.nix), which picks the `<hostname>` /
      # `<user>@<hostname>` configuration itself. The flake is passed rather
      # than left to NH_FLAKE: home-manager's session variables load once per
      # login, so a newly added one is missing from terminals until re-login.
      # `reb` only on NixOS hosts; standalone home-manager (`hms`) works
      # everywhere but Nix-on-Droid, whose home-manager is embedded and which
      # nh doesn't know: there `reb` is nix-on-droid's own switch.
      rebuildAliases =
        if config.dotfiles.nixOnDroid then
          {
            reb = "nix-on-droid switch --flake ${config.programs.nh.flake}#${config.dotfiles.hostname}";
          }
        else
          lib.optionalAttrs config.dotfiles.nixos {
            reb = "nh os switch ${config.programs.nh.flake}";
          }
          // {
            hms = "nh home switch ${config.programs.nh.flake}";
          };
      aliases = rebuildAliases // {
        # cd to the root of the current git repository
        cdr = ''cd "$(git rev-parse --show-toplevel)"'';
      };
    in
    {
      programs.zsh = {
        enable = true;
        enableCompletion = true;
        autosuggestion.enable = true;
        syntaxHighlighting.enable = true;
        history.size = 10000;
        shellAliases = aliases // {
          ls = "${pkgs.eza}/bin/eza";
        };
        # Ctrl+O edits the command line in $EDITOR. Bound in every keymap:
        # zsh picks vi mode by itself when $EDITOR contains "vi".
        initContent = ''
          autoload -Uz edit-command-line
          zle -N edit-command-line
          bindkey -M emacs '^O' edit-command-line
          bindkey -M viins '^O' edit-command-line
          bindkey -M vicmd '^O' edit-command-line
        '';
      };
      programs.bash = {
        enable = true;
        shellAliases = aliases;
        # Without NixOS the login shell stays the distribution's bash (no
        # chsh, no /etc/shells entry); its first interactive shell hands over
        # to this zsh, as $SHELL too (what tmux, :terminal etc. start). Not for
        # `bash -ic CMD` (tools that run a command in an interactive shell), a
        # `bash` started from zsh stays bash (SHLVL > 1), and if the Nix zsh is
        # missing, bash simply carries on.
        initExtra =
          let
            zsh = lib.getExe config.programs.zsh.package;
          in
          lib.mkIf (!config.dotfiles.nixos && !config.dotfiles.nixOnDroid) ''
            if [ "$SHLVL" = 1 ] && [ -z "$BASH_EXECUTION_STRING" ] && [ -x ${zsh} ]; then
              export SHELL=${zsh}
              if shopt -q login_shell; then exec ${zsh} -l; else exec ${zsh}; fi
            fi
          '';
      };
      programs.starship.enable = true;
      programs.zoxide.enable = true;
      programs.atuin = {
        enable = true;
        enableZshIntegration = true;
        enableBashIntegration = true;
        settings = {
          enter_accept = true;
          sync.records = true;
        };
        # atuin writes a default config.toml whenever it's missing (any shell
        # prompt), which would block home-manager's from being linked.
        forceOverwriteSettings = true;
      };
    };
}
