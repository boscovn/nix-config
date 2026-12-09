{
  homeManager.gui =
    { config, lib, ... }:
    {
      programs.ghostty = {
        enable = true;
        enableZshIntegration = true;
      };
      # Default preferred terminal for gui hosts (hyprland.nix SUPER + Return,
      # email/notify.nix); a host can override dotfiles.terminal.package.
      dotfiles.terminal = {
        package = lib.mkDefault config.programs.ghostty.package;
        newWindow = lib.mkIf (config.dotfiles.terminal.package == config.programs.ghostty.package) (
          lib.mkDefault "${lib.getExe config.programs.ghostty.package} +new-window"
        );
      };
      # Dead keys (´ + vowel on the es layout) don't work through ghostty's GTK
      # input-method path here; GTK's built-in simple IM does. Scoped to ghostty's
      # service rather than session-wide so other GTK apps are unaffected.
      # Separate drop-in because programs.ghostty owns the unit and its overrides.conf.
      xdg.configFile."systemd/user/app-com.mitchellh.ghostty.service.d/gtk-im.conf".text = ''
        [Service]
        Environment=GTK_IM_MODULE=simple
      '';
    };
}
